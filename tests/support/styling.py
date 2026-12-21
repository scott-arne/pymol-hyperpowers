"""Load the styling script by path for its tests, and stand in for PyMOL while they run."""

from __future__ import annotations

import copy
import importlib.util
import math
import re
import sys
import types
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

SCRIPT_PATH = Path(__file__).resolve().parents[2] / "skills" / "styling-core" / "scripts" / "pymol_styling.py"
_MODULE_NAME = "pymol_styling"


def load_script() -> types.ModuleType:
    """Import the script by path once and return the cached module."""
    cached = sys.modules.get(_MODULE_NAME)
    if cached is not None:
        return cached
    spec = importlib.util.spec_from_file_location(_MODULE_NAME, SCRIPT_PATH)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[_MODULE_NAME] = module
    spec.loader.exec_module(module)
    return module


class AtomProperties(SimpleNamespace):
    """An atom's properties, ``p`` in PyMOL's expressions: one never set reads ``None``, as in PyMOL."""

    def __getattr__(self, name: str) -> Any:
        # Only reached for a property never set. Dunder lookups (copy, pickle) still fail.
        if name.startswith("__"):
            raise AttributeError(name)

    @property
    def all(self) -> dict[str, Any]:
        """Every property the atom holds, as PyMOL's ``p.all`` reports them; one set to ``None`` is gone."""
        return {k: v for k, v in vars(self).items() if v is not None}


# PyMOL's setting indices, as ``pymol.setting._get_index`` reports them. Names not listed get the
# next free number on first use, so every name has one stable index for the whole test run.
_SETTING_INDEX = {"stick_radius": 21, "transparency": 138, "sphere_scale": 155, "cartoon_transparency": 279}


def setting_index(name: str) -> int:
    """Return the stub's index for a setting name, as ``pymol.setting._get_index`` does."""
    if name not in _SETTING_INDEX:
        _SETTING_INDEX[name] = 1000 + len(_SETTING_INDEX)
    return _SETTING_INDEX[name]


def _setting_type(value: Any) -> int:
    # PyMOL's setting types: 1 boolean, 2 int, 3 float, 4 float triple, 6 string.
    if isinstance(value, bool):
        return 1
    if isinstance(value, int):
        return 2
    if isinstance(value, float):
        return 3
    if isinstance(value, (list, tuple)):
        return 4
    return 6


class _SettingReader:
    """``s`` in PyMOL's expressions: an atom's own value, else its object's, else the global one."""

    def __init__(self, stub: StubCmd, atom: dict[str, Any]) -> None:
        self._stub = stub
        self._atom = atom

    def __getattr__(self, name: str) -> Any:
        stub, atom = self._stub, self._atom
        own = stub.atom_settings.get((atom["model"], atom["index"]), {})
        if name in own:
            return own[name]
        level = stub.object_settings.get(atom["model"], {})
        if name in level:
            return level[name]
        return stub.settings.get(name)


# The representation bits of an atom's ``reps`` that the stub models for ``show`` and ``hide``.
_REP_BITS = {"spheres": 1 << 1, "everything": 0xFFFFFFFF}

_INDEX_FILTER = re.compile(r"^(?P<base>.+?) and (?P<field>index|id) (?P<values>\d+(?:\+\d+)*)$")
_POLAR_CARBONS = re.compile(r"^\((?P<obj>[^()]+)\) and elem C and neighbor \(\((?P=obj)\) and elem N\+O\)$")
_ATOM_FILTER = re.compile(r"^(?P<base>.+) and (?P<field>chain|elem) (?P<value>\S+)$")


class StubCmd:
    """Records every call in ``calls``, and answers the script's queries from tables, as PyMOL would.

    Tables, each a constructor keyword:

    - ``settings``: global setting name to value. A name absent from it is at PyMOL's default: it reads
      as setting type 0 through ``get_setting_tuple`` and as ``None`` through ``get``, and ``unset``
      with no selection removes the name again.
    - ``object_settings``: object name to setting name to value, the object-level settings.
    - ``atom_settings``: ``(model, index)`` to setting name to value. ``set(name, value, selection)``
      on a selection that is not an object name writes here, and ``unset`` removes the entry, dropping
      an atom whose last setting goes. ``iterate`` and ``alter`` expose ``s.<name>`` as the atom's value,
      else its object's, else the global one.
    - ``bond_settings``: ``(model, ID1, ID2)``, IDs ascending, to setting name to value, the bonds' own
      values. ``set`` and ``unset`` with a name in the script's ``BOND_SETTINGS`` on a selection that is
      not an object name act here, on the bonds whose two atoms are both selected, as PyMOL does.
      ``get_bond`` answers in PyMOL's shape, ``[[model, [[index1, index2, value or None], ...]], ...]``,
      and ``set_bond`` and ``unset_bond`` act on the bonds between their two selections.
    - ``objects``: name to type string (``"object:molecule"``, ``"selection"`` and so on); ``get_names``
      leaves selections out unless asked for ``"all"``. ``groups``: member to group. ``group`` adds
      members and raises a group one level; its ``remove`` action does nothing, as in PyMOL 3.2.
      ``ungroup`` moves a non-group member to the top level. ``set_name`` renames an object everywhere
      it appears, keeping its atoms' properties, and ``get_session(group, partial=1)`` lists the group
      and everything below it.
    - ``enabled``: the set of enabled names. ``cell``: the objects whose unit cell is shown.
    - ``colors``: colour name to RGB, which ``set_color`` writes. It starts with the script's colours,
      as loading the script defines them; ``get_color_index`` answers -1 for a name not in it.
    - ``extents``: name to ``[[min x, y, z], [max x, y, z]]`` for ``get_extent``; a name absent from it
      gets the extent of its atoms.
    - ``atoms``: dicts with ``model``, ``index``, ``ID``, ``elem``, ``name``, ``resn``, ``resi``,
      ``chain``, ``segi``, ``color``, ``vdw``, ``ss``, ``reps``, ``coord`` and ``p`` (an
      ``AtomProperties``, added when missing).
    - ``bonds``: a set of ``(model, ID1, ID2, order)`` with ``ID1 < ID2``. ``unbond`` also drops the
      bond's own settings, so ``set_bond`` on it does nothing until ``bond`` recreates it, as in PyMOL.
      ``get_model`` reports the selected atoms and the bonds between them, with their order.
      ``distance`` between two single atoms adds a measurement object whose extent is their box.
    - ``selections``: selection text, without outer parentheses, to a list of ``(model, index)``.
      Besides these, an object name selects its atoms, ``all`` selects every atom, ``A or B`` joins two
      selections, and ``A and index i+j`` or ``A and id i+j`` narrows one, the forms the script builds;
      ``(O) and elem C and neighbor ((O) and elem N+O)`` is computed from ``bonds`` unless listed;
      anything else raises ``CmdException("Invalid selection")``. ``select`` adds a named selection.
      ``get_legal_name`` returns every name unchanged; a test may assign its own rule.
    - ``view`` (18 floats), ``state`` (the current state), and ``_pymol.session``, PyMOL's session
      storage. ``reinitialize`` drops every object and colour but keeps ``_pymol.session``, as PyMOL does.

    ``iterate`` and ``alter`` exec the expression once per selected atom, with the atom's fields,
    ``p``, ``s`` and the ``space`` dict; ``alter`` writes changed fields back. ``iterate_state`` does
    as ``iterate`` and also exposes the atom's ``coord`` as ``x``, ``y`` and ``z``, whatever the
    state. ``fail`` maps a method to n: its n-th call raises before it acts. ``fail_after`` does the
    same after the call has acted. A method name the stub does not know raises ``AttributeError``, so
    a misspelled call in the script fails here as it would in PyMOL.
    """

    def __init__(
        self,
        *,
        settings: Any = None,
        object_settings: Any = None,
        atom_settings: Any = None,
        bond_settings: Any = None,
        objects: Any = None,
        groups: Any = None,
        enabled: Any = None,
        cell: Any = None,
        colors: Any = None,
        extents: Any = None,
        atoms: Any = None,
        bonds: Any = None,
        selections: Any = None,
        view: Any = None,
        state: int = 1,
        fail: Any = None,
        fail_after: Any = None,
    ) -> None:
        self.settings = settings or {}
        self.object_settings = object_settings or {}
        self.atom_settings = atom_settings or {}
        self.bond_settings = bond_settings or {}
        self.objects = objects or {}
        self.groups = groups or {}
        self.enabled = enabled or set()
        self.cell = cell or set()
        self.colors = dict(load_script().COLOURS) if colors is None else colors
        self.extents = extents or {}
        self.atoms = atoms or []
        for a in self.atoms:
            a.setdefault("p", AtomProperties())
        self.bonds = bonds or set()
        self.selections = selections or {}
        self.view = view or [0.0] * 18
        self.state = state
        self.fail = fail or {}
        self.fail_after = fail_after or {}
        self.call_numbers: dict[str, int] = {}
        self.calls: list[tuple[str, Any, Any]] = []
        self._pymol = SimpleNamespace(session=SimpleNamespace())

    def _record(self, name: str, args: Any, kwargs: Any, effect: Any = None) -> Any:
        self.calls.append((name, args, kwargs))
        n = self.call_numbers[name] = self.call_numbers.get(name, 0) + 1
        if self.fail.get(name) == n:
            raise load_script().CmdException(f"injected {name} failure")
        result = effect() if effect is not None else None
        if self.fail_after.get(name) == n:
            raise load_script().CmdException(f"injected {name} failure after acting")
        return result

    # Selections

    def _polar_carbons(self, obj: str) -> list[tuple[str, int]]:
        """Return the carbons of ``obj`` bonded to an N or O atom of ``obj``, in atom order."""
        elem_by_id = {a["ID"]: a["elem"] for a in self.atoms if a["model"] == obj}
        polar_ids = set()
        for model, id1, id2, _order in self.bonds:
            if model != obj:
                continue
            for carbon, other in ((id1, id2), (id2, id1)):
                if elem_by_id.get(carbon) == "C" and elem_by_id.get(other) in ("N", "O"):
                    polar_ids.add(carbon)
        return [(a["model"], a["index"]) for a in self.atoms if a["model"] == obj and a["ID"] in polar_ids]

    def _resolve(self, selection: Any) -> list[tuple[str, int]]:
        text = str(selection).strip()
        while text.startswith("(") and text.endswith(")") and self._balanced(text[1:-1]):
            text = text[1:-1].strip()
        if text in self.selections:
            return list(self.selections[text])
        polar = _POLAR_CARBONS.match(text)
        if polar:
            return self._polar_carbons(polar["obj"])
        if text == "all":
            return [(a["model"], a["index"]) for a in self.atoms]
        if text in self.objects:
            return [(a["model"], a["index"]) for a in self.atoms if a["model"] == text]
        narrowed = _INDEX_FILTER.match(text)
        if narrowed:
            field = "index" if narrowed["field"] == "index" else "ID"
            wanted = {int(v) for v in narrowed["values"].split("+")}
            base = set(self._resolve(narrowed["base"]))
            return [
                (a["model"], a["index"]) for a in self.atoms if (a["model"], a["index"]) in base and a[field] in wanted
            ]
        filtered = _ATOM_FILTER.match(text)
        if filtered:
            field, value = filtered["field"], filtered["value"]
            base = set(self._resolve(filtered["base"]))
            return [
                (a["model"], a["index"])
                for a in self.atoms
                if (a["model"], a["index"]) in base and a[field if field == "chain" else "elem"] == value
            ]
        if " or " in text:
            left, _, right = text.partition(" or ")
            joined = self._resolve(left) + self._resolve(right)
            return list(dict.fromkeys(joined))
        raise load_script().CmdException("Invalid selection")

    @staticmethod
    def _balanced(text: str) -> bool:
        depth = 0
        for c in text:
            depth += {"(": 1, ")": -1}.get(c, 0)
            if depth < 0:
                return False
        return depth == 0

    def _selected_atoms(self, selection: Any) -> list[dict[str, Any]]:
        keys = set(self._resolve(selection))
        return [a for a in self.atoms if (a["model"], a["index"]) in keys]

    def count_atoms(self, selection: Any, *args: Any, **kwargs: Any) -> Any:
        return self._record("count_atoms", (selection, *args), kwargs, lambda: len(self._resolve(selection)))

    def index(self, selection: Any, *args: Any, **kwargs: Any) -> Any:
        return self._record("index", (selection, *args), kwargs, lambda: list(self._resolve(selection)))

    def select(self, name: str, selection: Any = "", *args: Any, **kwargs: Any) -> Any:
        def act() -> int:
            keys = self._resolve(selection)
            self.selections[name] = keys
            self.objects[name] = "selection"
            return len(keys)

        return self._record("select", (name, selection, *args), kwargs, act)

    # Settings

    def get_setting_tuple(self, name: str, *args: Any, **kwargs: Any) -> Any:
        def read() -> tuple[int, tuple[Any, ...]]:
            if name not in self.settings:
                return (0, (None,))
            value = self.settings[name]
            kind = _setting_type(value)
            return (kind, tuple(value)) if kind == 4 else (kind, (value,))

        return self._record("get_setting_tuple", (name, *args), kwargs, read)

    def get(self, name: str, *args: Any, **kwargs: Any) -> Any:
        return self._record("get", (name, *args), kwargs, lambda: self.settings.get(name))

    def get_object_settings(self, obj: str, *args: Any, **kwargs: Any) -> Any:
        def read() -> list[list[Any]] | None:
            values = self.object_settings.get(obj)
            if not values:
                return None
            return [[setting_index(n), _setting_type(v), v] for n, v in values.items()]

        return self._record("get_object_settings", (obj, *args), kwargs, read)

    def set(self, name: str, value: Any, selection: Any = "", *args: Any, **kwargs: Any) -> None:
        def act() -> None:
            if selection == "":
                self.settings[name] = value
            elif selection in self.objects:
                self.object_settings.setdefault(selection, {})[name] = value
            elif name in load_script().BOND_SETTINGS:
                self._set_bonds(name, value, selection, selection)
            else:
                for key in self._resolve(selection):
                    self.atom_settings.setdefault(key, {})[name] = value

        self._record("set", (name, value, selection, *args), kwargs, act)

    def unset(self, name: str, selection: Any = "", *args: Any, **kwargs: Any) -> None:
        def act() -> None:
            if selection == "":
                self.settings.pop(name, None)
            elif selection in self.objects:
                self.object_settings.get(selection, {}).pop(name, None)
            elif name in load_script().BOND_SETTINGS:
                self._unset_bonds(name, selection, selection)
            else:
                for key in self._resolve(selection):
                    own = self.atom_settings.get(key, {})
                    own.pop(name, None)
                    if not own:
                        self.atom_settings.pop(key, None)

        self._record("unset", (name, selection, *args), kwargs, act)

    def _bonds_between(self, selection1: Any, selection2: Any) -> list[tuple[tuple[str, int, int], int, int]]:
        # (model, ID1, ID2) of each bond with one atom in each selection, and the atoms' indices.
        ids1 = {(a["model"], a["ID"]): a["index"] for a in self._selected_atoms(selection1)}
        ids2 = {(a["model"], a["ID"]): a["index"] for a in self._selected_atoms(selection2)}
        index_of = {**ids1, **ids2}
        found = []
        for model, low, high, _ in sorted(self.bonds):
            first, second = (model, low), (model, high)
            if (first in ids1 and second in ids2) or (second in ids1 and first in ids2):
                found.append(((model, low, high), index_of[first], index_of[second]))
        return found

    def _set_bonds(self, name: str, value: Any, selection1: Any, selection2: Any) -> None:
        for key, _, _ in self._bonds_between(selection1, selection2):
            self.bond_settings.setdefault(key, {})[name] = value

    def _unset_bonds(self, name: str, selection1: Any, selection2: Any) -> None:
        for key, _, _ in self._bonds_between(selection1, selection2):
            own = self.bond_settings.get(key, {})
            own.pop(name, None)
            if not own:
                self.bond_settings.pop(key, None)

    def get_bond(self, name: str, selection1: Any, selection2: Any = None, *args: Any, **kwargs: Any) -> Any:
        def read() -> list[list[Any]]:
            per_model: dict[str, list[list[Any]]] = {}
            for key, index1, index2 in self._bonds_between(selection1, selection2 or selection1):
                value = self.bond_settings.get(key, {}).get(name)
                per_model.setdefault(key[0], []).append([index1, index2, value])
            return [[model, bonds] for model, bonds in per_model.items()]

        return self._record("get_bond", (name, selection1, selection2, *args), kwargs, read)

    def set_bond(
        self, name: str, value: Any, selection1: Any, selection2: Any = None, *args: Any, **kwargs: Any
    ) -> None:
        self._record(
            "set_bond",
            (name, value, selection1, selection2, *args),
            kwargs,
            lambda: self._set_bonds(name, value, selection1, selection2 or selection1),
        )

    def unset_bond(self, name: str, selection1: Any, selection2: Any = None, *args: Any, **kwargs: Any) -> None:
        self._record(
            "unset_bond",
            (name, selection1, selection2, *args),
            kwargs,
            lambda: self._unset_bonds(name, selection1, selection2 or selection1),
        )

    # Objects, visibility and bonds

    def get_names(self, type: str = "objects", enabled_only: int = 0, *args: Any, **kwargs: Any) -> Any:  # noqa: A002 - PyMOL's name
        def read() -> list[str]:
            return [
                n
                for n, kind in self.objects.items()
                if (type == "all" or kind != "selection") and (not enabled_only or n in self.enabled)
            ]

        return self._record("get_names", (type, enabled_only, *args), kwargs, read)

    def get_type(self, name: str, *args: Any, **kwargs: Any) -> Any:
        return self._record("get_type", (name, *args), kwargs, lambda: self.objects[name])

    def get_legal_name(self, name: str, *args: Any, **kwargs: Any) -> Any:
        return self._record("get_legal_name", (name, *args), kwargs, lambda: name)

    def get_extent(self, name: str, *args: Any, **kwargs: Any) -> Any:
        def read() -> Any:
            if name in self.extents:
                return copy.deepcopy(self.extents[name])
            coords = [a["coord"] for a in self._selected_atoms(name)]
            return [[min(c[i] for c in coords) for i in range(3)], [max(c[i] for c in coords) for i in range(3)]]

        return self._record("get_extent", (name, *args), kwargs, read)

    def group(self, name: str, members: str = "", action: str = "add", *args: Any, **kwargs: Any) -> None:
        def act() -> None:
            if action == "add":
                if name not in self.objects:
                    self.objects[name] = "object:group"
                    self.enabled.add(name)
                for member in members.split():
                    self.groups[member] = name
            elif action == "remove":
                # Measured in PyMOL 3.2: the members stay in the group, and go with it when it is deleted.
                pass
            elif action == "raise":
                # The group moves up one level, keeping its own members.
                parent = self.groups.get(name, "")
                grandparent = self.groups.get(parent, "")
                if grandparent:
                    self.groups[name] = grandparent
                else:
                    self.groups.pop(name, None)
            else:
                raise NotImplementedError(f"StubCmd.group does not model action={action!r}")

        self._record("group", (name, members, action, *args), kwargs, act)

    def ungroup(self, members: str, *args: Any, **kwargs: Any) -> None:
        def act() -> None:
            for member in members.split():
                if self.objects.get(member) == "object:group":
                    # PyMOL acts on a group's members instead, which the script avoids.
                    raise NotImplementedError("StubCmd.ungroup does not model ungrouping a group's members")
                self.groups.pop(member, None)

        self._record("ungroup", (members, *args), kwargs, act)

    def get_session(self, names: str = "", partial: int = 0, *args: Any, **kwargs: Any) -> Any:
        def read() -> dict[str, Any]:
            if not partial or names not in self.objects:
                raise NotImplementedError("StubCmd.get_session models only get_session(<existing name>, partial=1)")
            subtree = [names]
            for parent in subtree:
                subtree += [m for m, g in self.groups.items() if g == parent]
            # PyMOL's entries hold more fields; the group is always the last one.
            return {"names": [[n, self.objects[n], self.groups.get(n, "")] for n in subtree]}

        return self._record("get_session", (names, partial, *args), kwargs, read)

    def set_name(self, old: str, new: str, *args: Any, **kwargs: Any) -> None:
        def act() -> None:
            if old not in self.objects:
                raise load_script().CmdException(f"set_name: {old!r} not found")
            if new in self.objects:
                raise load_script().CmdException(f"set_name: {new!r} already exists")

            def rename(name: str) -> str:
                return new if name == old else name

            self.objects = {rename(n): kind for n, kind in self.objects.items()}
            self.groups = {rename(m): rename(g) for m, g in self.groups.items()}
            self.object_settings = {rename(n): v for n, v in self.object_settings.items()}
            self.extents = {rename(n): v for n, v in self.extents.items()}
            self.enabled = {rename(n) for n in self.enabled}
            self.cell = {rename(n) for n in self.cell}
            # Atom properties stay with the atoms, as PyMOL keeps them through set_name.
            for a in self.atoms:
                a["model"] = rename(a["model"])
            self.atom_settings = {(rename(k[0]), *k[1:]): v for k, v in self.atom_settings.items()}
            self.bond_settings = {(rename(k[0]), *k[1:]): v for k, v in self.bond_settings.items()}
            self.bonds = {(rename(b[0]), *b[1:]) for b in self.bonds}
            self.selections = {
                rename(n): [(rename(model), index) for model, index in keys] for n, keys in self.selections.items()
            }

        self._record("set_name", (old, new, *args), kwargs, act)

    def get_vis(self, *args: Any, **kwargs: Any) -> Any:
        def read() -> dict[str, list[Any]]:
            # PyMOL's shape: name to [enabled, [], object-level representations on, ...]; 12 is the cell.
            return {n: [int(n in self.enabled), [], [12] if n in self.cell else [], None] for n in self.objects}

        return self._record("get_vis", args, kwargs, read)

    def enable(self, name: str, *args: Any, **kwargs: Any) -> None:
        self._record("enable", (name, *args), kwargs, lambda: self.enabled.add(name))

    def disable(self, name: str, *args: Any, **kwargs: Any) -> None:
        self._record("disable", (name, *args), kwargs, lambda: self.enabled.discard(name))

    def _set_reps(self, representation: str, selection: Any, *, on: bool) -> None:
        # The representation bits of the atoms' ``reps``; "everything" is every one of them.
        bit = _REP_BITS.get(representation)
        if bit is None:
            return
        for a in self._selected_atoms(selection):
            a["reps"] = (a["reps"] | bit) if on else (a["reps"] & ~bit)

    def show(self, representation: str = "", selection: Any = "", *args: Any, **kwargs: Any) -> None:
        def act() -> None:
            if representation == "cell":
                self.cell.add(selection)
            else:
                self._set_reps(representation, selection, on=True)

        self._record("show", (representation, selection, *args), kwargs, act)

    def hide(self, representation: str = "", selection: Any = "", *args: Any, **kwargs: Any) -> None:
        def act() -> None:
            if representation == "cell":
                self.cell.discard(selection)
            else:
                self._set_reps(representation, selection, on=False)

        self._record("hide", (representation, selection, *args), kwargs, act)

    def get_unused_name(self, prefix: str = "tmp", *args: Any, **kwargs: Any) -> Any:
        def pick() -> str:
            n = 1
            while f"{prefix}{n:02d}" in self.objects:
                n += 1
            return f"{prefix}{n:02d}"

        return self._record("get_unused_name", (prefix, *args), kwargs, pick)

    def create(self, name: str, selection: Any, *args: Any, **kwargs: Any) -> None:
        def act() -> None:
            # Copies keep their atom properties and atom-level settings and are numbered from 1, as in PyMOL.
            copies = []
            for n, a in enumerate(self._selected_atoms(selection), 1):
                atom = {k: v for k, v in a.items() if k != "p"}
                atom.update(model=name, index=n, p=copy.deepcopy(a["p"]))
                copies.append(atom)
                own = self.atom_settings.get((a["model"], a["index"]))
                if own:
                    self.atom_settings[(name, n)] = dict(own)
            self.atoms.extend(copies)
            self.objects[name] = "object:molecule"
            self.enabled.add(name)

        self._record("create", (name, selection, *args), kwargs, act)

    def load(self, filename: str, object: str = "", *args: Any, **kwargs: Any) -> None:  # noqa: A002 - PyMOL's name
        """Load a map: the only thing the script loads."""

        def act() -> None:
            self.objects[object] = "object:map"
            self.enabled.add(object)
            self.extents[object] = [[0.0, 0.0, 0.0], [1.0, 1.0, 1.0]]

        self._record("load", (filename, object, *args), kwargs, act)

    def ramp_new(self, name: str, map: str, range: Any = None, color: Any = None, *args: Any, **kwargs: Any) -> None:  # noqa: A002 - PyMOL's names
        def act() -> None:
            if map not in self.objects:
                raise load_script().CmdException(f"ramp_new: map {map!r} not found")
            # PyMOL enables a new ramp, which then draws its colour bar.
            self.objects[name] = "object:ramp"
            self.enabled.add(name)

        self._record("ramp_new", (name, map, range, color, *args), kwargs, act)

    def isosurface(self, name: str, map: str, level: float = 1.0, *args: Any, **kwargs: Any) -> None:  # noqa: A002 - PyMOL's names
        def act() -> None:
            if map not in self.objects:
                raise load_script().CmdException(f"isosurface: map {map!r} not found")
            self.objects[name] = "object:surface"
            self.enabled.add(name)
            self.extents[name] = [[0.0, 0.0, 0.0], [1.0, 1.0, 1.0]]

        self._record("isosurface", (name, map, level, *args), kwargs, act)

    def delete(self, name: str, *args: Any, **kwargs: Any) -> None:
        self._record("delete", (name, *args), kwargs, lambda: self._delete(name))

    def _delete(self, name: str) -> None:
        # PyMOL deletes a group's members with the group, and ignores a name that does not exist.
        if self.objects.get(name) == "object:group":
            for member in [m for m, g in self.groups.items() if g == name]:
                self._delete(member)
        self.objects.pop(name, None)
        self.selections.pop(name, None)
        self.groups.pop(name, None)
        self.object_settings.pop(name, None)
        self.extents.pop(name, None)
        self.enabled.discard(name)
        self.cell.discard(name)
        self.atoms = [a for a in self.atoms if a["model"] != name]
        self.atom_settings = {k: v for k, v in self.atom_settings.items() if k[0] != name}
        self.bond_settings = {k: v for k, v in self.bond_settings.items() if k[0] != name}
        self.bonds = {b for b in self.bonds if b[0] != name}

    def _one_atom(self, selection: Any) -> dict[str, Any]:
        atoms = self._selected_atoms(selection)
        if len(atoms) != 1:
            raise load_script().CmdException(f"{selection} selects {len(atoms)} atoms, not one")
        return atoms[0]

    def bond(self, atom1: Any, atom2: Any, order: int = 1, *args: Any, **kwargs: Any) -> None:
        def act() -> None:
            a, b = self._one_atom(atom1), self._one_atom(atom2)
            low, high = sorted((a["ID"], b["ID"]))
            self.bonds = {x for x in self.bonds if x[:3] != (a["model"], low, high)}
            self.bonds.add((a["model"], low, high, int(order)))

        self._record("bond", (atom1, atom2, order, *args), kwargs, act)

    def unbond(self, atom1: Any, atom2: Any, *args: Any, **kwargs: Any) -> None:
        def act() -> None:
            a, b = self._one_atom(atom1), self._one_atom(atom2)
            low, high = sorted((a["ID"], b["ID"]))
            self.bonds = {x for x in self.bonds if x[:3] != (a["model"], low, high)}
            # The bond's own settings go with it, as in PyMOL; a recreated bond starts without them.
            self.bond_settings.pop((a["model"], low, high), None)

        self._record("unbond", (atom1, atom2, *args), kwargs, act)

    def get_model(self, selection: Any = "all", *args: Any, **kwargs: Any) -> Any:
        def read() -> SimpleNamespace:
            # PyMOL's shape, reduced to what the script reads: ``atom`` entries with ``id`` and
            # ``index``, and ``bond`` entries with ``index`` (positions in ``atom``) and ``order``,
            # for the bonds whose two atoms are both selected.
            atoms = self._selected_atoms(selection)
            position = {(a["model"], a["ID"]): i for i, a in enumerate(atoms)}
            bonds = [
                SimpleNamespace(index=[position[(model, low)], position[(model, high)]], order=order)
                for model, low, high, order in sorted(self.bonds)
                if (model, low) in position and (model, high) in position
            ]
            return SimpleNamespace(
                atom=[SimpleNamespace(id=a["ID"], index=a["index"], coord=list(a["coord"])) for a in atoms],
                bond=bonds,
            )

        return self._record("get_model", (selection, *args), kwargs, read)

    def distance(self, name: str, selection1: Any, selection2: Any, *args: Any, **kwargs: Any) -> Any:
        def act() -> float:
            # A measurement object between two single atoms; its extent is their bounding box.
            a, b = self._one_atom(selection1), self._one_atom(selection2)
            self.objects[name] = "object:measurement"
            self.enabled.add(name)
            self.extents[name] = [
                [min(a["coord"][i], b["coord"][i]) for i in range(3)],
                [max(a["coord"][i], b["coord"][i]) for i in range(3)],
            ]
            return math.dist(a["coord"], b["coord"])

        return self._record("distance", (name, selection1, selection2, *args), kwargs, act)

    def get_chains(self, selection: Any = "all", *args: Any, **kwargs: Any) -> Any:
        return self._record(
            "get_chains",
            (selection, *args),
            kwargs,
            lambda: sorted({a["chain"] for a in self._selected_atoms(selection)}),
        )

    # Colours

    def color(self, name: Any, selection: Any = "all", *args: Any, **kwargs: Any) -> None:
        def act() -> None:
            for a in self._selected_atoms(selection):
                a["color"] = name

        self._record("color", (name, selection, *args), kwargs, act)

    def set_color(self, name: str, rgb: Any, *args: Any, **kwargs: Any) -> None:
        self._record("set_color", (name, rgb, *args), kwargs, lambda: self.colors.__setitem__(name, tuple(rgb)))

    def get_color_tuple(self, name: str, *args: Any, **kwargs: Any) -> Any:
        return self._record("get_color_tuple", (name, *args), kwargs, lambda: self.colors[name])

    def get_color_index(self, name: str, *args: Any, **kwargs: Any) -> Any:
        def read() -> int:
            names = list(self.colors)
            return names.index(name) if name in self.colors else -1

        return self._record("get_color_index", (name, *args), kwargs, read)

    # The session

    def reinitialize(self, *args: Any, **kwargs: Any) -> None:
        def act() -> None:
            for table in (
                self.objects,
                self.groups,
                self.object_settings,
                self.atom_settings,
                self.bond_settings,
                self.extents,
                self.selections,
                self.colors,
            ):
                table.clear()
            self.enabled.clear()
            self.cell.clear()
            self.atoms.clear()
            self.bonds.clear()

        self._record("reinitialize", args, kwargs, act)

    # Atom expressions

    def _run(self, selection: Any, expression: str, space: Any, *, write: bool, coords: bool = False) -> None:
        for a in self._selected_atoms(selection):
            fields = {k: v for k, v in a.items() if k != "p"}
            scope = {**fields, "p": a["p"], "s": _SettingReader(self, a)}
            if coords:
                scope.update(zip("xyz", a["coord"], strict=True))
            # A copy of space, so that the recorded call does not show the __builtins__ exec adds;
            # the values in it (lists, dicts) are the caller's own objects.
            exec(expression, dict(space or {}), scope)  # noqa: S102 - plays PyMOL's iterate and alter
            if write:
                a.update({k: scope[k] for k in fields})

    def iterate(self, selection: Any, expression: str, *args: Any, **kwargs: Any) -> None:
        space = kwargs.get("space")
        self._record(
            "iterate",
            (selection, expression, *args),
            kwargs,
            lambda: self._run(selection, expression, space, write=False),
        )

    def iterate_state(self, state: int, selection: Any, expression: str, *args: Any, **kwargs: Any) -> None:
        space = kwargs.get("space")
        self._record(
            "iterate_state",
            (state, selection, expression, *args),
            kwargs,
            lambda: self._run(selection, expression, space, write=False, coords=True),
        )

    def alter(self, selection: Any, expression: str, *args: Any, **kwargs: Any) -> None:
        space = kwargs.get("space")
        self._record(
            "alter", (selection, expression, *args), kwargs, lambda: self._run(selection, expression, space, write=True)
        )

    # Test helpers, not cmd methods

    def add_atoms(self, obj: str, n: int) -> None:
        """Append ``n`` hydrogens to ``obj`` with empty properties, as ``h_add`` would.

        Every field but ``p`` is copied from the atom with the highest ``index``; indices and IDs continue
        from the object's highest ``index`` and ``ID``.
        """
        own = [a for a in self.atoms if a["model"] == obj]
        if not own:
            raise ValueError(f"add_atoms: {obj} has no atoms to attach hydrogens to")
        template = max(own, key=lambda a: a["index"])
        last_id = max(a["ID"] for a in own)
        for i in range(1, n + 1):
            index = template["index"] + i
            atom = {k: v for k, v in template.items() if k != "p"}
            atom.update(index=index, ID=last_id + i, elem="H", name=f"H{index}", p=AtomProperties())
            self.atoms.append(atom)

    # Calls the stub only records: they change nothing the script reads back.
    RECORDED = frozenset({"bg_color", "extend", "rebuild", "save", "space"})

    def __getattr__(self, name: str) -> Any:
        # Only reached for names not set on the instance, so a test may still assign any attribute.
        if name not in self.RECORDED:
            raise AttributeError(f"StubCmd has no {name!r}: it is not a cmd method the script calls")

        def record(*args: Any, **kwargs: Any) -> None:
            self._record(name, args, kwargs)

        return record


def install_stub(monkeypatch: pytest.MonkeyPatch, stub: StubCmd) -> None:
    """Make ``stub`` the ``pymol.cmd`` the script's commands import, until the test ends.

    The script is loaded first, while no ``pymol`` is importable, so its ``CmdException`` is the
    stand-in class the stub raises and the tests catch.
    """
    module = load_script()
    fake = types.SimpleNamespace(
        cmd=stub,
        CmdException=module.CmdException,
        setting=types.SimpleNamespace(_get_index=setting_index),
    )
    monkeypatch.setitem(sys.modules, "pymol", fake)


def setup(monkeypatch: pytest.MonkeyPatch, **tables: Any) -> tuple[types.ModuleType, StubCmd]:
    """Install a ``StubCmd`` built from ``tables`` and return the script module and the stub."""
    stub = StubCmd(**tables)
    install_stub(monkeypatch, stub)
    return load_script(), stub


def two_atoms(obj: str) -> list[dict[str, Any]]:
    """Two carbon atoms of object ``obj``, indices and IDs 1 and 2, as ``StubCmd`` atom dicts."""
    return [
        {
            "model": obj,
            "index": i,
            "ID": i,
            "elem": "C",
            "name": f"C{i}",
            "resn": "LIG",
            "resi": "1",
            "chain": "A",
            "segi": "",
            "color": 3,
            "vdw": 1.7,
            "ss": "L",
            "reps": 33,
            "coord": (float(i), 0.0, 0.0),
        }
        for i in (1, 2)
    ]
