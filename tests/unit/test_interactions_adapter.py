import dataclasses
import errno
import math
import os
import stat
import sys
import threading
import time
import types
from pathlib import Path
from types import SimpleNamespace

import pytest
from test_interactions_sigma_pi import amide_contact

from support.interactions import atom, bond, load_script

DEFAULTS = ("hbond", "salt_bridge", "halogen", "pi_pi", "cation_pi", "metal")


class AtomProperties(SimpleNamespace):
    """An atom's properties, ``p`` in PyMOL's expressions: one never set reads ``None``, as in PyMOL."""

    def __getattr__(self, name):
        # Only reached for a property never set. Dunder lookups (copy, pickle) still fail.
        if name.startswith("__"):
            raise AttributeError(name)


# The selection of every atom that carries a claim of the interactions command.
CLAIMED = "p.hp_ix_mark = 1"


class StubCmd:
    """Records every call, and answers the few queries the adapter makes from tables.

    The calls that create, rename, group or delete objects also update ``objects`` and ``groups``
    as PyMOL would, and ``set_color`` updates ``colors``, which maps a defined colour name to its
    RGB. ``atoms`` lists the atoms of the molecules, each a dict of the ``iterate`` names
    ``model``, ``index``, ``segi``, ``chain``, ``resi``, ``name`` and ``alt``, which ``iterate``
    over a whole object reads, and ``p``, the atom's properties, which ``alter`` writes and
    ``iterate`` reads. ``fail`` maps a method to n: its n-th call raises before it acts.
    ``fail_after`` does the same after the call has acted, as a ``group`` that groups and then
    raises.
    """

    def __init__(
        self,
        counts=None,
        model=None,
        index_sets=None,
        state=1,
        objects=None,
        *,
        groups=None,
        colors=None,
        atoms=None,
        fail=None,
        fail_after=None,
    ):
        self.objects = objects or {}
        self.atoms = atoms or []
        for a in self.atoms:
            a.setdefault("p", AtomProperties())
        self.groups = groups or {}
        self.colors = colors or {}
        self.counts = counts or {}
        self.model = model
        self.index_sets = index_sets or {}
        self.state = state
        self.fail = fail or {}
        self.fail_after = fail_after or {}
        self.call_numbers = {}
        self.queries = []
        self.calls = []
        self.model_states = []
        self.get_model_selections = []
        # PyMOL's per-session storage, ``cmd._pymol.session``: loading a .pse replaces it.
        self._pymol = SimpleNamespace(session=SimpleNamespace())

    def _record(self, name, args, kwargs, effect=None):
        self.calls.append((name, args, kwargs))
        n = self.call_numbers[name] = self.call_numbers.get(name, 0) + 1
        if self.fail.get(name) == n:
            raise load_script().CmdException(f"injected {name} failure")
        if effect is not None:
            effect()
        if self.fail_after.get(name) == n:
            raise load_script().CmdException(f"injected {name} failure after acting")

    def distance(self, *args, **kwargs):
        self._record("distance", args, kwargs, lambda: self.objects.setdefault(args[0], "object:measurement"))

    def pseudoatom(self, *args, **kwargs):
        self._record("pseudoatom", args, kwargs, lambda: self.objects.setdefault(args[0], "object:molecule"))

    def set_name(self, *args, **kwargs):
        old, new = args

        def rename():
            self.objects[new] = self.objects.pop(old)
            if old in self.groups:
                self.groups[new] = self.groups.pop(old)
            for member, group in self.groups.items():
                if group == old:
                    self.groups[member] = new

        self._record("set_name", args, kwargs, rename)

    def group(self, *args, **kwargs):
        def act():
            if kwargs.get("action") == "raise":
                self.groups[args[0]] = self.groups.get(self.groups.get(args[0], ""), "")
                return
            self.objects.setdefault(args[0], "object:group")
            for member in args[1].split():
                self.groups[member] = args[0]

        self._record("group", args, kwargs, act)

    def set_color(self, *args, **kwargs):
        self._record("set_color", args, kwargs, lambda: self.colors.__setitem__(args[0], tuple(args[1])))

    def get_color_index(self, name):
        # PyMOL answers -1 for a name that is not a defined colour.
        return list(self.colors).index(name) if name in self.colors else -1

    def get_color_tuple(self, name):
        return self.colors[name]

    def ungroup(self, *args, **kwargs):
        self._record("ungroup", args, kwargs, lambda: self.groups.pop(args[0], None))

    def delete(self, *args, **kwargs):
        self._record("delete", args, kwargs, lambda: self._delete(args[0]))

    def _delete(self, name):
        # PyMOL deletes a group's members with the group, and ignores a name that does not exist.
        if self.objects.get(name) == "object:group":
            for member in [m for m, g in self.groups.items() if g == name]:
                self._delete(member)
        self.objects.pop(name, None)
        self.groups.pop(name, None)

    def count_atoms(self, sel):
        self.queries.append(sel)
        if sel in self.counts:
            return self.counts[sel]
        return next((v for k, v in self.counts.items() if k.startswith("has:") and k[4:] in sel), 0)

    def get_names(self, kind="objects"):
        return list(self.objects)

    # A sample of the selection keywords PyMOL 3.2 renames; it matches them in any case.
    KEYWORDS = frozenset({"b", "q", "x", "first", "all", "none", "and", "chain"})

    def get_legal_name(self, name):
        # Mirrors PyMOL: a name is cut to 255 characters, and a selection keyword gets "_" appended.
        legal = name[:255]
        return f"{legal}_" if legal.lower() in self.KEYWORDS else legal

    def get_type(self, name):
        return self.objects[name]

    def get_session(self, names, partial=0):
        # Mirrors PyMOL: one entry per requested name, the group name as the last field.
        self.queries.append(f"get_session:{names}")
        wanted = []
        for n in names.split():
            # A group's entry is followed by everything below it, as PyMOL reports a partial session.
            wanted += [m for m in self.objects if m == n or self._below(m, n)]
        return {"names": [[n, 0, 1, self.groups.get(n, "")] for n in dict.fromkeys(wanted)]}

    def _below(self, name, group):
        while name in self.groups:
            name = self.groups[name]
            if name == group:
                return True
        return False

    def get_state(self):
        return self.state

    def get_object_list(self, sel):
        self.queries.append(sel)
        return ["m"]

    def index(self, sel):
        self.queries.append(sel)
        if sel in self.index_sets:
            return self.index_sets[sel]
        # Keys "end:x" and "has:x" match a query by its tail or by containing x, in insertion order.
        for key, value in self.index_sets.items():
            kind, _, text = key.partition(":")
            if (kind == "end" and sel.endswith(text)) or (kind == "has" and text in sel):
                return value
        return []

    def iterate(self, *args, **kwargs):
        selection, expression = args[:2]

        def selected(a):
            # Only a whole object, "(name)", and the claim marker select atoms here: the forms the
            # script iterates over outside atom_setting, whose scratch copy the stub never holds.
            if selection == CLAIMED:
                return a["p"].hp_ix_mark == 1
            return selection == f"({a['model']})"

        def act():
            for a in self.atoms:
                if selected(a):
                    eval(expression, kwargs.get("space", {}), dict(a))  # noqa: S307 - plays PyMOL's iterate

        self._record("iterate", args, kwargs, act)

    def alter(self, *args, **kwargs):
        selection, expression = args[:2]

        def act():
            # Only one atom, "(obj and index n)", is altered here: the one form the script alters.
            for a in self.atoms:
                if selection == f"({a['model']} and index {a['index']})":
                    # A copy, so that the recorded call does not show the __builtins__ exec adds.
                    exec(expression, dict(kwargs.get("space") or {}), {"p": a["p"]})  # noqa: S102 - plays PyMOL's alter

        self._record("alter", args, kwargs, act)

    def remove_atom(self, model, index):
        """Delete one atom, as ``remove`` would."""
        self.atoms = [a for a in self.atoms if (a["model"], a["index"]) != (model, index)]

    def add_atom(self, **fields):
        """Add an atom with no properties, as ``h_add`` creates one."""
        self.atoms.append({**fields, "p": AtomProperties()})

    def get_model(self, sel, state):
        self.queries.append(sel)
        self.model_states.append(state)
        self.get_model_selections.append(sel)
        return self.model

    # Every cmd method the script calls. Only these fall through to a recorder, so a misspelled
    # method in the script fails here as it would in PyMOL instead of being recorded as a call.
    CMD_METHODS = frozenset(
        {
            "alter",
            "count_atoms",
            "create",
            "delete",
            "disable",
            "distance",
            "get_color_index",
            "get_color_tuple",
            "get_legal_name",
            "get_model",
            "get_names",
            "get_object_list",
            "get_session",
            "get_state",
            "get_type",
            "get_unused_name",
            "group",
            "hide",
            "index",
            "iterate",
            "pseudoatom",
            "set",
            "set_color",
            "set_name",
            "ungroup",
            "unset",
        }
    )

    def __getattr__(self, name):
        # Only reached for names not set on the instance, so a test may still assign any attribute.
        if name not in self.CMD_METHODS:
            raise AttributeError(f"StubCmd has no {name!r}: it is not a cmd method the script calls")

        def record(*args, **kwargs):
            self._record(name, args, kwargs)

        return record


def test_stub_cmd_rejects_unknown_methods():
    stub = StubCmd()
    with pytest.raises(AttributeError, match="not_a_cmd_method"):
        _ = stub.not_a_cmd_method
    stub.unset("dash_color", "x")
    assert stub.calls == [("unset", ("dash_color", "x"), {})]
    # Assigning still works, so a test can stand in its own answer for any method.
    stub.not_a_cmd_method = lambda: 1
    assert stub.not_a_cmd_method() == 1


def assert_parenthesized(queries, raws):
    for q in queries:
        for raw in raws:
            start = q.find(raw)
            while start != -1:
                assert start > 0
                assert q[start - 1] == "(", f"{raw!r} not parenthesized in {q!r}"
                start = q.find(raw, start + 1)


def test_parse_classes(monkeypatch):
    m = load_script()
    assert m.parse_classes("default") == list(DEFAULTS)
    assert m.parse_classes("hbond+hbond") == ["hbond"]
    assert m.parse_classes("metal+hbond") == ["hbond", "metal"]
    assert m.parse_classes("all") == m.valid_classes()
    assert all(name in m.DETECTORS for name in m.valid_classes())
    monkeypatch.delitem(m.DETECTORS, "metal")
    with pytest.raises(m.CmdException):
        m.parse_classes("metal")
    with pytest.raises(m.CmdException, match="hbond"):
        m.parse_classes("hbnd")


def test_class_tables():
    m = load_script()
    assert m.DEFAULT_CLASSES == DEFAULTS
    assert len(m.CLASS_ORDER) == 16
    assert m.CLASS_ORDER[:6] == DEFAULTS
    assert m.COLORS["hbond"] == (255, 255, 0)
    assert m.COLORS["clash_bad"] == (255, 136, 0)
    assert m.COLORS["clash_ugly"] == (255, 0, 0)
    assert "clash" not in m.COLORS
    assert set(m.COLORS) == {c for c in m.CLASS_ORDER if c != "clash"} | {"clash_bad", "clash_ugly"}


@pytest.mark.parametrize(("value", "expected"), [("0", False), ("1", True), (1, True), (0, False)])
def test_parse_flag(value, expected):
    assert load_script().parse_flag(value, "quiet") is expected


@pytest.mark.parametrize("value", ["2", "yes", 2, None])
def test_parse_flag_rejects(value):
    m = load_script()
    with pytest.raises(m.CmdException, match="heavy must be 0 or 1"):
        m.parse_flag(value, "heavy")


@pytest.mark.parametrize(
    ("counts", "message"),
    [
        ({"(lig)": 0}, "sel1 matched no atoms"),
        ({"(lig)": 3, "(site)": 0}, "sel2 matched no atoms"),
        ({"(lig)": 3, "(site)": 4, "((lig) and (site))": 1}, "sel1 and sel2 overlap"),
    ],
)
def test_validate_errors(counts, message):
    m = load_script()
    with pytest.raises(m.CmdException) as info:
        m.validate(StubCmd(counts), "lig", "site")
    assert str(info.value) == message


def test_validate_passes():
    m = load_script()
    m.validate(StubCmd({"(lig)": 3, "(site)": 4, "has:elem H": 2}), "lig", "site")


def test_no_hydrogens_is_not_an_error():
    m = load_script()
    m.validate(StubCmd({"(lig)": 3, "(site)": 4, "has:elem H": 0}), "lig", "site")


@pytest.mark.parametrize(("value", "expected"), [("auto", "auto"), (" Heavy ", "heavy"), ("explicit", "explicit")])
def test_parse_hydrogens(value, expected):
    assert load_script().parse_hydrogens(value) == expected


@pytest.mark.parametrize("value", ["none", 1, ""])
def test_parse_hydrogens_rejects(value):
    m = load_script()
    with pytest.raises(m.CmdException) as info:
        m.parse_hydrogens(value)
    assert str(info.value) == "hydrogens must be one of auto, explicit, heavy"


def test_selection_text_is_parenthesized():
    m = load_script()
    sel1, sel2 = "resn MK1 or resn HOH", "chain A and not hetatm"
    stub = StubCmd({"(resn MK1 or resn HOH)": 2, "(chain A and not hetatm)": 2, "has:elem H": 1})
    m.validate(stub, sel1, sel2)
    assert stub.queries[0] == "(resn MK1 or resn HOH)"
    assert stub.queries[1] == "(chain A and not hetatm)"
    assert "(resn MK1 or resn HOH)" in stub.queries[2]
    assert "(chain A and not hetatm)" in stub.queries[2]
    assert_parenthesized(stub.queries, [sel1, sel2])

    model = SimpleNamespace(atom=[], bond=[])
    stub = StubCmd({"has:elem H": 1}, model=model)
    m.read_structure(stub, sel1, sel2, ["metal", "hbond"], 1)
    assert stub.queries
    assert_parenthesized(stub.queries, [sel1, sel2])


def _model_atom(index, symbol, name, coord, *, resn="LIG", resi="1", chain="A", charge=0):
    return SimpleNamespace(
        index=index,
        symbol=symbol,
        name=name,
        resn=resn,
        resi=resi,
        chain=chain,
        coord=coord,
        formal_charge=charge,
        vdw=1.5,
    )


def _stub_model():
    atoms = [
        _model_atom(1, "O", "O1", [0.0, 0.0, 0.0]),
        _model_atom(2, "H", "H1", [0.9, 0.0, 0.0]),
        _model_atom(3, "N", "N", [3.0, 0.0, 0.0], resn="GLY", resi="5", chain="B"),
        _model_atom(4, "H", "H", [3.5, 0.8, 0.0], resn="GLY", resi="5", chain="B"),
        _model_atom(5, "Zn", "ZN", [0.0, 2.0, 0.0], resn="ZN", resi="9"),
        _model_atom(6, "C", "C1", [-1.4, 0.0, 0.0]),
    ]
    bonds = [
        SimpleNamespace(index=[0, 1], order=1),
        SimpleNamespace(index=[2, 3], order=1),
        SimpleNamespace(index=[0, 4], order=1),
        SimpleNamespace(index=[0, 5], order=1),
    ]
    return SimpleNamespace(atom=atoms, bond=bonds)


def _read(model=None, state=1, classes=("hbond", "metal")):
    m = load_script()
    index_sets = {
        "(lig)": [("m", 1), ("m", 2)],
        "(site)": [("m", 3)],
        "end:polymer.protein": [("m", 3), ("m", 4)],
        "end:solvent": [],
        "has:(metals)": [("m", 5)],
    }
    stub = StubCmd(model=model or _stub_model(), index_sets=index_sets, state=state)
    return m, stub, m.read_structure(stub, "lig", "site", list(classes), state)


def test_read_structure_sides_and_atoms():
    _m, stub, s = _read()
    by_index = {a.key[1]: a for a in s.atoms}
    assert by_index[1].key == ("m", 1)
    assert [by_index[i].side for i in (1, 2, 3, 4, 5, 6)] == [1, 1, 2, 2, 3, 0]
    assert by_index[3].is_protein
    assert not by_index[1].is_protein
    assert by_index[5].elem == "ZN"
    assert by_index[3].label() == "B/GLY 5/N"
    assert by_index[3].coord == (3.0, 0.0, 0.0)
    assert ("m", 2) in [k for k, _o in by_index[1].neighbors]
    assert stub.model_states == [1]


class _TwoObjectCmd(StubCmd):
    """A stub whose selections span two objects, each reading its own model."""

    def __init__(self, models, **kwargs):
        super().__init__(**kwargs)
        self.models = models

    def get_object_list(self, sel):
        self.queries.append(sel)
        return list(self.models)

    def get_model(self, sel, state):
        obj = next(o for o in self.models if f"and {o})" in sel)
        self.model = self.models[obj]
        return super().get_model(sel, state)


def _read_two_objects(side1_obj="1ubq", side2_obj="1ubq_m01000000", sides=None):
    """Read a Lys NZ in ``side1_obj`` against a Glu carboxylate in ``side2_obj``, same chain A."""
    m = load_script()
    lys = SimpleNamespace(
        atom=[
            _model_atom(1, "N", "NZ", [0.0, 0.0, 0.0], resn="LYS", resi="6", charge=1),
            _model_atom(2, "C", "CE", [-1.5, 0.0, 0.0], resn="LYS", resi="6"),
        ],
        bond=[SimpleNamespace(index=[0, 1], order=1)],
    )
    glu = SimpleNamespace(
        atom=[
            _model_atom(1, "C", "CD", [3.5, 1.0, 0.0], resn="GLU", resi="51"),
            _model_atom(2, "O", "OE1", [2.8, 0.2, 0.0], resn="GLU", resi="51"),
            _model_atom(3, "O", "OE2", [4.3, 1.2, 0.0], resn="GLU", resi="51", charge=-1),
            _model_atom(4, "C", "CG", [3.5, 2.5, 0.0], resn="GLU", resi="51"),
        ],
        bond=[
            SimpleNamespace(index=[0, 1], order=2),
            SimpleNamespace(index=[0, 2], order=1),
            SimpleNamespace(index=[0, 3], order=1),
        ],
    )
    index_sets = {
        "(lig)": [(side1_obj, 1), (side1_obj, 2)],
        "(site)": [(side2_obj, 1), (side2_obj, 2), (side2_obj, 3), (side2_obj, 4)],
        "end:polymer.protein": [],
        "end:solvent": [],
    }
    if sides is not None:
        index_sets["(lig)"], index_sets["(site)"] = sides
    stub = _TwoObjectCmd({side1_obj: lys, side2_obj: glu}, index_sets=index_sets)
    return m.read_structure(stub, "lig", "site", ["salt_bridge"], 1)


def _rows_for_two_objects():
    s = _read_two_objects()
    m = load_script()
    grid = m.Grid([a for a in s.atoms if a.side in (1, 2, 3)])
    rows = m.detect_salt_bridge(s, grid)
    return [m.to_dict(r, None, s) for r in rows]


def test_labels_carry_object_names_when_sides_span_objects():
    s = _read_two_objects(side1_obj="1ubq", side2_obj="1ubq_m01000000")
    assert all(a.label().startswith(("1ubq:", "1ubq_m01000000:")) for a in s.atoms)


def test_labels_carry_object_names_when_both_sides_span_the_same_objects():
    side1 = [("1ubq", 1), ("1ubq_m01000000", 1)]
    side2 = [("1ubq", 2), ("1ubq_m01000000", 2), ("1ubq_m01000000", 3), ("1ubq_m01000000", 4)]
    s = _read_two_objects(sides=(side1, side2))
    assert {a.key[0] for a in s.atoms if a.side == 1} == {a.key[0] for a in s.atoms if a.side == 2}
    assert all(a.label().startswith(("1ubq:", "1ubq_m01000000:")) for a in s.atoms)


def test_labels_unchanged_within_one_object():
    _m, _stub, s = _read()
    assert all(":" not in a.label() for a in s.atoms)


def test_table_and_dicts_name_both_objects():
    rows = _rows_for_two_objects()
    assert rows[0]["atoms1"] == ["1ubq:A/LYS 6/NZ"]
    assert rows[0]["atoms2"][0].startswith("1ubq_m01000000:A/GLU 51/")


def test_read_structure_selection_text():
    _m, stub, _s = _read()
    assert stub.get_model_selections
    for sel in stub.get_model_selections:
        assert sel.startswith("byres ((")
        assert "(lig) extend 1" in sel
        assert "(site) extend 1" in sel


def test_heavy_mode_drops_hydrogens():
    m = load_script()
    index_sets = {"(lig)": [("m", 1), ("m", 2)], "(site)": [("m", 3)], "end:polymer.protein": [], "end:solvent": []}
    stub = StubCmd(model=_stub_model(), index_sets=index_sets)
    s = m.read_structure(stub, "lig", "site", ["hbond"], 1, "heavy")
    assert s.hydrogen_mode == "heavy"
    assert not [a for a in s.atoms if a.elem == "H"]
    oxygen = next(a for a in s.atoms if a.key == ("m", 1))
    assert all(s.get(k).elem != "H" for k, _o in oxygen.neighbors)
    keep = m.read_structure(stub, "lig", "site", ["hbond"], 1)
    assert keep.hydrogen_mode == "auto"
    assert [a for a in keep.atoms if a.elem == "H"]


def test_interactions_rejects_bad_hydrogens_before_mutation(monkeypatch):
    m = load_script()
    stub = StubCmd({"(lig)": 3, "(site)": 4}, model=SimpleNamespace(atom=[], bond=[]))
    monkeypatch.setitem(sys.modules, "pymol", types.SimpleNamespace(cmd=stub, CmdException=m.CmdException))
    with pytest.raises(m.CmdException, match="hydrogens must be one of"):
        m.interactions("lig", "site", hydrogens="none")
    assert stub.calls == []


def test_read_structure_drops_metal_bonds():
    _m, _stub, s = _read()
    zinc = next(a for a in s.atoms if a.elem == "ZN")
    oxygen = next(a for a in s.atoms if a.key == ("m", 1))
    assert zinc.side == 3
    assert zinc.neighbors == []
    assert zinc.key not in [k for k, _o in oxygen.neighbors]
    assert ("m", 2) in [k for k, _o in oxygen.neighbors]


def test_read_structure_without_metal_class_skips_external_selection():
    _m, stub, _s = _read(classes=("hbond",))
    assert not any("metals" in q for q in stub.queries)


def test_read_structure_external_metal_needs_both_selections():
    _m, stub, _s = _read()
    metal = "(metals) within 3.5 of"
    assert f"({metal} (lig)) and ({metal} (site))" in "\n".join(stub.queries)
    assert not any(f"{metal} ((lig) or (site))" in q for q in stub.queries)


def test_read_structure_uses_current_state():
    m = load_script()
    stub = StubCmd(model=SimpleNamespace(atom=[], bond=[]), state=2)
    m.read_structure(stub, "lig", "site", ["hbond"], stub.get_state())
    assert stub.model_states == [2]


def test_interactions_passes_current_state(monkeypatch):
    m = load_script()
    stub = StubCmd(
        {"(lig)": 3, "(site)": 4, "has:elem H": 2},
        model=SimpleNamespace(atom=[], bond=[]),
        state=3,
    )
    monkeypatch.setitem(sys.modules, "pymol", types.SimpleNamespace(cmd=stub, CmdException=m.CmdException))
    assert m.interactions("lig", "site", quiet="1") == []
    assert stub.model_states == [3]


def _rows_for_table():
    m = load_script()

    def row(kind, grade, h_a, *, note=""):
        return m.Interaction(
            kind, grade, ("A/X 1/O",), ("B/Y 2/N",), {"h_a": h_a, "d_a": h_a + 1.0}, note, ("m", 1), ("m", 2)
        )

    rows = [
        row("salt_bridge", "medium", 3.5),
        row("hbond", "poor", 2.6),
        row("hbond", "good", 2.0),
        row("hbond", "good", 1.8),
    ]
    drawn = {0: "t_salt_bridge", 1: "t_hbond_poor", 2: "t_hbond", 3: "t_hbond"}
    return m, rows, drawn


def _structure():
    return load_script().Structure(
        [atom(1, "O", (0, 0, 0), side=1), atom(2, "N", (3, 0, 0), side=2), atom(3, "ZN", (0, 2, 0), side=3, name="ZN")]
    )


def test_format_table_sorts_and_counts():
    m, rows, drawn = _rows_for_table()
    text = m.format_table(rows, drawn, ["Backbone overrides: none"], _structure())
    lines = text.splitlines()
    body = [ln for ln in lines if ln.startswith(("hbond ", "salt_bridge "))]
    assert [ln.split()[0] for ln in body] == ["hbond", "hbond", "hbond", "salt_bridge"]
    assert [ln.split()[1] for ln in body] == ["good", "good", "poor", "medium"]
    assert "1.80" in body[0]
    assert "2.00" in body[1]
    assert "H..A" in body[0]
    assert body[0].split()[-1] == "yes"
    assert "poor" in body[2].split("  ")[-1]
    assert "hbond: good 2, medium 0, poor 1" in text
    assert "salt_bridge: good 0, medium 1, poor 0" in text
    assert "Backbone overrides: none" in text


def test_format_table_drawn_column():
    m, rows, drawn = _rows_for_table()
    text = m.format_table(rows, drawn, [], _structure())
    poor_line = next(ln for ln in text.splitlines() if ln.startswith("hbond ") and "2.60" in ln)
    good_line = next(ln for ln in text.splitlines() if ln.startswith("hbond ") and "1.80" in ln)
    assert poor_line.split()[-1] == "poor"
    assert good_line.split()[-1] == "yes"


def test_format_table_names_side3_and_empty():
    m = load_script()
    row = m.Interaction("metal", "ungraded", ("A/LIG 1/O",), (), {"d": 2.5}, "", ("m", 1), ("m", 3), (("m", 3),))
    text = m.format_table([row], {0: None}, [], _structure())
    assert "ZN" in text
    assert "ungraded" in text
    line = next(ln for ln in text.splitlines() if ln.startswith("metal "))
    cells = [c.strip() for c in line.split("  ") if c.strip()]
    # The drawn column sits before the note, which here is the "via" label of the external atom.
    assert cells[-2:] == ["no", "via A/LIG 1/ZN"]
    assert "no interactions" in m.format_table([], {}, [], _structure()).lower()


def test_to_dict_keys():
    m, rows, drawn = _rows_for_table()
    s = _structure()
    d = m.to_dict(rows[2], drawn[2], s)
    assert set(d) == {"class", "grade", "atoms1", "atoms2", "via", "measures", "note", "drawn", "object"}
    assert d["class"] == "hbond"
    assert d["atoms1"] == ["A/X 1/O"]
    assert d["via"] == []
    assert d["drawn"] is True
    assert d["object"] == "t_hbond"
    metal = m.Interaction("metal", "ungraded", ("A/LIG 1/O",), (), {"d": 2.5}, "", ("m", 1), ("m", 3), (("m", 3),))
    d = m.to_dict(metal, None, s)
    assert d["drawn"] is False
    assert d["object"] is None
    assert d["via"] == ["A/LIG 1/ZN"]


# The prefix ``draw`` stages and sets aside objects under when the fixed_prefix fixture is used.
PREFIX = "_hp_0000abcd_"


@pytest.fixture
def fixed_prefix(monkeypatch):
    monkeypatch.setattr(load_script().secrets, "token_hex", lambda n: "0000abcd")


@pytest.mark.usefixtures("fixed_prefix")
def test_draw_groups_and_objects():
    m, rows, _drawn = _rows_for_table()
    rows.append(
        m.Interaction(
            "pi_pi",
            "good",
            ("A/F 1/ring6",),
            ("B/F 2/ring6",),
            {"d": 3.8},
            "",
            m.Centroid("A/F 1/ring6", (0, 0, 0)),
            m.Centroid("B/F 2/ring6", (0, 0, 3.8)),
        )
    )
    rows.append(m.Interaction("metal", "ungraded", ("A/L 1/O",), (), {"d": 2.5}, "", ("m", 1), ("m", 3)))
    stub = StubCmd()
    mapping = m.draw(stub, "t", rows, _structure())
    assert mapping == {
        0: "t_salt_bridge",
        1: "t_hbond_poor",
        2: "t_hbond",
        3: "t_hbond",
        4: "t_pi_pi",
        5: None,
    }
    names = [c[0] for c in stub.calls]
    assert not any("*" in str(c[1]) for c in stub.calls if c[0] == "delete")
    assert names.count("distance") == 5
    distances = [c for c in stub.calls if c[0] == "distance"]
    assert distances[0][1][1:] == ("(m and index 1)", "(m and index 2)")
    assert any(c[0] == "pseudoatom" and c[1][0] == f"{PREFIX}new_centroids" for c in stub.calls)
    assert ("disable", (f"{PREFIX}new_hbond_poor",), {}) in stub.calls
    assert ("hide", ("labels", f"{PREFIX}new_hbond"), {}) in stub.calls
    assert ("set_color", ("hp_hbond", [255, 255, 0]), {}) in stub.calls
    assert ("set", ("dash_color", "hp_hbond", f"{PREFIX}new_hbond"), {}) in stub.calls
    assert ("set", ("dash_color", "hp_hbond", f"{PREFIX}new_hbond_poor"), {}) in stub.calls
    group = next(c for c in stub.calls if c[0] == "group")
    assert group[1][0] == "t"
    for member in ("t_hbond", "t_hbond_poor", "t_salt_bridge", "t_pi_pi", "t_centroids"):
        assert member in group[1][1]
        assert stub.groups[member] == "t"
    assert not any(n.startswith("_hp_") for n in stub.objects)


def test_draw_clash_objects():
    m = load_script()
    rows = [
        m.Interaction("clash", "bad", ("A/X 1/C",), ("B/Y 2/C",), {"d": 2.9}, "", ("m", 1), ("m", 2)),
        m.Interaction("clash", "ugly", ("A/X 1/C",), ("B/Y 2/C",), {"d": 2.0}, "", ("m", 1), ("m", 2)),
    ]
    stub = StubCmd()
    mapping = m.draw(stub, "t", rows, _structure())
    assert mapping == {0: "t_clash_bad", 1: "t_clash_ugly"}
    assert ("set_color", ("hp_clash_bad", [255, 136, 0]), {}) in stub.calls
    assert not any(c[0] == "disable" for c in stub.calls)


@pytest.mark.usefixtures("fixed_prefix")
def test_draw_clash_colours_per_object():
    m = load_script()
    rows = [
        m.Interaction("clash", "bad", ("A/X 1/C",), ("B/Y 2/C",), {"d": 2.9}, "", ("m", 1), ("m", 2)),
        m.Interaction("clash", "ugly", ("A/X 1/C",), ("B/Y 2/C",), {"d": 2.0}, "", ("m", 1), ("m", 2)),
    ]
    stub = StubCmd()
    m.draw(stub, "t", rows, _structure())
    assert ("set_color", ("hp_clash_ugly", [255, 0, 0]), {}) in stub.calls
    assert ("set", ("dash_color", "hp_clash_bad", f"{PREFIX}new_clash_bad"), {}) in stub.calls
    assert ("set", ("dash_color", "hp_clash_ugly", f"{PREFIX}new_clash_ugly"), {}) in stub.calls
    group = next(c for c in stub.calls if c[0] == "group")
    assert "t_clash_bad" in group[1][1]
    assert "t_clash_ugly" in group[1][1]


@pytest.mark.usefixtures("fixed_prefix")
def test_draw_water_bridge_is_two_dashes_to_the_water():
    m = load_script()
    row = m.Interaction(
        "water_bridge",
        "good",
        ("A/X 1/N",),
        ("B/Y 2/O",),
        {"leg1": 2.8, "leg2": 2.9},
        "",
        ("m", 1),
        ("m", 2),
        (("m", 3),),
    )
    metal = m.Interaction("metal", "good", ("A/X 1/O",), (), {"d": 2.1}, "", ("m", 1), ("m", 4), (("m", 4),))
    stub = StubCmd()
    mapping = m.draw(stub, "t", [row, metal], _structure())
    assert mapping == {0: "t_water_bridge", 1: "t_metal"}
    distances = [c[1] for c in stub.calls if c[0] == "distance"]
    assert distances == [
        (f"{PREFIX}new_water_bridge", "(m and index 1)", "(m and index 3)"),
        (f"{PREFIX}new_water_bridge", "(m and index 2)", "(m and index 3)"),
        (f"{PREFIX}new_metal", "(m and index 1)", "(m and index 4)"),
    ]
    assert ("set_color", ("hp_water_bridge", [0, 0, 255]), {}) in stub.calls


def test_draw_without_rows_deletes_only():
    m = load_script()
    stub = StubCmd()
    assert m.draw(stub, "t", [], _structure()) == {}
    assert not any(c[0] in ("group", "distance") for c in stub.calls)
    assert not any(c[0] == "delete" for c in stub.calls)


@pytest.mark.usefixtures("fixed_prefix")
def test_draw_deletes_only_this_commands_objects():
    m = load_script()
    stub = StubCmd(
        objects={
            "interactions": "object:group",
            "interactions_hbond": "object:measurement",
            "interactions_hbond_poor": "object:measurement",
            "interactions_clash_ugly": "object:measurement",
            "interactions_centroids": "object:molecule",
            "interactions_old": "object:molecule",
            "interactions_mysurface": "object:surface",
        },
        groups={
            "interactions_hbond": "interactions",
            "interactions_hbond_poor": "interactions",
            "interactions_clash_ugly": "interactions",
            "interactions_centroids": "interactions",
        },
    )
    m.draw(stub, "interactions", [], _structure())
    deleted = [c[1][0] for c in stub.calls if c[0] == "delete"]
    # Each owned object and the group are renamed aside under the run's prefix, then deleted.
    assert sorted(deleted) == sorted(
        f"{PREFIX}old_{suffix}" for suffix in ("group", "hbond", "hbond_poor", "clash_ugly", "centroids")
    )
    assert stub.objects == {"interactions_old": "object:molecule", "interactions_mysurface": "object:surface"}


@pytest.mark.usefixtures("fixed_prefix")
def test_draw_rerun_stages_then_replaces_members():
    m = load_script()
    stub = StubCmd(
        objects={"foo": "object:group", "foo_hbond": "object:measurement", "foo_old": "object:molecule"},
        groups={"foo_hbond": "foo"},
    )
    row = m.Interaction("hbond", "good", (), (), {}, "", ("m", 1), ("m", 2))
    m.draw(stub, "foo", [row], _structure())
    names = [c[0] for c in stub.calls]
    assert [c[1][0] for c in stub.calls if c[0] == "delete"] == [f"{PREFIX}old_hbond", f"{PREFIX}old_group"]
    # The new output is drawn before any of the old output is touched.
    assert names.index("distance") < names.index("set_name")
    assert stub.objects == {"foo": "object:group", "foo_hbond": "object:measurement", "foo_old": "object:molecule"}
    assert stub.groups == {"foo_hbond": "foo"}


@pytest.mark.usefixtures("fixed_prefix")
def test_draw_rerun_moves_foreign_members_out_before_deleting_the_group():
    m = load_script()
    stub = StubCmd(
        objects={
            "foo": "object:group",
            "foo_hbond": "object:measurement",
            "my_obj": "object:molecule",
            "other": "object:molecule",
        },
        groups={"foo_hbond": "foo", "my_obj": "foo", "other": ""},
    )
    row = m.Interaction("hbond", "good", (), (), {}, "", ("m", 1), ("m", 2))
    m.draw(stub, "foo", [row], _structure())
    calls = [(c[0], c[1][0]) for c in stub.calls if c[0] in ("ungroup", "delete")]
    assert calls == [("ungroup", "my_obj"), ("delete", f"{PREFIX}old_hbond"), ("delete", f"{PREFIX}old_group")]
    assert ("delete", "my_obj") not in calls


@pytest.mark.usefixtures("fixed_prefix")
def test_draw_moves_foreign_nested_group_out_without_deleting_it():
    m = load_script()
    stub = StubCmd(
        objects={"foo": "object:group", "sub": "object:group", "sub_a": "object:molecule"},
        groups={"sub": "foo", "sub_a": "sub"},
    )
    m.draw(stub, "foo", [], _structure())
    moves = [(c[0], c[1][0], c[2]) for c in stub.calls if c[0] in ("ungroup", "group", "delete")]
    # A group is raised to the top level; ungroup would act on its members instead.
    assert moves == [("group", "sub", {"action": "raise"}), ("delete", f"{PREFIX}old_group", {})]
    assert stub.objects == {"sub": "object:group", "sub_a": "object:molecule"}


@pytest.mark.parametrize(
    ("objects", "groups"),
    [
        ({"foo_hbond": "object:measurement"}, {}),
        ({"foo": "object:group", "foo_hbond": "object:measurement"}, {}),
        ({"foo": "object:group", "foo_hbond": "object:measurement"}, {"foo_hbond": "other"}),
        ({"foo_centroids": "object:molecule"}, {"foo_centroids": "foo"}),
    ],
)
def test_draw_refuses_unowned_child_without_mutation(objects, groups):
    m = load_script()
    stub = StubCmd(objects=objects, groups=groups)
    with pytest.raises(m.CmdException, match="choose another name"):
        m.draw(stub, "foo", [], _structure())
    assert stub.calls == []


@pytest.mark.parametrize(
    ("objects", "groups", "counts"),
    [
        # A nested group: deleting it would also delete everything inside it.
        (
            {"foo": "object:group", "foo_hbond": "object:group", "inner": "object:molecule"},
            {"foo_hbond": "foo", "inner": "foo_hbond"},
            {},
        ),
        ({"foo": "object:group", "foo_hbond": "object:molecule"}, {"foo_hbond": "foo"}, {}),
        ({"foo": "object:group", "foo_clash_bad": "object:molecule"}, {"foo_clash_bad": "foo"}, {}),
        # A molecule named like the centroids object whose atoms are not centroid pseudoatoms.
        (
            {"foo": "object:group", "foo_centroids": "object:molecule"},
            {"foo_centroids": "foo"},
            {"has:(foo_centroids) and not": 12},
        ),
        ({"foo": "object:group", "foo_centroids": "object:measurement"}, {"foo_centroids": "foo"}, {}),
    ],
)
def test_draw_refuses_reserved_member_of_wrong_type(objects, groups, counts):
    m = load_script()
    stub = StubCmd(counts, objects=objects, groups=groups)
    reserved = next(n for n in objects if n.startswith("foo_"))
    with pytest.raises(m.CmdException, match=f"{reserved}.*choose another name"):
        m.draw(stub, "foo", [], _structure())
    assert stub.calls == []


@pytest.mark.usefixtures("fixed_prefix")
def test_genuine_centroids_object_is_checked_for_pseudoatoms():
    m = load_script()
    stub = StubCmd(
        objects={"foo": "object:group", "foo_centroids": "object:molecule"},
        groups={"foo_centroids": "foo"},
    )
    m.draw(stub, "foo", [], _structure())
    assert "(foo_centroids) and not (resn PSD and elem PS and name c*)" in stub.queries
    assert [c[1][0] for c in stub.calls if c[0] == "delete"] == [f"{PREFIX}old_centroids", f"{PREFIX}old_group"]


def test_interactions_rejects_reserved_molecule_in_group_before_mutation(monkeypatch):
    m = load_script()
    stub = StubCmd(
        {"(lig)": 3, "(site)": 4, "has:elem H": 2},
        model=SimpleNamespace(atom=[], bond=[]),
        objects={"foo": "object:group", "foo_hbond": "object:molecule"},
        groups={"foo_hbond": "foo"},
    )
    monkeypatch.setitem(sys.modules, "pymol", types.SimpleNamespace(cmd=stub, CmdException=m.CmdException))
    with pytest.raises(m.CmdException, match=r"foo_hbond.*choose another name"):
        m.interactions("lig", "site", name="foo", classes="all", quiet="1")
    assert stub.calls == []


@pytest.mark.parametrize("child", ["foo_hbond", "foo_clash_bad", "foo_centroids", "foo_ch_pi_poor"])
def test_interactions_rejects_unowned_child_before_mutation(monkeypatch, child):
    m = load_script()
    stub = StubCmd(
        {"(lig)": 3, "(site)": 4, "has:elem H": 2},
        model=SimpleNamespace(atom=[], bond=[]),
        objects={child: "object:measurement"},
    )
    monkeypatch.setitem(sys.modules, "pymol", types.SimpleNamespace(cmd=stub, CmdException=m.CmdException))
    with pytest.raises(m.CmdException, match=f"{child}.*choose another name"):
        m.interactions("lig", "site", name="foo", classes="all", quiet="1")
    assert stub.calls == []


def test_draw_refuses_non_group_name():
    m = load_script()
    stub = StubCmd(objects={"interactions": "object:molecule"})
    with pytest.raises(m.CmdException, match="not a group"):
        m.draw(stub, "interactions", [], _structure())
    assert not any(c[0] == "delete" for c in stub.calls)


@pytest.mark.parametrize("name", ["*", "a b", "x_*", "1abc", "", "a|b", "a)"])
def test_interactions_rejects_unsafe_name_before_mutation(monkeypatch, name):
    m = load_script()
    stub = StubCmd({"(lig)": 3, "(site)": 4, "has:elem H": 2}, model=SimpleNamespace(atom=[], bond=[]))
    monkeypatch.setitem(sys.modules, "pymol", types.SimpleNamespace(cmd=stub, CmdException=m.CmdException))
    with pytest.raises(m.CmdException, match="letters, digits and underscores"):
        m.interactions("lig", "site", name=name, classes="all", quiet="1")
    assert stub.calls == []


@pytest.mark.parametrize(("name", "legal"), [("b", "b_"), ("first", "first_"), ("B", "B_")])
def test_interactions_rejects_name_pymol_would_rename_before_mutation(monkeypatch, name, legal):
    m = load_script()
    stub = StubCmd({"(lig)": 3, "(site)": 4, "has:elem H": 2}, model=SimpleNamespace(atom=[], bond=[]))
    monkeypatch.setitem(sys.modules, "pymol", types.SimpleNamespace(cmd=stub, CmdException=m.CmdException))
    with pytest.raises(m.CmdException, match=f"name '{name}' would be renamed '{legal}' by PyMOL"):
        m.interactions("lig", "site", name=name, classes="all", quiet="1")
    assert stub.calls == []


def test_validate_name_rejects_name_whose_objects_pymol_would_cut():
    m = load_script()
    # The group name fits in PyMOL's 255 characters, but the longest object name built from it does not.
    name = "n" * 236
    with pytest.raises(m.CmdException, match=f"object '{name}_aromatic_hbond_poor' for name '{name}' would be renamed"):
        m.validate_name(StubCmd(), name)


def test_validate_name_accepts_name_pymol_keeps():
    m = load_script()
    assert m.validate_name(StubCmd(), "a") == []


@pytest.mark.parametrize("name", ["all", "NONE", "sele", "enabled", "visible", "center", "origin"])
def test_validate_name_rejects_reserved_words(name):
    m = load_script()
    # A stub that keeps every name, so the fixed list alone must refuse these.
    stub = StubCmd()
    stub.get_legal_name = lambda n: n
    with pytest.raises(m.CmdException, match=f"name '{name}' is reserved by PyMOL"):
        m.validate_name(stub, name)
    assert stub.calls == []


def test_reserved_names_match_what_draw_creates():
    m = load_script()
    created = set()
    for kind in m.CLASS_ORDER:
        grades = ("bad", "ugly") if kind == "clash" else m._INTERACTION_GRADES
        for grade in grades:
            row = m.Interaction(kind, grade, (), (), {}, "", ("m", 1), ("m", 2))
            created.add(m._object_name("x", row))
    created.add("x_centroids")
    reserved = m._reserved_names("x")
    assert set(reserved) == created
    assert len(reserved) == len(created)
    assert "x_clash" not in reserved
    assert "x_clash_poor" not in reserved


def test_interactions_rejects_non_group_name_before_mutation(monkeypatch):
    m = load_script()
    stub = StubCmd(
        {"(lig)": 3, "(site)": 4, "has:elem H": 2},
        model=SimpleNamespace(atom=[], bond=[]),
        objects={"interactions": "object:molecule"},
    )
    monkeypatch.setitem(sys.modules, "pymol", types.SimpleNamespace(cmd=stub, CmdException=m.CmdException))
    with pytest.raises(m.CmdException, match="not a group"):
        m.interactions("lig", "site", classes="all", quiet="1")
    assert stub.calls == []


PREVIOUS_RUN = {
    "interactions": "object:group",
    "interactions_hbond": "object:measurement",
    "interactions_centroids": "object:molecule",
}
PREVIOUS_GROUPS = {"interactions_hbond": "interactions", "interactions_centroids": "interactions"}


def _previous_run(**kwargs):
    """A session holding the output of an earlier ``interactions`` run."""
    return StubCmd(objects=dict(PREVIOUS_RUN), groups=dict(PREVIOUS_GROUPS), **kwargs)


def _rerun_rows():
    """Rows that stage every kind of call: distances, centroids, colours and a disabled Poor object."""
    m = load_script()
    hbond = m.Interaction("hbond", "good", (), (), {}, "", ("m", 1), ("m", 2))
    poor = m.Interaction("hbond", "poor", (), (), {}, "", ("m", 1), ("m", 2))
    stack = m.Interaction(
        "pi_pi", "good", (), (), {}, "", m.Centroid("A/F 1/ring6", (0, 0, 0)), m.Centroid("B/F 2/ring6", (0, 0, 3.8))
    )
    return [hbond, poor, stack]


def _assert_old_output_intact(stub):
    assert stub.objects == PREVIOUS_RUN
    assert stub.groups == PREVIOUS_GROUPS
    assert not any(n.startswith("_hp_") for n in stub.objects)


def _assert_new_output_published(stub):
    for member in ("interactions_hbond", "interactions_hbond_poor", "interactions_pi_pi", "interactions_centroids"):
        assert stub.groups[member] == "interactions"
    assert stub.objects["interactions"] == "object:group"


@pytest.mark.parametrize(
    ("method", "n"), [("distance", 1), ("distance", 2), ("pseudoatom", 1), ("set_color", 1), ("disable", 1)]
)
def test_stage_failure_keeps_old_output(method, n):
    m = load_script()
    stub = _previous_run(fail={method: n})
    with pytest.raises(m.CmdException, match=f"injected {method}"):
        m.draw(stub, "interactions", _rerun_rows(), _structure())
    _assert_old_output_intact(stub)
    stub.fail = {}
    m.draw(stub, "interactions", _rerun_rows(), _structure())
    _assert_new_output_published(stub)
    assert not any(obj.startswith("_hp_") for obj in stub.objects)


# Commit step 1 renames interactions_hbond, interactions_centroids, then the group (set_name 1-3);
# step 2 renames the four staged objects (set_name 4-7), then groups them.
@pytest.mark.parametrize(
    ("fail", "fail_after"),
    [
        ({"set_name": 1}, {}),
        ({"set_name": 3}, {}),
        ({"set_name": 4}, {}),
        ({"set_name": 6}, {}),
        ({"group": 1}, {}),
        ({}, {"group": 1}),
    ],
)
def test_commit_failure_rolls_back(fail, fail_after):
    m = load_script()
    stub = _previous_run(fail=fail, fail_after=fail_after)
    with pytest.raises(m.CmdException, match="injected"):
        m.draw(stub, "interactions", _rerun_rows(), _structure())
    _assert_old_output_intact(stub)
    stub.fail, stub.fail_after = {}, {}
    m.draw(stub, "interactions", _rerun_rows(), _structure())
    _assert_new_output_published(stub)
    assert not any(n.startswith("_hp_") for n in stub.objects)


CUSTOM_HBOND = (0.1, 0.2, 0.3)


def test_failed_undo_step_still_restores_colours():
    # set_name 1-7 commit, group 1 fails, and set_name 8 is the first undo step.
    m = load_script()
    stub = _previous_run(colors={"hp_hbond": CUSTOM_HBOND}, fail={"group": 1, "set_name": 8})
    with pytest.raises(m.CmdException, match=r"undoing the run failed .*leaving: .*_hp_") as caught:
        m.draw(stub, "interactions", _rerun_rows(), _structure())
    assert "restoring colours failed" not in str(caught.value)
    assert stub.colors["hp_hbond"] == CUSTOM_HBOND


def test_failed_colour_restore_is_reported():
    # The object steps all succeed; set_color 4 is the restore, after three staging calls.
    m = load_script()
    stub = _previous_run(colors={"hp_hbond": CUSTOM_HBOND}, fail={"group": 1, "set_color": 4})
    with pytest.raises(m.CmdException, match=r"injected group failure; restoring colours failed \(") as caught:
        m.draw(stub, "interactions", _rerun_rows(), _structure())
    assert "injected set_color failure" in str(caught.value)
    assert "leaving:" in str(caught.value)
    _assert_old_output_intact(stub)


# Stage colours hp_hbond twice (hbond, hbond_poor), then hp_pi_pi (set_color 3), then disables.
@pytest.mark.parametrize(
    ("fail", "fail_after"),
    [
        ({"set_color": 3}, {}),
        ({"disable": 1}, {}),
        ({"set_name": 4}, {}),
        ({"group": 1}, {}),
        ({}, {"group": 1}),
    ],
)
def test_failed_run_restores_redefined_colours(fail, fail_after):
    # The previous output's dashes refer to hp_hbond by name, so a user's custom RGB for it must
    # survive a run that fails, whether in staging or in the commit.
    m = load_script()
    stub = _previous_run(colors={"hp_hbond": CUSTOM_HBOND}, fail=fail, fail_after=fail_after)
    with pytest.raises(m.CmdException, match="injected"):
        m.draw(stub, "interactions", _rerun_rows(), _structure())
    assert ("set_color", ("hp_hbond", [255, 255, 0]), {}) in stub.calls
    assert stub.colors["hp_hbond"] == CUSTOM_HBOND
    _assert_old_output_intact(stub)


def test_successful_run_redefines_colours():
    m = load_script()
    stub = _previous_run(colors={"hp_hbond": CUSTOM_HBOND})
    m.draw(stub, "interactions", _rerun_rows(), _structure())
    assert stub.colors["hp_hbond"] == (255, 255, 0)
    assert stub.colors["hp_pi_pi"] == tuple(m.COLORS["pi_pi"])


def test_failed_undo_lists_leftover_objects():
    m = load_script()
    # The group call fails, then the first undo rename (set_name 8) fails too.
    stub = _previous_run(fail={"group": 1, "set_name": 8})
    with pytest.raises(m.CmdException, match="injected group failure") as caught:
        m.draw(stub, "interactions", _rerun_rows(), _structure())
    left = sorted(n for n in stub.objects if n.startswith("_hp_"))
    assert left
    for obj in left:
        assert obj in str(caught.value)


def test_failure_after_publish_keeps_new_output():
    m = load_script()
    stub = _previous_run(fail={"delete": 1})
    with pytest.raises(m.CmdException, match="injected delete"):
        m.draw(stub, "interactions", _rerun_rows(), _structure())
    _assert_new_output_published(stub)


def test_publish_runs_after_backups_are_deleted():
    m = load_script()
    stub = _previous_run()
    seen = []

    def publish():
        seen.append(dict(stub.objects))
        raise m.CmdException("publish failed")

    with pytest.raises(m.CmdException, match="publish failed"):
        m.draw(stub, "interactions", _rerun_rows(), _structure(), publish)
    assert len(seen) == 1
    assert not any(n.startswith("_hp_") for n in seen[0])
    _assert_new_output_published(stub)


def test_prefix_avoids_existing_names(monkeypatch):
    m = load_script()
    draws = iter(["00000000", "11111111"])
    monkeypatch.setattr(m.secrets, "token_hex", lambda n: next(draws))
    stub = _previous_run()
    stub.objects["_hp_00000000_x"] = "object:molecule"
    m.draw(stub, "interactions", _rerun_rows(), _structure())
    staged = [c[1][0] for c in stub.calls if c[0] in ("distance", "pseudoatom")]
    assert staged
    assert all(n.startswith("_hp_11111111_new_") for n in staged)
    assert "_hp_00000000_x" in stub.objects


def test_rerun_ends_with_only_new_objects():
    m = load_script()
    stub = _previous_run()
    rows = [
        m.Interaction("salt_bridge", "good", (), (), {}, "", ("m", 1), ("m", 2)),
        m.Interaction("hbond", "poor", (), (), {}, "", ("m", 1), ("m", 2)),
    ]
    mapping = m.draw(stub, "interactions", rows, _structure())
    assert mapping == {0: "interactions_salt_bridge", 1: "interactions_hbond_poor"}
    assert stub.objects == {
        "interactions": "object:group",
        "interactions_salt_bridge": "object:measurement",
        "interactions_hbond_poor": "object:measurement",
    }
    assert stub.groups == {"interactions_salt_bridge": "interactions", "interactions_hbond_poor": "interactions"}


def _backbone_structure(offset=0):
    """The backbone fixture, its atom indices raised by ``offset`` as an edit earlier in the object would."""
    atoms = [
        atom(offset + 1, "N", (0, 0, 0), side=1, name="N", resn="GLY", resi="27", chain="B", protein=True),
        atom(offset + 2, "H", (0, 1, 0), side=1, name="H", resn="GLY", resi="27", chain="B", protein=True),
        atom(offset + 3, "O", (5, 0, 0), side=2, name="O", resn="ASP", resi="29", chain="B", protein=True),
        atom(offset + 4, "C", (9, 0, 0), side=2, name="C", resn="ALA", resi="30", chain="B", protein=True),
        atom(offset + 5, "O", (13, 0, 0), side=2, name="OD1", resn="ASP", resi="31", chain="B", protein=True),
        atom(offset + 6, "N", (17, 0, 0), side=1, name="N", resn="LIG", resi="1", chain="A"),
        atom(offset + 7, "C", (0, -1.5, 0), side=0, name="CA", resn="GLY", resi="27", chain="B", protein=True),
        atom(offset + 8, "C", (5, -1.2, 0), side=0, name="C", resn="ASP", resi="29", chain="B", protein=True),
        atom(offset + 9, "C", (5, -2.7, 0), side=0, name="CA", resn="ASP", resi="29", chain="B", protein=True),
        atom(offset + 10, "C", (9, -1.5, 0), side=0, name="CA", resn="ALA", resi="30", chain="B", protein=True),
    ]
    for i, j in ((0, 1), (0, 6), (2, 7), (7, 8), (3, 9)):
        bond(atoms, i, j)
    return load_script().Structure(atoms)


def _object_atoms(atoms):
    """The ``atoms`` table of a ``StubCmd`` whose molecules hold ``atoms``."""
    names = ("segi", "chain", "resi", "name", "alt")
    return [{"model": a.key[0], "index": a.key[1], **{n: getattr(a, n) for n in names}} for a in atoms]


def _backbone_atoms(*indices, offset=0):
    """The backbone fixture's atoms ``indices``, at the indices an edit that shifted them by ``offset`` gave them."""
    s = _backbone_structure(offset)
    return [s.get(("m", offset + i)) for i in indices]


def _ix(m, kind, grade, k1, k2):
    return m.Interaction(kind, grade, ("a",), ("b",), {"h_a": 2.0}, "", ("m", k1), ("m", k2))


HELPER = "cartoon_side_chain_helper"


def _sel(index):
    return f"(m and index {index})"


def _helper_calls(stub):
    """The ``set`` and ``unset`` calls on the backbone helper, as (method, args)."""
    return [(c[0], c[1]) for c in stub.calls if c[0] in ("set", "unset") and c[1][0] == HELPER]


@pytest.fixture
def inherited_settings(monkeypatch):
    """Report every atom as having no own helper value, since the stub cannot run the scratch-copy probe."""
    monkeypatch.setattr(load_script(), "atom_setting", lambda cmd, setting, obj, index: None)


@pytest.mark.usefixtures("inherited_settings")
def test_backbone_overrides_paths():
    m = load_script()
    s = _backbone_structure()
    rows = [
        _ix(m, "hbond", "good", 2, 5),  # hydrogen on a backbone N takes the N path
        _ix(m, "hbond", "medium", 3, 6),  # backbone O; the ligand N is not protein
        _ix(m, "n_pi_star", "good", 4, 6),  # backbone C
    ]
    stub = StubCmd()
    changed = m.apply_backbone_overrides(stub, "t", rows, s)
    # N path: N, CA and the H on N; O path: O, C and CA; C path: C and CA.
    assert _helper_calls(stub) == [("set", (HELPER, 0, _sel(i))) for i in (1, 7, 2, 3, 8, 9, 4, 10)]
    assert changed == [
        "B/GLY 27/N",
        "B/GLY 27/CA",
        "B/GLY 27/H",
        "B/ASP 29/O",
        "B/ASP 29/C",
        "B/ASP 29/CA",
        "B/ALA 30/C",
        "B/ALA 30/CA",
    ]


@pytest.mark.parametrize(
    ("anchor", "path"),
    [
        (1, [1, 7, 2]),  # N: N, CA and the H on N
        (3, [3, 8, 9]),  # O: O, C and CA
        (4, [4, 10]),  # C: C and CA
        (7, [7]),  # CA: CA alone
    ],
)
def test_override_selection_follows_path(anchor, path):
    m = load_script()
    s = _backbone_structure()
    atoms = m._override_atoms(s, s.get(("m", anchor)))
    assert [a.key for a in atoms] == [("m", i) for i in path]


@pytest.mark.usefixtures("inherited_settings")
@pytest.mark.parametrize("grade", ["bad", "ugly"])
def test_backbone_overrides_include_drawn_clash_grades(grade):
    m = load_script()
    s = _backbone_structure()
    rows = [_ix(m, "clash", grade, 3, 6)]  # backbone O against the ligand N
    stub = StubCmd()
    changed = m.apply_backbone_overrides(stub, "t", rows, s)
    assert changed == ["B/ASP 29/O", "B/ASP 29/C", "B/ASP 29/CA"]
    assert ("set", (HELPER, 0, _sel(3))) in _helper_calls(stub)


def test_backbone_overrides_skip_poor_undrawn_and_side_chain():
    m = load_script()
    s = _backbone_structure()
    rows = [_ix(m, "hbond", "poor", 1, 6), _ix(m, "metal", "ungraded", 3, 6), _ix(m, "hbond", "good", 5, 6)]
    stub = StubCmd()
    assert m.apply_backbone_overrides(stub, "t", rows, s) == []
    assert _helper_calls(stub) == []


def test_backbone_overrides_skip_hydrogen_off_backbone_n():
    m = load_script()
    atoms = [
        atom(1, "N", (0, 0, 0), side=1, name="NZ", resn="LYS", resi="3", chain="A", protein=True),
        atom(2, "H", (0, 1, 0), side=1, name="HZ1", resn="LYS", resi="3", chain="A", protein=True),
        atom(3, "O", (3, 0, 0), side=2),
    ]
    bond(atoms, 0, 1)
    s = m.Structure(atoms)
    stub = StubCmd()
    assert m.apply_backbone_overrides(stub, "t", [_ix(m, "hbond", "good", 2, 3)], s) == []


def _session(**kwargs):
    """A session holding molecule ``m`` with the atoms of the backbone fixture."""
    objects = {"m": "object:molecule", **kwargs.pop("objects", {})}
    kwargs.setdefault("atoms", _object_atoms(_backbone_structure().atoms))
    return StubCmd(objects=objects, **kwargs)


def _atom_entry(stub, index):
    [entry] = [a for a in stub.atoms if (a["model"], a["index"]) == ("m", index)]
    return entry


def _seed(stub, *claims):
    """Mark ``(index, prior, holders)`` claims on backbone fixture atoms of ``stub``, as a run would."""
    for index, prior, holders in claims:
        p = _atom_entry(stub, index)["p"]
        p.hp_ix_prior, p.hp_ix_holders, p.hp_ix_mark = prior, holders, 1


def _claimed(stub):
    """Map the index of every atom of ``m`` carrying any claim property to its (prior, holders, mark)."""
    found = {}
    for a in stub.atoms:
        values = (a["p"].hp_ix_prior, a["p"].hp_ix_holders, a["p"].hp_ix_mark)
        if a["model"] == "m" and values != (None, None, None):
            found[a["index"]] = values
    return found


def _shift(stub, by):
    """Add ``by`` atoms of another identity ahead of the atoms of ``stub``, which keep their properties.

    The added atoms take indices 1 to ``by``, so every old index now names another atom.
    """
    for a in stub.atoms:
        a["index"] += by
    added = [
        {"model": "m", "index": i, "segi": "", "chain": "B", "resi": "26", "name": f"H{i}", "alt": ""}
        for i in range(1, by + 1)
    ]
    stub.atoms[:0] = [{**a, "p": AtomProperties()} for a in added]


def _renumber_without(stub, removed):
    """Delete the backbone fixture's atoms ``removed`` from ``stub`` and renumber the rest, as PyMOL does.

    :returns: The renumbered structure, as a re-run would read it.
    """
    kept = [a for a in _backbone_structure().atoms if a.key[1] not in removed]
    new_key = {a.key: ("m", i) for i, a in enumerate(kept, 1)}
    stub.atoms = [entry for entry in stub.atoms if entry["index"] not in removed]
    for entry in stub.atoms:
        entry["index"] = new_key["m", entry["index"]][1]
    return load_script().Structure(
        dataclasses.replace(a, key=new_key[a.key], neighbors=[(new_key[k], o) for k, o in a.neighbors if k in new_key])
        for a in kept
    )


def test_claim_is_written_in_one_alter_call(monkeypatch):
    m = load_script()
    monkeypatch.setattr(m, "atom_setting", lambda cmd, setting, obj, index: None)
    stub = _session()
    m.apply_overrides(stub, "a", _backbone_atoms(1))
    expression = "p.hp_ix_prior = v_prior; p.hp_ix_holders = v_holders; p.hp_ix_mark = v_mark"
    assert [c for c in stub.calls if c[0] == "alter"] == [
        ("alter", (_sel(1), expression), {"space": {"v_prior": -1, "v_holders": "a", "v_mark": 1}})
    ]
    stub.calls.clear()
    m.restore_overrides(stub, "a")
    assert [c for c in stub.calls if c[0] == "alter"] == [
        ("alter", (_sel(1), expression), {"space": {"v_prior": None, "v_holders": None, "v_mark": None}})
    ]


@pytest.mark.usefixtures("inherited_settings")
def test_rerun_restores_the_atoms_the_new_rows_no_longer_need():
    m = load_script()
    s = _backbone_structure()
    stub = _session()
    m.apply_backbone_overrides(stub, "t", [_ix(m, "hbond", "good", 3, 6)], s)
    stub.calls.clear()
    m.apply_backbone_overrides(stub, "t", [_ix(m, "n_pi_star", "good", 4, 6)], s)
    restored = [("unset", (HELPER, _sel(i))) for i in (3, 8, 9)]
    assert _helper_calls(stub) == [*restored, ("set", (HELPER, 0, _sel(4))), ("set", (HELPER, 0, _sel(10)))]
    assert _claimed(stub) == {4: (-1, "t", 1), 10: (-1, "t", 1)}


@pytest.mark.usefixtures("inherited_settings")
def test_rerun_keeps_the_atoms_both_runs_need():
    m = load_script()
    s = _backbone_structure()
    stub = _session()
    # The O path needs atoms 3, 8 and 9; the C path of ALA 30 needs 4 and 10.
    m.apply_backbone_overrides(stub, "t", [_ix(m, "hbond", "good", 3, 6)], s)
    stub.calls.clear()
    m.apply_backbone_overrides(stub, "t", [_ix(m, "hbond", "good", 3, 6), _ix(m, "n_pi_star", "good", 4, 6)], s)
    # Every needed atom is set again, and none is restored.
    assert _helper_calls(stub) == [("set", (HELPER, 0, _sel(i))) for i in (3, 8, 9, 4, 10)]
    assert _claimed(stub) == dict.fromkeys((3, 8, 9, 4, 10), (-1, "t", 1))


def test_reconcile_keeps_atoms_both_runs_need(monkeypatch):
    m = load_script()
    monkeypatch.setattr(m, "atom_setting", lambda cmd, setting, obj, index: 1)
    stub = _session()
    m.apply_overrides(stub, "a", _backbone_atoms(1, 2))
    # A changed reading shows which atoms are read again: only atom 3 should be.
    monkeypatch.setattr(m, "atom_setting", lambda cmd, setting, obj, index: None)
    stub.calls.clear()
    assert m.reconcile_overrides(stub, "a", _backbone_atoms(2, 3)) == 2
    assert _helper_calls(stub) == [
        ("set", (HELPER, 1, _sel(1))),
        ("set", (HELPER, 0, _sel(2))),
        ("set", (HELPER, 0, _sel(3))),
    ]
    assert _claimed(stub) == {2: (1, "a", 1), 3: (-1, "a", 1)}


@pytest.mark.usefixtures("inherited_settings")
def test_shared_atom_restored_by_last_name():
    m = load_script()
    stub = _session()
    assert m.apply_overrides(stub, "a", _backbone_atoms(1)) == 1
    assert m.apply_overrides(stub, "b", _backbone_atoms(1)) == 0
    stub.calls.clear()
    assert m.restore_overrides(stub, "a") == 0
    assert _helper_calls(stub) == []
    assert _claimed(stub) == {1: (-1, "b", 1)}
    assert m.restore_overrides(stub, "b") == 1
    assert _helper_calls(stub) == [("unset", (HELPER, _sel(1)))]
    assert _claimed(stub) == {}


@pytest.mark.parametrize(
    ("own", "prior", "call"), [(1, 1, ("set", (HELPER, 1, _sel(1)))), (None, -1, ("unset", (HELPER, _sel(1))))]
)
def test_prior_value_comes_back(monkeypatch, own, prior, call):
    m = load_script()
    monkeypatch.setattr(m, "atom_setting", lambda cmd, setting, obj, index: own)
    stub = _session()
    m.apply_overrides(stub, "a", _backbone_atoms(1))
    assert _claimed(stub) == {1: (prior, "a", 1)}
    stub.calls.clear()
    assert m.restore_overrides(stub, "a") == 1
    assert _helper_calls(stub) == [call]
    assert _claimed(stub) == {}


@pytest.mark.usefixtures("inherited_settings")
def test_apply_sets_every_needed_atom_even_when_claimed():
    m = load_script()
    stub = _session()
    _seed(stub, (1, -1, "a"))
    assert m.apply_overrides(stub, "b", _backbone_atoms(1)) == 0
    assert _helper_calls(stub) == [("set", (HELPER, 0, _sel(1)))]
    assert _claimed(stub) == {1: (-1, "a b", 1)}


@pytest.mark.usefixtures("inherited_settings")
def test_failed_claim_write_skips_set():
    m = load_script()
    stub = _session(fail={"alter": 1})
    with pytest.raises(m.CmdException, match="injected alter"):
        m.apply_overrides(stub, "a", _backbone_atoms(1))
    assert _claimed(stub) == {}
    assert _helper_calls(stub) == []


def test_failed_set_after_claim_restores_original_value(monkeypatch):
    m = load_script()
    monkeypatch.setattr(m, "atom_setting", lambda cmd, setting, obj, index: 1)
    stub = _session(fail={"set": 1})
    with pytest.raises(m.CmdException, match="injected set"):
        m.apply_overrides(stub, "a", _backbone_atoms(1))
    assert _claimed(stub) == {1: (1, "a", 1)}
    stub.calls.clear()
    m.restore_overrides(stub, "a")
    assert _helper_calls(stub) == [("set", (HELPER, 1, _sel(1)))]
    assert _claimed(stub) == {}


@pytest.mark.usefixtures("inherited_settings")
@pytest.mark.parametrize("failing", [1, 2])
def test_failed_apply_stops_at_the_failing_atom(failing):
    m = load_script()
    stub = _session(fail={"set": failing})
    with pytest.raises(m.CmdException, match="injected set"):
        m.apply_overrides(stub, "a", _backbone_atoms(1, 2))
    # The failing atom was claimed before its set, and the atom after it was not reached.
    assert _claimed(stub) == dict.fromkeys(range(1, failing + 1), (-1, "a", 1))


def test_failed_holder_update_leaves_holders(monkeypatch):
    m = load_script()
    monkeypatch.setattr(m, "atom_setting", lambda cmd, setting, obj, index: None)
    stub = _session(fail={"alter": 1})
    _seed(stub, (1, -1, "a"))
    with pytest.raises(m.CmdException, match="injected alter"):
        m.apply_overrides(stub, "b", _backbone_atoms(1))
    assert _claimed(stub) == {1: (-1, "a", 1)}
    assert _helper_calls(stub) == []


def test_failed_claim_removal_is_repaired_by_the_next_run(monkeypatch):
    m = load_script()
    monkeypatch.setattr(m, "atom_setting", lambda cmd, setting, obj, index: None)
    stub = _session(fail={"alter": 1})
    _seed(stub, (1, -1, "a"))
    with pytest.raises(m.CmdException, match="injected alter"):
        m.restore_overrides(stub, "a")
    assert _helper_calls(stub) == [("unset", (HELPER, _sel(1)))]
    assert _claimed(stub) == {1: (-1, "a", 1)}
    stub.calls.clear()
    m.apply_overrides(stub, "a", _backbone_atoms(1))
    assert _helper_calls(stub) == [("set", (HELPER, 0, _sel(1)))]
    stub.calls.clear()
    m.restore_overrides(stub, "a")
    assert _helper_calls(stub) == [("unset", (HELPER, _sel(1)))]
    assert _claimed(stub) == {}


def test_failed_restore_call_keeps_the_claim():
    m = load_script()
    # Atom 1 is restored with set, so the first unset is atom 2's.
    stub = _session(fail={"unset": 1})
    _seed(stub, (1, 1, "a"), (2, -1, "a"))
    with pytest.raises(m.CmdException, match="injected unset"):
        m.restore_overrides(stub, "a")
    assert _helper_calls(stub) == [("set", (HELPER, 1, _sel(1))), ("unset", (HELPER, _sel(2)))]
    assert _claimed(stub) == {2: (-1, "a", 1)}


@pytest.mark.parametrize(("prior", "method"), [(-1, "unset"), (1, "set")])
def test_failed_restore_after_shared_entry(prior, method):
    m = load_script()
    stub = _session(fail={method: 1})
    _seed(stub, (1, -1, "a b"), (2, prior, "a"))
    with pytest.raises(m.CmdException, match=f"injected {method}"):
        m.restore_overrides(stub, "a")
    assert _claimed(stub) == {1: (-1, "b", 1), 2: (prior, "a", 1)}


@pytest.mark.parametrize(("prior_p", "prior_q"), [(-1, -1), (1, -1), (-1, 1)])
@pytest.mark.parametrize("failing", ["P", "Q"])
def test_failed_restore_after_committed_restore(prior_p, prior_q, failing):
    m = load_script()

    # P is restored first, then Q; the failing atom's call is the n-th call of its method.
    methods = ["unset" if prior == -1 else "set" for prior in (prior_p, prior_q)]
    n = 0 if failing == "P" else 1
    stub = _session(fail={methods[n]: methods[: n + 1].count(methods[n])})
    _seed(stub, (1, prior_p, "a"), (2, prior_q, "a"))
    with pytest.raises(m.CmdException, match="injected"):
        m.restore_overrides(stub, "a")
    selections = [args[-1] for _, args in _helper_calls(stub)]
    if failing == "Q":
        assert selections == [_sel(1), _sel(2)]
        assert _claimed(stub) == {2: (prior_q, "a", 1)}
    else:
        assert selections == [_sel(1)]
        assert _claimed(stub) == {1: (prior_p, "a", 1), 2: (prior_q, "a", 1)}


def test_malformed_claim_is_released():
    m = load_script()
    stub = _session()
    _seed(stub, (1, "x", 5))
    assert m.restore_overrides(stub, "any") == 1
    assert _helper_calls(stub) == [("unset", (HELPER, _sel(1)))]
    assert _claimed(stub) == {}


def test_recreated_atom_is_unclaimed(monkeypatch):
    m = load_script()
    readings = []

    def atom_setting(cmd, setting, obj, index):
        readings.append((obj, index))
        return 1 if index == 5 else None

    monkeypatch.setattr(m, "atom_setting", atom_setting)
    [old] = _backbone_atoms(5)
    stub = _session(atoms=_object_atoms([old]))
    m.apply_overrides(stub, "a", [old])
    assert _claimed(stub) == {5: (1, "a", 1)}
    stub.remove_atom("m", 5)
    [fields] = _object_atoms([old])
    stub.add_atom(**{**fields, "index": 9})
    stub.calls.clear()
    assert m.restore_overrides(stub, "a") == 0
    assert _helper_calls(stub) == []
    assert [c[0] for c in stub.calls] == ["iterate"]
    assert m.apply_overrides(stub, "a", [dataclasses.replace(old, key=("m", 9))]) == 1
    assert readings == [("m", 5), ("m", 9)]
    assert _claimed(stub) == {9: (-1, "a", 1)}


@pytest.mark.usefixtures("inherited_settings")
def test_atoms_sharing_an_identity_are_claimed_separately():
    m = load_script()
    [first] = _backbone_atoms(3)
    second = dataclasses.replace(first, key=("m", 4))
    stub = _session(atoms=_object_atoms([first, second]))
    assert m.apply_overrides(stub, "a", [first, second]) == 2
    assert _claimed(stub) == {3: (-1, "a", 1), 4: (-1, "a", 1)}
    stub.calls.clear()
    assert m.restore_overrides(stub, "a") == 2
    assert _helper_calls(stub) == [("unset", (HELPER, _sel(3))), ("unset", (HELPER, _sel(4)))]
    assert _claimed(stub) == {}


def test_restore_keeps_a_name_that_extends_another():
    m = load_script()
    stub = _session()
    _seed(stub, (1, -1, "a a_b"), (2, -1, "a_b"))
    assert m.restore_overrides(stub, "a") == 0
    assert _helper_calls(stub) == []
    assert _claimed(stub) == {1: (-1, "a_b", 1), 2: (-1, "a_b", 1)}


def test_restore_ignores_atoms_that_are_gone():
    m = load_script()
    stub = _session()
    _seed(stub, (1, -1, "a"), (2, -1, "a"))
    stub.atoms = []
    assert m.restore_overrides(stub, "a") == 0
    assert [c[0] for c in stub.calls] == ["iterate"]


def _rerun_with_backbone_row(monkeypatch, stub):
    """Run ``interactions`` on ``stub`` with one drawn H-bond from the backbone O of ASP 29 (atom 3).

    The structure and detection are fixed so that the run reaches the real publish hook; the new
    rows need atoms 3, 8 and 9 (O, C and CA).
    """
    m = load_script()
    s = _backbone_structure()
    rows = [_ix(m, "hbond", "good", 3, 6)]
    monkeypatch.setattr(m, "read_structure", lambda *args: s)
    monkeypatch.setitem(m.DETECTORS, "hbond", lambda s, grid, heavy=False: rows)
    monkeypatch.setitem(sys.modules, "pymol", types.SimpleNamespace(cmd=stub, CmdException=m.CmdException))
    stub.counts.update({"(lig)": 3, "(site)": 4})
    return m.interactions("lig", "site", classes="hbond", quiet="1")


def _assert_rerun_published(stub):
    assert stub.objects == {
        "m": "object:molecule",
        "interactions": "object:group",
        "interactions_hbond": "object:measurement",
    }
    assert stub.groups == {"interactions_hbond": "interactions"}


@pytest.mark.usefixtures("inherited_settings")
def test_failed_override_set_after_publish_keeps_new_output(monkeypatch):
    m = load_script()
    # Set call 1 is the staged object's dash_color, so call 3 is the helper set on the second atom.
    stub = _session(objects=dict(PREVIOUS_RUN), groups=dict(PREVIOUS_GROUPS), fail={"set": 3})
    _seed(stub, (4, -1, "interactions"))
    with pytest.raises(m.CmdException, match="injected set"):
        _rerun_with_backbone_row(monkeypatch, stub)
    assert _helper_calls(stub) == [
        ("unset", (HELPER, _sel(4))),
        ("set", (HELPER, 0, _sel(3))),
        ("set", (HELPER, 0, _sel(8))),
    ]
    _assert_rerun_published(stub)
    # Atom 8 was claimed before its set failed, so a clear restores the value it already had.
    assert _claimed(stub) == {3: (-1, "interactions", 1), 8: (-1, "interactions", 1)}


def test_failed_override_restore_after_publish_keeps_new_output(monkeypatch):
    m = load_script()
    # The previous run claimed atoms 4 and 10 (C and CA of ALA 30), which the new rows do not need.
    stub = _session(objects=dict(PREVIOUS_RUN), groups=dict(PREVIOUS_GROUPS), fail={"unset": 2})
    _seed(stub, (4, -1, "interactions"), (10, -1, "interactions"))
    with pytest.raises(m.CmdException, match="injected unset"):
        _rerun_with_backbone_row(monkeypatch, stub)
    assert _helper_calls(stub) == [("unset", (HELPER, _sel(4))), ("unset", (HELPER, _sel(10)))]
    _assert_rerun_published(stub)
    assert _claimed(stub) == {10: (-1, "interactions", 1)}


@pytest.mark.usefixtures("inherited_settings")
@pytest.mark.parametrize(
    ("held_by", "after"),
    [("interactions b", "interactions b"), ("b", "b interactions")],
    ids=["shared-before", "shared-new"],
)
def test_failed_override_set_keeps_a_later_shared_atom(monkeypatch, capsys, held_by, after):
    m = load_script()
    # Set call 1 is the staged object's dash_color, so call 2 is the helper set on atom 3, the
    # first new atom; atom 9 (CA of ASP 29) comes later in the new rows and output b also holds it.
    stub = _session(objects=dict(PREVIOUS_RUN), groups=dict(PREVIOUS_GROUPS), fail={"set": 2})
    _seed(stub, (9, -1, held_by))
    with pytest.raises(m.CmdException, match="injected set"):
        _rerun_with_backbone_row(monkeypatch, stub)
    assert _claimed(stub) == {3: (-1, "interactions", 1), 9: (-1, after, 1)}
    stub.calls.clear()
    _clear(monkeypatch, stub, name="b")
    # The published interactions output still needs atom 9, so clearing b must leave it alone.
    assert _helper_calls(stub) == []
    assert _claimed(stub) == {3: (-1, "interactions", 1), 9: (-1, "interactions", 1)}
    assert capsys.readouterr().out == "interactions_clear: restored 0 backbone atoms; no group b\n"


@pytest.mark.usefixtures("inherited_settings")
def test_clear_restores_atoms_whose_indices_shifted(monkeypatch):
    m = load_script()
    stub = _session()
    # The O path of ASP 29: atoms 3, 8 and 9.
    m.apply_backbone_overrides(stub, "interactions", [_ix(m, "hbond", "good", 3, 6)], _backbone_structure())
    _shift(stub, 10)
    stub.calls.clear()
    _clear(monkeypatch, stub, quiet=1)
    # The moved atoms are restored where they now are; the atoms now at 3, 8 and 9 are left alone.
    assert _helper_calls(stub) == [("unset", (HELPER, _sel(i))) for i in (13, 18, 19)]
    assert _claimed(stub) == {}


@pytest.mark.usefixtures("inherited_settings")
def test_rerun_after_indices_shifted_follows_the_atoms():
    m = load_script()
    stub = _session()
    m.apply_backbone_overrides(
        stub, "t", [_ix(m, "hbond", "good", 3, 6), _ix(m, "n_pi_star", "good", 4, 6)], _backbone_structure()
    )
    _shift(stub, 10)
    stub.calls.clear()
    # The re-run reads the shifted structure and needs only the C path of ALA 30, now atoms 14 and 20.
    m.apply_backbone_overrides(stub, "t", [_ix(m, "n_pi_star", "good", 14, 16)], _backbone_structure(10))
    restored = [("unset", (HELPER, _sel(i))) for i in (13, 18, 19)]
    assert _helper_calls(stub) == [*restored, ("set", (HELPER, 0, _sel(14))), ("set", (HELPER, 0, _sel(20)))]
    assert _claimed(stub) == {14: (-1, "t", 1), 20: (-1, "t", 1)}


@pytest.mark.usefixtures("inherited_settings")
def test_rerun_sets_an_atom_at_the_index_of_a_removed_one():
    m = load_script()
    stub = _session()
    m.apply_backbone_overrides(stub, "t", [_ix(m, "hbond", "good", 3, 6)], _backbone_structure())
    # Removing ASP 29 (atoms 3, 8 and 9) moves the C of ALA 30 to index 3 and its CA to 7.
    s = _renumber_without(stub, {3, 8, 9})
    stub.calls.clear()
    m.apply_backbone_overrides(stub, "t", [_ix(m, "n_pi_star", "good", 3, 5)], s)
    # The removed atoms took their claims with them, and the C now at index 3 gets a claim of its own.
    assert _helper_calls(stub) == [("set", (HELPER, 0, _sel(3))), ("set", (HELPER, 0, _sel(7)))]
    assert _claimed(stub) == {3: (-1, "t", 1), 7: (-1, "t", 1)}


def test_atom_setting_names_a_missing_atom():
    m = load_script()
    stub = StubCmd()
    stub.get_unused_name = lambda prefix: "_atom_setting01"
    stub.create = lambda *args, **kwargs: stub._record(
        "create", args, kwargs, lambda: stub.objects.__setitem__(args[0], "object:molecule")
    )
    with pytest.raises(m.CmdException, match=r"^no atom with index 7 in m$"):
        m.atom_setting(stub, "x", "m", 7)
    assert [c[1][0] for c in stub.calls if c[0] == "create"] == ["_atom_setting01"]
    assert [c[1][0] for c in stub.calls if c[0] == "delete"] == ["_atom_setting01"]


@pytest.mark.parametrize("name", ["1bad", "a-b"])
def test_name_messages_match_between_commands(monkeypatch, name):
    m = load_script()
    messages = []
    for call in (lambda stub: m.validate_name(stub, name), lambda stub: _clear(monkeypatch, stub, name=name)):
        with pytest.raises(m.CmdException) as caught:
            call(StubCmd())
        messages.append(str(caught.value))
    assert messages[0] == messages[1]


def test_non_group_name_messages_match_between_commands(monkeypatch):
    m = load_script()
    messages = []
    for call in (lambda stub: m.validate_name(stub, "m"), lambda stub: _clear(monkeypatch, stub, name="m")):
        with pytest.raises(m.CmdException) as caught:
            call(StubCmd(objects={"m": "object:molecule"}))
        messages.append(str(caught.value))
    assert messages[0] == messages[1] == "name 'm' is an existing object that is not a group"


def _clear(monkeypatch, stub, **kwargs):
    m = load_script()
    monkeypatch.setitem(sys.modules, "pymol", types.SimpleNamespace(cmd=stub, CmdException=m.CmdException))
    m.interactions_clear(**kwargs)


def test_clear_deletes_owned_and_releases_foreign(monkeypatch):
    stub = _session(
        objects={
            "interactions": "object:group",
            "interactions_hbond": "object:measurement",
            "mine": "object:molecule",
            "interactions_old": "object:molecule",
        },
        groups={"interactions_hbond": "interactions", "mine": "interactions"},
    )
    _clear(monkeypatch, stub, quiet=1)
    assert set(stub.objects) == {"m", "mine", "interactions_old"}
    assert "mine" not in stub.groups
    deleted = [c[1][0] for c in stub.calls if c[0] == "delete"]
    assert deleted == ["interactions_hbond", "interactions"]


def test_clear_leaves_a_reserved_name_outside_the_group(monkeypatch):
    stub = _session(
        objects={
            "interactions": "object:group",
            "interactions_pi_pi": "object:measurement",
            "interactions_hbond": "object:molecule",
        },
        groups={"interactions_pi_pi": "interactions"},
    )
    _clear(monkeypatch, stub, quiet=1)
    assert set(stub.objects) == {"m", "interactions_hbond"}


OUTPUT = {
    "interactions": "object:group",
    "interactions_hbond": "object:measurement",
    "interactions_pi_pi": "object:measurement",
}
OUTPUT_GROUPS = {"interactions_hbond": "interactions", "interactions_pi_pi": "interactions"}
RESTORED = "interactions_clear: restored 3 backbone atoms"
NO_RECORD = "; no record of backbone changes for interactions, so they were left as they are"


@pytest.mark.parametrize(
    ("grouped", "recorded", "expected"),
    [
        (True, True, f"{RESTORED}; deleted 2 objects and group interactions"),
        (False, False, "interactions_clear: nothing to clear for interactions"),
        (
            True,
            False,
            f"interactions_clear: restored 0 backbone atoms; deleted 2 objects and group interactions{NO_RECORD}",
        ),
        (False, True, f"{RESTORED}; no group interactions"),
    ],
)
def test_clear_messages(monkeypatch, capsys, grouped, recorded, expected):
    stub = _session(objects=dict(OUTPUT) if grouped else {}, groups=dict(OUTPUT_GROUPS) if grouped else {})
    if recorded:
        _seed(stub, *((i, -1, "interactions") for i in (1, 2, 3)))
    _clear(monkeypatch, stub)
    assert capsys.readouterr().out == expected + "\n"
    assert _claimed(stub) == {}


def test_clear_restores_claims_and_reports_the_record(monkeypatch, capsys):
    stub = _session(objects=dict(OUTPUT), groups=dict(OUTPUT_GROUPS))
    _seed(stub, (1, -1, "interactions"), (2, -1, "interactions"))
    _clear(monkeypatch, stub)
    assert _helper_calls(stub) == [("unset", (HELPER, _sel(1))), ("unset", (HELPER, _sel(2)))]
    assert _claimed(stub) == {}
    line = capsys.readouterr().out
    assert line.startswith("interactions_clear: restored 2 backbone atoms")
    assert "no record" not in line
    _clear(monkeypatch, stub)
    assert capsys.readouterr().out == "interactions_clear: nothing to clear for interactions\n"


def test_clear_quiet_prints_nothing(monkeypatch, capsys):
    stub = _session(objects=dict(OUTPUT), groups=dict(OUTPUT_GROUPS))
    _clear(monkeypatch, stub, quiet="1")
    assert capsys.readouterr().out == ""


def test_clear_refuses_a_non_group_name(monkeypatch):
    m = load_script()
    stub = _session(objects={"interactions": "object:molecule"})
    _seed(stub, (1, -1, "interactions"))
    with pytest.raises(m.CmdException, match="not a group"):
        _clear(monkeypatch, stub)
    assert stub.calls == []
    assert _claimed(stub) == {1: (-1, "interactions", 1)}


@pytest.mark.parametrize("name", ["*", "a b", "1abc", "a)"])
def test_clear_refuses_an_unsafe_name(monkeypatch, name):
    m = load_script()
    stub = _session()
    with pytest.raises(m.CmdException, match="letters, digits and underscores"):
        _clear(monkeypatch, stub, name=name)
    assert stub.calls == []


LIST_ATTR = "hp_interactions"
# The list entry an earlier run that drew PREVIOUS_RUN would have left.
PREVIOUS_LIST = {"interactions": ["interactions_centroids", "interactions_hbond"]}
USER_HALOGEN = {"interactions_halogen": "object:measurement"}


def _set_list(stub, value):
    setattr(stub._pymol.session, LIST_ATTR, value)


def _drawn_list(stub):
    return getattr(stub._pymol.session, LIST_ATTR)


def test_list_after_a_run_equals_the_drawn_objects():
    m = load_script()
    stub = StubCmd()
    m.draw(stub, "interactions", _rerun_rows(), _structure())
    drawn = ["interactions_centroids", "interactions_hbond", "interactions_hbond_poor", "interactions_pi_pi"]
    assert _drawn_list(stub) == {"interactions": drawn}


def test_run_that_draws_nothing_removes_the_list_entry():
    m = load_script()
    stub = _previous_run()
    _set_list(stub, {"interactions": ["interactions_hbond"]})
    m.draw(stub, "interactions", [], _structure())
    assert "interactions" not in m._drawn_lists(stub)


def test_run_after_an_empty_run_records_its_list():
    m = load_script()
    stub = StubCmd()
    m.draw(stub, "interactions", [], _structure())
    m.draw(stub, "interactions", _rerun_rows(), _structure())
    drawn = ["interactions_centroids", "interactions_hbond", "interactions_hbond_poor", "interactions_pi_pi"]
    assert _drawn_list(stub) == {"interactions": drawn}


@pytest.mark.parametrize("name", ["sele", "Sele", "ALL"])
def test_reserved_word_wins_over_an_existing_object(name):
    m = load_script()
    stub = StubCmd(objects={name: "selection"})
    stub.get_legal_name = lambda n: n
    with pytest.raises(m.CmdException, match=f"^name '{name}' is reserved by PyMOL; choose another name$"):
        m.validate_name(stub, name)


def test_non_group_object_still_reports_not_a_group():
    m = load_script()
    with pytest.raises(m.CmdException, match=r"^name 'm' is an existing object that is not a group$"):
        m.validate_name(StubCmd(objects={"m": "object:molecule"}), "m")


def _previous_run_with_user_halogen():
    """PREVIOUS_RUN with a user measurement named like a halogen-bond object moved into its group."""
    groups = {**PREVIOUS_GROUPS, "interactions_halogen": "interactions"}
    return _session(objects={**PREVIOUS_RUN, **USER_HALOGEN}, groups=groups)


def test_user_reserved_name_object_not_on_the_list_is_moved_out(monkeypatch):
    m = load_script()
    rerun = _previous_run_with_user_halogen()
    _set_list(rerun, {k: list(v) for k, v in PREVIOUS_LIST.items()})
    m.draw(rerun, "interactions", _rerun_rows(), _structure())
    assert "interactions_halogen" in rerun.objects
    assert rerun.groups.get("interactions_halogen", "") == ""
    clear = _previous_run_with_user_halogen()
    _set_list(clear, {k: list(v) for k, v in PREVIOUS_LIST.items()})
    _clear(monkeypatch, clear, quiet=1)
    assert set(clear.objects) == {"m", "interactions_halogen"}
    assert clear.groups.get("interactions_halogen", "") == ""


def test_without_a_list_entry_the_older_rule_deletes_it(monkeypatch):
    stub = _previous_run_with_user_halogen()
    _clear(monkeypatch, stub, quiet=1)
    assert set(stub.objects) == {"m"}


def test_rerun_refuses_a_foreign_object_with_a_name_it_would_draw():
    m = load_script()
    stub = _previous_run()
    previous = {"interactions": ["interactions_centroids"]}
    _set_list(stub, previous)
    message = "object 'interactions_hbond' in group 'interactions' was not created by this command; choose another name"
    with pytest.raises(m.CmdException, match=message):
        m.draw(stub, "interactions", _rerun_rows(), _structure())
    _assert_old_output_intact(stub)
    assert _drawn_list(stub) is previous
    assert previous == {"interactions": ["interactions_centroids"]}


def test_rerun_refusal_restores_the_colours():
    m = load_script()
    stub = _previous_run(colors={"hp_hbond": CUSTOM_HBOND})
    _set_list(stub, {"interactions": ["interactions_centroids"]})
    with pytest.raises(m.CmdException, match="was not created by this command"):
        m.draw(stub, "interactions", _rerun_rows(), _structure())
    assert stub.colors["hp_hbond"] == CUSTOM_HBOND


def test_clear_removes_the_entry(monkeypatch):
    stub = _session(objects=dict(OUTPUT), groups=dict(OUTPUT_GROUPS))
    _set_list(stub, {"interactions": ["interactions_hbond", "interactions_pi_pi"], "other": ["other_hbond"]})
    stub.objects["other"] = "object:group"
    _clear(monkeypatch, stub, quiet=1)
    assert _drawn_list(stub) == {"other": ["other_hbond"]}


@pytest.mark.parametrize("call", ["interactions", "interactions_clear"])
def test_entry_whose_group_is_gone_is_dropped(monkeypatch, call):
    m = load_script()
    stub = StubCmd({"(lig)": 3, "(site)": 4, "has:elem H": 2}, model=SimpleNamespace(atom=[], bond=[]))
    _set_list(stub, {"gone": ["gone_hbond"]})
    monkeypatch.setitem(sys.modules, "pymol", types.SimpleNamespace(cmd=stub, CmdException=m.CmdException))
    if call == "interactions":
        m.interactions("lig", "site", quiet="1")
    else:
        m.interactions_clear(quiet=1)
    assert "gone" not in _drawn_list(stub)


def test_entry_whose_group_became_a_non_group_is_dropped():
    m = load_script()
    stub = StubCmd(objects={"interactions": "object:molecule"})
    _set_list(stub, {"interactions": ["interactions_hbond"]})
    m._prune_drawn_lists(stub)
    assert "interactions" not in _drawn_list(stub)
    # Reusing the name for a user group must not revive the stale list: ownership follows the
    # no-entry rule, which owns a reserved name of the right type and nothing off that list.
    stub.objects = {"interactions": "object:group", "interactions_halogen": "object:measurement"}
    stub.groups = {"interactions_halogen": "interactions"}
    assert m.owned_members(stub, "interactions") == ["interactions_halogen"]


def test_prune_writes_only_when_something_changed():
    m = load_script()
    stub = StubCmd(objects={"kept": "object:group"})
    value = {"kept": ["kept_hbond"]}
    _set_list(stub, value)
    m._prune_drawn_lists(stub)
    assert _drawn_list(stub) is value


@pytest.mark.parametrize("value", [None, "junk", {"interactions": "x"}, {1: ["a"]}, {"interactions": [1]}])
def test_malformed_list_reads_as_no_entry(value):
    m = load_script()
    stub = StubCmd()
    if value is not None:
        _set_list(stub, value)
    assert "interactions" not in m._drawn_lists(stub)


def test_list_read_never_raises_without_a_session():
    m = load_script()
    assert m._drawn_lists(SimpleNamespace()) == {}


class _ListWriteFails(SimpleNamespace):
    """A session whose drawn-object list cannot be assigned."""

    def __setattr__(self, key, value):
        if key == LIST_ATTR:
            raise RuntimeError("injected list write failure")
        super().__setattr__(key, value)


def test_failed_list_write_keeps_the_new_output():
    m = load_script()
    stub = _previous_run()
    previous = {k: list(v) for k, v in PREVIOUS_LIST.items()}
    stub._pymol.session = _ListWriteFails(hp_interactions=previous)
    with pytest.raises(RuntimeError, match="injected list write failure"):
        m.draw(stub, "interactions", _rerun_rows(), _structure())
    _assert_new_output_published(stub)
    assert _drawn_list(stub) is previous
    assert previous == PREVIOUS_LIST


@pytest.mark.parametrize("fail", [{"distance": 1}, {"set_name": 1}, {"set_name": 4}])
def test_failed_run_keeps_the_previous_list(fail):
    m = load_script()
    stub = _previous_run(fail=fail)
    previous = {k: list(v) for k, v in PREVIOUS_LIST.items()}
    _set_list(stub, previous)
    with pytest.raises(m.CmdException, match="injected"):
        m.draw(stub, "interactions", _rerun_rows(), _structure())
    _assert_old_output_intact(stub)
    assert _drawn_list(stub) is previous
    assert previous == PREVIOUS_LIST


def test_list_entry_naming_a_deleted_object_is_harmless(monkeypatch):
    m = load_script()
    listed = {"interactions": ["interactions_centroids", "interactions_hbond", "interactions_pi_pi"]}
    rerun = _previous_run()
    _set_list(rerun, {k: list(v) for k, v in listed.items()})
    m.draw(rerun, "interactions", _rerun_rows(), _structure())
    _assert_new_output_published(rerun)
    clear = _session(objects=dict(PREVIOUS_RUN), groups=dict(PREVIOUS_GROUPS))
    _set_list(clear, {k: list(v) for k, v in listed.items()})
    _clear(monkeypatch, clear, quiet=1)
    assert set(clear.objects) == {"m"}


def test_clear_with_claims_but_no_list_entry(monkeypatch, capsys):
    stub = _session(objects=dict(OUTPUT), groups=dict(OUTPUT_GROUPS))
    _seed(stub, (1, -1, "interactions"), (2, -1, "interactions"))
    _clear(monkeypatch, stub)
    assert _helper_calls(stub) == [("unset", (HELPER, _sel(1))), ("unset", (HELPER, _sel(2)))]
    assert set(stub.objects) == {"m"}
    expected = "interactions_clear: restored 2 backbone atoms; deleted 2 objects and group interactions\n"
    assert capsys.readouterr().out == expected


@pytest.mark.parametrize(
    ("listed", "claimed", "has_tail"),
    [(True, False, False), (False, True, False), (True, True, False), (False, False, True)],
)
def test_clear_record_condition(monkeypatch, capsys, listed, claimed, has_tail):
    stub = _session(objects=dict(OUTPUT), groups=dict(OUTPUT_GROUPS))
    if listed:
        _set_list(stub, {"interactions": ["interactions_hbond", "interactions_pi_pi"]})
    if claimed:
        _seed(stub, (1, -1, "interactions"))
    _clear(monkeypatch, stub)
    line = capsys.readouterr().out.rstrip("\n")
    assert line.endswith(NO_RECORD) == has_tail
    assert "deleted 2 objects and group interactions" in line


def _ring(first, center, side, resn, resi):
    cx, cy, cz = center
    atoms = []
    for i in range(6):
        theta = math.radians(60 * i)
        x, y = 1.4 * math.cos(theta), 1.4 * math.sin(theta)
        atoms.append(atom(first + i, "C", (cx + x, cy + y, cz), side=side, name=f"C{i}", resn=resn, resi=resi))
    for i in range(6):
        bond(atoms, i, (i + 1) % 6, 2 if i % 2 == 0 else 1)
    return atoms


def _all_defaults_atoms():
    """One row of each default class, far enough apart that the pieces do not interact.

    An atom's ``side`` names the selection it belongs to; :func:`_read_sided` turns that into
    selections for ``read_structure``.
    """
    atoms = []
    key = [0]

    def at(elem, coord, side, **kw):
        key[0] += 1
        a = atom(key[0], elem, coord, side=side, **kw)
        atoms.append(a)
        return a

    def link(a, b, order=1):
        a.neighbors.append((b.key, order))
        b.neighbors.append((a.key, order))

    # H-bond: alcohol donor on side 1, alcohol acceptor on side 2. Both can donate, so this also
    # covers the bidirectional tie, which must not depend on which selection is side 1.
    d = at("O", (-1.0, 0.0, 0.0), 1, name="OD", resn="DON", resi="1")
    h = at("H", (0.0, 0.0, 0.0), 1, name="H", resn="DON", resi="1")
    link(d, h)
    acc = at("O", (1.9, 0.0, 0.0), 2, name="OA", resn="ACC", resi="2", chain="B")
    cc = at("C", (2.5, 1.0, 0.0), 2, name="CA", resn="ACC", resi="2", chain="B")
    link(acc, cc)
    # Salt bridge: Lys-like cation against a carboxylate.
    at("N", (30.0, 0.0, 0.0), 1, name="NZ", resn="LYS", resi="3", charge=1)
    c = at("C", (33.6, 0.5, 0.0), 2, name="CG", resn="ASP", resi="4", chain="B")
    o1 = at("O", (32.8, 0.0, 0.0), 2, name="OD1", resn="ASP", resi="4", chain="B", charge=-1)
    o2 = at("O", (34.2, 1.5, 0.0), 2, name="OD2", resn="ASP", resi="4", chain="B")
    link(c, o1)
    link(c, o2)
    # Halogen bond: C-Cl on side 1 towards a carbonyl O on side 2.
    cl = at("CL", (60.0, 0.0, 0.0), 1, name="CL1", resn="HAL", resi="5")
    cx = at("C", (58.26, 0.0, 0.0), 1, name="C1", resn="HAL", resi="5")
    link(cl, cx)
    oh = at("O", (63.0, 0.0, 0.0), 2, name="OH", resn="CO", resi="6", chain="B")
    ch = at("C", (63.6, 1.04, 0.0), 2, name="CH", resn="CO", resi="6", chain="B")
    link(oh, ch, 2)
    # Pi-pi: two parallel benzenes, slightly offset.
    atoms += _ring(100, (90.0, 0.0, 0.0), 1, "PHE", "7")
    atoms += _ring(200, (91.0, 0.0, 3.8), 2, "PHE", "8")
    # Cation-pi: a cation over a ring.
    atoms += _ring(300, (120.0, 0.0, 0.0), 2, "TYR", "9")
    atoms.append(atom(400, "N", (120.0, 0.0, 4.0), side=1, name="NZ", resn="LYS", resi="10", charge=1))
    # Metal: Zn on side 1 with a water O on side 2.
    atoms.append(atom(500, "ZN", (150.0, 0.0, 0.0), side=1, name="ZN", resn="ZN", resi="11"))
    atoms.append(atom(501, "O", (152.09, 0.0, 0.0), side=2, name="O", resn="HOH", resi="12", water=True))
    return atoms


def _read_sided(atoms, sel1, sel2):
    """Read ``atoms`` through ``read_structure`` with ``sel1`` and ``sel2`` as its selections.

    The heavy atoms on side 1 form ``lig`` and those on side 2 ``site``. Hydrogens are in neither,
    so ``read_structure`` must give each one the side of its heavy atom.
    """
    m = load_script()
    position = {a.key: i for i, a in enumerate(atoms)}
    model_atoms = [
        SimpleNamespace(
            index=a.key[1],
            symbol=a.elem,
            name=a.name,
            resn=a.resn,
            resi=a.resi,
            chain=a.chain,
            coord=list(a.coord),
            formal_charge=a.formal_charge,
            vdw=a.vdw,
        )
        for a in atoms
    ]
    bonds = [
        SimpleNamespace(index=[i, position[k]], order=order)
        for i, a in enumerate(atoms)
        for k, order in a.neighbors
        if i < position[k]
    ]
    index_sets = {
        "(lig)": [a.key for a in atoms if a.side == 1 and a.elem != "H"],
        "(site)": [a.key for a in atoms if a.side == 2 and a.elem != "H"],
        "end:polymer.protein": [],
        "end:solvent": [a.key for a in atoms if a.is_water],
    }
    stub = StubCmd(model=SimpleNamespace(atom=model_atoms, bond=bonds), index_sets=index_sets)
    return m.read_structure(stub, sel1, sel2, list(m.DEFAULT_CLASSES), 1)


def _centroid_key(end):
    if isinstance(end, tuple):
        return end
    return (end.label, tuple(round(c, 3) for c in end.coord))


def _normalise(row, *, flip=False):
    atoms1, atoms2, end1, end2 = row.atoms1, row.atoms2, _centroid_key(row.end1), _centroid_key(row.end2)
    if flip:
        atoms1, atoms2, end1, end2 = atoms2, atoms1, end2, end1
    measures = tuple(sorted((k, round(v, 3)) for k, v in row.measures.items()))
    return repr((row.kind, row.grade, atoms1, atoms2, end1, end2, row.side3, measures))


def _run_defaults(s):
    m = load_script()
    grid = m.Grid([a for a in s.atoms if a.side in (1, 2, 3)])
    rows = []
    for name in m.DEFAULT_CLASSES:
        rows.extend(m.DETECTORS[name](s, grid))
    return rows


def test_swapped_sides_give_mirrored_rows():
    atoms = _all_defaults_atoms()
    s, s_swapped = _read_sided(atoms, "lig", "site"), _read_sided(atoms, "site", "lig")
    assert {a.key: a.side for a in s.atoms} == {a.key: a.side for a in atoms}
    assert {a.key: a.side for a in s_swapped.atoms} == {a.key: 3 - a.side for a in atoms}
    original = _run_defaults(s)
    kinds = {r.kind for r in original}
    assert kinds == set(DEFAULTS)
    swapped = _run_defaults(s_swapped)
    expected = sorted(_normalise(r, flip=True) for r in original)
    assert sorted(_normalise(r) for r in swapped) == expected
    assert len(swapped) == len(original)


def test_footer_counts():
    m = load_script()
    ends = (("m", 1), ("m", 2))
    rows = [
        m.Interaction("hbond", "good", ("a",), ("b",), {"d_a": 2.8}, "virtual H", *ends),
        m.Interaction("hbond", "good", ("a",), ("b",), {"d_a": 2.8}, "graded from heavy atoms", *ends),
        m.Interaction(
            "hbond", "medium", ("a",), ("b",), {"d_a": 2.9}, "graded from heavy atoms; tautomer unknown", *ends
        ),
    ]
    drawn = {0: "t_hbond", 1: "t_hbond", 2: "t_hbond"}
    text = m.format_table(rows, drawn, ["Backbone overrides: none"], _structure())
    assert "hydrogens: auto; 2 rows graded from heavy atoms; 1 rows with a virtual H" in text
    lines = text.splitlines()
    assert lines[-1].startswith("hydrogens: auto")
    assert lines[-2] == "Backbone overrides: none"


def test_format_table_notes_pymol_radii_with_clash_rows():
    m = load_script()
    clash = m.Interaction("clash", "bad", ("a",), ("b",), {"d": 2.0, "ratio": 0.6}, "", ("m", 1), ("m", 2))
    other = m.Interaction("hbond", "good", ("a",), ("b",), {"d_a": 2.8}, "", ("m", 1), ("m", 2))
    note = "clash ratios use PyMOL's vdW radii"
    with_clash = m.format_table([clash], {0: "t_clash"}, ["Backbone overrides: none"], _structure()).splitlines()
    assert any(ln.startswith(note) for ln in with_clash)
    # The note follows the class counts and precedes the overrides.
    assert with_clash.index("Backbone overrides: none") > next(i for i, ln in enumerate(with_clash) if note in ln)
    assert note not in m.format_table([other], {0: "t_hbond"}, [], _structure())


def test_format_table_heavy_angles_print_as_integers():
    m = load_script()
    measures = {"d_a": 2.83, "xda": 112.4, "dax": 124.6}
    row = m.Interaction("hbond", "good", ("a",), ("b",), measures, "graded from heavy atoms", ("m", 1), ("m", 2))
    text = m.format_table([row], {0: "t_hbond"}, [], _structure())
    assert "X-D..A 112" in text
    assert "D..A-X 125" in text
    assert "112.4" not in text


def test_format_table_labels_the_h_projection():
    m = load_script()
    row = m.Interaction("ch_pi", "good", ("a",), ("b",), {"proj": 0.5}, "", ("m", 1), ("m", 2))
    assert "H proj 0.50" in m.format_table([row], {0: "t_ch_pi"}, [], _structure())


def test_group_members_does_not_serialise_non_members():
    m = load_script()
    objects = {"g": "object:group", "ng": "object:group", "a": "object:measurement", "deep": "object:molecule"}
    objects |= {"other": "object:measurement", "loose": "object:molecule"}
    stub = StubCmd(objects=objects, groups={"a": "g", "ng": "g", "deep": "ng", "other": "h"})
    assert m.group_members(stub, "g") == ["ng", "a"]
    queried = [q.removeprefix("get_session:") for q in stub.queries if q.startswith("get_session:")]
    assert queried == ["g"]
    assert m.group_members(stub, "missing") == []


def test_release_foreign_members_uses_group_members():
    m = load_script()
    objects = {"g": "object:group", "g_hbond": "object:measurement", "mine": "object:molecule"}
    objects |= {"ng": "object:group", "deep": "object:molecule", "other": "object:molecule"}
    stub = StubCmd(objects=objects, groups={"g_hbond": "g", "mine": "g", "ng": "g", "deep": "ng"})
    m._release_foreign_members(stub, "g", ["g_hbond"])
    queried = [q.removeprefix("get_session:") for q in stub.queries if q.startswith("get_session:")]
    # Only the group is serialised, never "other", which is not a member.
    assert queried == ["g"]
    assert stub.groups == {"g_hbond": "g", "ng": "", "deep": "ng"}


LIMIT = "PYMOL_HP_MAX_OUTPUT_CHARS"
OVERRIDES_LINE = "Backbone helper overrides: B/ASP 29/O, B/ASP 29/C, B/ASP 29/CA"
FOOTER = "hydrogens: auto; 0 rows graded from heavy atoms; 0 rows with a virtual H"


@pytest.mark.parametrize(
    ("value", "budget"),
    [
        (None, 7000),
        ("2000.5", 1000),
        ("0", 0),
        ("-5", 0),
        ("inf", 7000),
        ("nan", 7000),
        ("abc", 7000),
        (" 3000 ", 2000),
    ],
)
def test_output_budget(monkeypatch, value, budget):
    if value is None:
        monkeypatch.delenv(LIMIT, raising=False)
    else:
        monkeypatch.setenv(LIMIT, value)
    assert load_script().output_budget() == budget


def test_budget_read_at_call_time(monkeypatch):
    m = load_script()
    monkeypatch.setenv(LIMIT, "4000")
    assert m.output_budget() == 3000
    monkeypatch.setenv(LIMIT, "5000")
    assert m.output_budget() == 4000


@pytest.fixture
def temp_dir(tmp_path, monkeypatch):
    """Point ``tempfile.gettempdir`` and the working directory at empty directories under ``tmp_path``."""
    temp = tmp_path / "temp"
    cwd = tmp_path / "cwd"
    temp.mkdir()
    cwd.mkdir()
    monkeypatch.setattr(load_script().tempfile, "gettempdir", lambda: str(temp))
    monkeypatch.chdir(cwd)
    return temp


def _table_rows(m, n, *, clash=False):
    """``n`` drawn H-bond rows from the backbone O of ASP 29 (atom 3), each about 100 characters wide."""
    rows = [
        m.Interaction("hbond", "good", ("B/ASP 29/O",), ("A/LIG 1/N",), {"h_a": 2.0}, "x" * 40, ("m", 3), ("m", 6))
        for _ in range(n)
    ]
    if clash:
        rows.append(
            m.Interaction("clash", "bad", ("B/ASP 29/O",), ("A/LIG 1/N",), {"ratio": 0.7}, "", ("m", 3), ("m", 6))
        )
    return rows


def _spill_run(monkeypatch, rows, *args, limit=None, stub=None, **kwargs):
    """Run ``interactions("lig", "site", *args, **kwargs)`` with ``rows`` as the H-bond rows, under ``limit``.

    :returns: The module, the stub, the structure and the rows the command returned.
    """
    m = load_script()
    if limit is None:
        monkeypatch.delenv(LIMIT, raising=False)
    else:
        monkeypatch.setenv(LIMIT, limit)
    s = _backbone_structure()
    monkeypatch.setattr(m, "read_structure", lambda *_args: s)
    monkeypatch.setattr(m, "atom_setting", lambda cmd, setting, obj, index: None)
    for cls in DEFAULTS:
        monkeypatch.setitem(m.DETECTORS, cls, lambda s, grid, heavy=False: [])
    monkeypatch.setitem(m.DETECTORS, "hbond", lambda s, grid, heavy=False: rows)
    stub = stub or _session()
    stub.counts.update({"(lig)": 3, "(site)": 4})
    monkeypatch.setitem(sys.modules, "pymol", types.SimpleNamespace(cmd=stub, CmdException=m.CmdException))
    return m, stub, s, m.interactions("lig", "site", *args, **kwargs)


def _table(m, rows, result, s):
    return m.format_table(rows, {i: r["object"] for i, r in enumerate(result)}, [OVERRIDES_LINE], s)


def test_long_table_spills(monkeypatch, capsys, temp_dir):
    rows = _table_rows(load_script(), 30, clash=True)
    m, _stub, s, result = _spill_run(monkeypatch, rows, limit="2000")
    table = _table(m, rows, result, s)
    assert len(table) > 2500
    [written] = temp_dir.iterdir()
    assert written.read_text(encoding="utf-8") == table
    assert capsys.readouterr().out.splitlines() == [
        f"Table: 31 rows, {len(table)} characters, more than this output allows; full table written to {written}",
        "hbond: good 30, medium 0, poor 0",
        "clash: ugly 0, bad 1",
        "clash ratios use PyMOL's vdW radii, not Maestro's",
        "Backbone overrides: 3 atoms (listed in the file)",
        FOOTER,
    ]
    assert written.is_absolute()


def test_temp_file_name_and_suffix(monkeypatch, capsys, temp_dir):
    m = load_script()
    monkeypatch.setattr(m.time, "localtime", lambda *_args: time.struct_time((2026, 12, 16, 10, 15, 0, 2, 350, 0)))
    rows = _table_rows(m, 30)
    _spill_run(monkeypatch, rows, limit="2000")
    _spill_run(monkeypatch, rows, limit="2000")
    stem = "pymol-interactions-interactions-20261216-101500"
    assert sorted(p.name for p in temp_dir.iterdir()) == [f"{stem}-2.txt", f"{stem}.txt"]
    heads = [ln for ln in capsys.readouterr().out.splitlines() if ln.startswith("Table: ")]
    assert [h.rsplit(" ", 1)[-1] for h in heads] == [str(temp_dir / f"{stem}.txt"), str(temp_dir / f"{stem}-2.txt")]


def test_short_table_prints_and_writes_no_file(monkeypatch, capsys, temp_dir):
    rows = _table_rows(load_script(), 1)
    m, _stub, s, result = _spill_run(monkeypatch, rows)
    assert capsys.readouterr().out == _table(m, rows, result, s) + "\n"
    assert list(temp_dir.iterdir()) == []
    assert list(Path.cwd().iterdir()) == []


def test_out_writes_short_table(monkeypatch, capsys, temp_dir):
    rows = _table_rows(load_script(), 1)
    m, _stub, s, result = _spill_run(monkeypatch, rows, out="  table.txt  ")
    table = _table(m, rows, result, s)
    assert capsys.readouterr().out == table + "\n"
    assert (Path.cwd() / "table.txt").read_text(encoding="utf-8") == table
    assert list(temp_dir.iterdir()) == []


def test_out_receives_a_long_table_and_is_printed_absolute(monkeypatch, capsys, temp_dir):
    rows = _table_rows(load_script(), 30)
    m, _stub, s, result = _spill_run(monkeypatch, rows, limit="2000", out="long.txt")
    path = Path.cwd() / "long.txt"
    assert path.read_text(encoding="utf-8") == _table(m, rows, result, s)
    assert capsys.readouterr().out.splitlines()[0].endswith(f"full table written to {path}")
    assert list(temp_dir.iterdir()) == []


def test_out_expands_the_home_directory(monkeypatch, capsys, temp_dir, tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    rows = _table_rows(load_script(), 1)
    m, _stub, s, result = _spill_run(monkeypatch, rows, out="~/x.txt")
    assert (home / "x.txt").read_text(encoding="utf-8") == _table(m, rows, result, s)
    assert list(Path.cwd().iterdir()) == []
    assert list(temp_dir.iterdir()) == []


def test_quiet_with_out_prints_nothing_and_writes(monkeypatch, capsys, temp_dir, tmp_path):
    rows = _table_rows(load_script(), 30)
    path = tmp_path / "quiet.txt"
    m, _stub, s, result = _spill_run(monkeypatch, rows, limit="2000", quiet=1, out=str(path))
    assert capsys.readouterr().out == ""
    assert path.read_text(encoding="utf-8") == _table(m, rows, result, s)
    assert list(temp_dir.iterdir()) == []


def test_quiet_without_out_writes_nothing(monkeypatch, capsys, temp_dir):
    _spill_run(monkeypatch, _table_rows(load_script(), 30), limit="2000", quiet=1)
    assert capsys.readouterr().out == ""
    assert list(temp_dir.iterdir()) == []
    assert list(Path.cwd().iterdir()) == []


@pytest.mark.parametrize("where", ["directory", "missing directory"])
def test_unwritable_out(monkeypatch, capsys, temp_dir, tmp_path, where):
    path = tmp_path if where == "directory" else tmp_path / "missing" / "table.txt"
    rows = _table_rows(load_script(), 30)
    m, _stub, s, result = _spill_run(monkeypatch, rows, limit="2000", out=str(path))
    first, *rest = capsys.readouterr().out.splitlines()
    assert first.startswith(f"could not write {path}: ")
    assert len(first) > len(f"could not write {path}: ")
    assert "\n".join(rest) == _table(m, rows, result, s)
    assert list(temp_dir.iterdir()) == []
    with pytest.raises(m.CmdException, match=r"^could not write ") as caught:
        _spill_run(monkeypatch, rows, limit="2000", quiet=1, out=str(path))
    assert str(caught.value).startswith(f"could not write {path}: ")


def test_unwritable_out_under_quiet_raises_after_drawing(monkeypatch, tmp_path):
    m = load_script()
    stub = _session()
    with pytest.raises(m.CmdException, match=r"^could not write "):
        _spill_run(monkeypatch, _table_rows(m, 1), quiet=1, out=str(tmp_path), stub=stub)
    assert stub.objects["interactions"] == "object:group"
    assert stub.groups == {"interactions_hbond": "interactions"}
    assert ("set", (HELPER, 0, _sel(3))) in _helper_calls(stub)


class _HalfWrite:
    """A writable file handle that writes half of what it is given, then fails as a full disk would."""

    def __init__(self, handle):
        self._handle = handle

    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        self._handle.close()

    def write(self, text):
        self._handle.write(text[: len(text) // 2])
        self._handle.flush()
        raise OSError(errno.ENOSPC, os.strerror(errno.ENOSPC))

    def __getattr__(self, attr):
        return getattr(self._handle, attr)


def _fail_mid_write(monkeypatch, m):
    real_fdopen = os.fdopen

    def half_fdopen(fd, mode="r", *args, **kwargs):
        handle = real_fdopen(fd, mode, *args, **kwargs)
        return _HalfWrite(handle) if mode in {"w", "x"} else handle

    monkeypatch.setattr(m.os, "fdopen", half_fdopen)


def _fail_call(owner, name):
    def patch(monkeypatch, m):
        def fail(*_args):
            raise OSError(errno.EIO, os.strerror(errno.EIO))

        monkeypatch.setattr(getattr(m, owner), name, fail)

    return patch


@pytest.mark.parametrize(
    "fail",
    [_fail_mid_write, _fail_call("os", "fsync"), _fail_call("Path", "replace")],
    ids=["write", "fsync", "replace"],
)
def test_failed_out_write_keeps_the_old_file(monkeypatch, capsys, temp_dir, tmp_path, fail):
    folder = tmp_path / "kept"
    folder.mkdir()
    path = folder / "table.txt"
    old = b"the previous table\n" * 50
    path.write_bytes(old)
    m = load_script()
    rows = _table_rows(m, 30)
    fail(monkeypatch, m)
    m, _stub, s, result = _spill_run(monkeypatch, rows, limit="2000", out=str(path))
    first, *rest = capsys.readouterr().out.splitlines()
    assert first.startswith(f"could not write {path}: ")
    assert "\n".join(rest) == _table(m, rows, result, s)
    assert path.read_bytes() == old
    assert [p.name for p in folder.iterdir()] == ["table.txt"]
    assert list(temp_dir.iterdir()) == []


def test_out_replaces_an_existing_file_and_keeps_its_mode(monkeypatch, capsys, temp_dir):
    path = Path.cwd() / "table.txt"
    path.write_text("old", encoding="utf-8")
    path.chmod(0o640)
    rows = _table_rows(load_script(), 1)
    m, _stub, s, result = _spill_run(monkeypatch, rows, out="table.txt")
    assert path.read_text(encoding="utf-8") == _table(m, rows, result, s)
    assert path.stat().st_mode & 0o777 == 0o640
    assert [p.name for p in Path.cwd().iterdir()] == ["table.txt"]
    capsys.readouterr()


@pytest.fixture
def umask():
    """Set the process umask to 0o022 for one test, and restore the old one afterwards."""
    original = os.umask(0o022)
    yield
    os.umask(original)


def test_spill_file_is_private(monkeypatch, capsys, temp_dir, umask):
    _spill_run(monkeypatch, _table_rows(load_script(), 30), limit="2000")
    [written] = temp_dir.iterdir()
    assert stat.S_IMODE(written.stat().st_mode) == 0o600
    capsys.readouterr()


@pytest.mark.parametrize(("mask", "mode"), [(0o022, 0o644), (0o077, 0o600)])
def test_new_out_file_follows_the_umask(monkeypatch, capsys, temp_dir, mask, mode):
    original = os.umask(mask)
    try:
        _spill_run(monkeypatch, _table_rows(load_script(), 1), out="table.txt")
        _spill_run(monkeypatch, _table_rows(load_script(), 30), limit="2000")
    finally:
        os.umask(original)
    assert stat.S_IMODE((Path.cwd() / "table.txt").stat().st_mode) == mode
    # The automatic file sits in the shared temporary directory, so it stays private.
    [spilled] = temp_dir.iterdir()
    assert stat.S_IMODE(spilled.stat().st_mode) == 0o600
    capsys.readouterr()


def test_out_write_never_touches_the_umask(monkeypatch, capsys, temp_dir):
    # The umask is process-wide, and PyMOL runs other threads whose new files it would affect.
    existing = Path.cwd() / "old.txt"
    existing.write_text("old", encoding="utf-8")
    m = load_script()
    calls = []

    def recording_umask(*args):
        calls.append(args)
        raise AssertionError("os.umask called")

    monkeypatch.setattr(m.os, "umask", recording_umask)
    rows = _table_rows(m, 1)
    for name in ["new.txt", "old.txt"]:
        m, _stub, s, result = _spill_run(monkeypatch, rows, out=name)
        assert (Path.cwd() / name).read_text(encoding="utf-8") == _table(m, rows, result, s)
    assert calls == []
    capsys.readouterr()


@pytest.mark.parametrize("existing", [False, True], ids=["new", "existing"])
def test_out_staging_file_mode_while_written(monkeypatch, capsys, temp_dir, umask, existing):
    path = Path.cwd() / "table.txt"
    if existing:
        path.write_text("old", encoding="utf-8")
        path.chmod(0o644)
    m = load_script()
    modes = []
    real_fsync = os.fsync

    def recording_fsync(fd):
        modes.append(stat.S_IMODE(os.fstat(fd).st_mode))
        real_fsync(fd)

    monkeypatch.setattr(m.os, "fsync", recording_fsync)
    _spill_run(monkeypatch, _table_rows(m, 1), out="table.txt")
    # A new file is created with the umask's mode, which it keeps; an existing file's mode is
    # copied onto the staging file only once the table is complete.
    assert modes == ([0o600] if existing else [0o644])
    assert stat.S_IMODE(path.stat().st_mode) == 0o644
    capsys.readouterr()


def test_out_symlink_is_written_through_and_kept(monkeypatch, capsys, temp_dir, tmp_path):
    folder = tmp_path / "real"
    folder.mkdir()
    real = folder / "table.txt"
    real.write_text("old", encoding="utf-8")
    link = Path.cwd() / "link.txt"
    link.symlink_to(real)
    rows = _table_rows(load_script(), 30)
    m, _stub, s, result = _spill_run(monkeypatch, rows, limit="2000", out="link.txt")
    assert link.is_symlink()
    assert link.readlink() == real
    assert real.read_text(encoding="utf-8") == _table(m, rows, result, s)
    assert capsys.readouterr().out.splitlines()[0].endswith(f"full table written to {link}")
    assert [p.name for p in folder.iterdir()] == ["table.txt"]
    assert [p.name for p in Path.cwd().iterdir()] == ["link.txt"]


def test_out_must_be_a_path_or_none(monkeypatch):
    m = load_script()
    stub = _session()
    with pytest.raises(m.CmdException, match=r"^out must be a file path$"):
        _spill_run(monkeypatch, _table_rows(m, 1), out=5, stub=stub)
    assert not [c for c in stub.calls if c[0] in {"distance", "pseudoatom", "set_name"}]


def test_out_none_means_no_file(monkeypatch, capsys, temp_dir):
    rows = _table_rows(load_script(), 1)
    _spill_run(monkeypatch, rows, out="")
    empty = capsys.readouterr().out
    _spill_run(monkeypatch, rows, out=None)
    assert capsys.readouterr().out == empty
    assert list(Path.cwd().iterdir()) == []
    assert list(temp_dir.iterdir()) == []


def _fake_stat(mode, *, nlink=1, uid=None):
    return SimpleNamespace(st_mode=mode, st_nlink=nlink, st_uid=os.getuid() if uid is None else uid)


_DESTINATIONS = {
    "dir": (_fake_stat(stat.S_IFDIR | 0o755), True),
    "fifo": (_fake_stat(stat.S_IFIFO | 0o644), True),
    "readonly": (_fake_stat(stat.S_IFREG | 0o444), False),
    "hardlink": (_fake_stat(stat.S_IFREG | 0o644, nlink=2), True),
    "other_owner": (_fake_stat(stat.S_IFREG | 0o666, uid=os.getuid() + 1), True),
    "plain": (_fake_stat(stat.S_IFREG | 0o644), True),
}


@pytest.mark.parametrize(
    ("case", "expected"),
    [
        ("missing", ("replace", "")),
        ("dir", ("refuse", "Is a directory")),
        ("fifo", ("in_place", "")),
        ("readonly", ("refuse", "Permission denied")),
        ("hardlink", ("in_place", "")),
        ("other_owner", ("in_place", "")),
        ("plain", ("replace", "")),
    ],
)
def test_destination_mode(monkeypatch, case, expected):
    m = load_script()
    real_access = os.access
    target = Path("/x")
    info = None if case == "missing" else _DESTINATIONS[case][0]

    # os is shared with pytest, so only the target is faked and every other path is passed on.
    def fake_access(path, mode, *args, **kwargs):
        if path != target:
            return real_access(path, mode, *args, **kwargs)
        assert mode == os.W_OK
        return _DESTINATIONS[case][1]

    with monkeypatch.context() as patch:
        patch.setattr(m.os, "access", fake_access)
        result = m._destination_mode(target, info)
    assert result == expected


def test_in_place_refuses_a_file_swapped_in_after_classification(tmp_path):
    m = load_script()
    target = tmp_path / "out.txt"
    target.write_text("old", encoding="utf-8")
    info = target.stat()
    target.unlink()
    target.write_text("other", encoding="utf-8")  # a new inode at the same path
    with pytest.raises(OSError, match="destination changed before writing"):
        m._write_in_place("table", target, info)
    assert target.read_text(encoding="utf-8") == "other"


@pytest.mark.skipif(not hasattr(os, "O_NOFOLLOW"), reason="no O_NOFOLLOW on this platform")
def test_in_place_refuses_a_symlink_swapped_in_after_classification(tmp_path):
    m = load_script()
    target, victim = tmp_path / "out.txt", tmp_path / "victim.txt"
    target.write_text("old", encoding="utf-8")
    victim.write_text("keep", encoding="utf-8")
    info = target.stat()
    target.unlink()
    target.symlink_to(victim)
    with pytest.raises(OSError, match="symbolic links") as caught:
        m._write_in_place("table", target, info)
    assert caught.value.errno == errno.ELOOP
    assert victim.read_text(encoding="utf-8") == "keep"


def test_in_place_without_o_nofollow_refuses_a_swapped_symlink(monkeypatch, tmp_path):
    m = load_script()
    target, victim = tmp_path / "out.txt", tmp_path / "victim.txt"
    target.write_text("old", encoding="utf-8")
    victim.write_text("keep", encoding="utf-8")
    info = target.stat()
    target.unlink()
    target.symlink_to(victim)
    monkeypatch.setattr(m.os, "O_NOFOLLOW", 0, raising=False)
    with pytest.raises(OSError, match="destination changed before writing"):
        m._write_in_place("table", target, info)
    assert victim.read_text(encoding="utf-8") == "keep"


def test_in_place_does_not_recreate_a_deleted_destination(tmp_path):
    m = load_script()
    target = tmp_path / "out.txt"
    target.write_text("old", encoding="utf-8")
    info = target.stat()
    target.unlink()
    with pytest.raises(FileNotFoundError):
        m._write_in_place("table", target, info)
    assert not target.exists()


def test_write_table_reports_a_destination_deleted_after_classification(monkeypatch, tmp_path):
    m = load_script()
    target, other = tmp_path / "a", tmp_path / "b"
    target.write_text("old", encoding="utf-8")
    os.link(target, other)  # two links, so the destination is classified in_place
    real_mode = m._destination_mode

    def classify_then_delete(path, info):
        result = real_mode(path, info)
        target.unlink()
        return result

    monkeypatch.setattr(m, "_destination_mode", classify_then_delete)
    message = m._write_table("table", target)
    assert message == f"could not write {target}: No such file or directory"
    assert not target.exists()
    assert other.read_text(encoding="utf-8") == "old"


def test_replace_fallback_refuses_a_file_swapped_in_after_classification(monkeypatch, tmp_path):
    m = load_script()
    target = tmp_path / "out.txt"
    target.write_text("old", encoding="utf-8")
    info = target.stat()
    target.unlink()
    target.write_text("other", encoding="utf-8")

    def refuse(path, mode):
        raise PermissionError(errno.EACCES, "Permission denied", str(path))

    monkeypatch.setattr(m, "_create_exclusive", refuse)
    with pytest.raises(OSError, match="destination changed before writing"):
        m._replace_file("table", target, info)
    assert target.read_text(encoding="utf-8") == "other"


@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="no named pipes on this platform")
def test_in_place_refuses_a_readerless_fifo_swapped_in_after_classification(tmp_path):
    m = load_script()
    target = tmp_path / "out.txt"
    target.write_text("old", encoding="utf-8")
    info = target.stat()
    target.unlink()
    os.mkfifo(target)  # nothing reads it, so a blocking open would never return
    outcome = []

    def attempt():
        try:
            m._write_in_place("table", target, info)
        except OSError as error:
            outcome.append(error)

    worker = threading.Thread(target=attempt, daemon=True)
    worker.start()
    worker.join(5)
    assert not worker.is_alive(), "the open blocked on a pipe with no reader"
    assert len(outcome) == 1
    assert outcome[0].errno == errno.ENXIO
    assert "destination changed before writing" in str(outcome[0])


def _enxio_open(target, before=lambda: None):
    def fake_open(path, flags, *args):
        before()
        raise OSError(errno.ENXIO, os.strerror(errno.ENXIO), str(target))

    return fake_open


def test_in_place_keeps_enxio_from_a_device_without_backing(monkeypatch, tmp_path):
    m = load_script()
    target = tmp_path / "out.txt"
    target.write_text("old", encoding="utf-8")
    info = target.stat()
    monkeypatch.setattr(m.os, "open", _enxio_open(target))
    with pytest.raises(OSError, match=os.strerror(errno.ENXIO)) as raised:
        m._write_in_place("table", target, info)
    assert raised.value.errno == errno.ENXIO
    assert raised.value.strerror == os.strerror(errno.ENXIO)
    assert "destination changed" not in str(raised.value)


def test_in_place_keeps_enxio_when_the_destination_is_gone(monkeypatch, tmp_path):
    m = load_script()
    target = tmp_path / "out.txt"
    target.write_text("old", encoding="utf-8")
    info = target.stat()
    monkeypatch.setattr(m.os, "open", _enxio_open(target, before=target.unlink))
    with pytest.raises(OSError, match=os.strerror(errno.ENXIO)) as raised:
        m._write_in_place("table", target, info)
    assert raised.value.errno == errno.ENXIO
    assert not isinstance(raised.value, FileNotFoundError)
    assert "destination changed" not in str(raised.value)


@pytest.mark.skipif(not hasattr(os, "O_NONBLOCK"), reason="no O_NONBLOCK on this platform")
def test_in_place_restores_blocking_mode_after_a_non_fifo_open(monkeypatch, tmp_path):
    m = load_script()
    target = tmp_path / "out.txt"
    target.write_text("old", encoding="utf-8")
    seen = {}
    real_open = os.open
    real_set_blocking = os.set_blocking

    def spy_open(path, flags, *args):
        seen["open_flags"] = flags
        return real_open(path, flags, *args)

    def spy_set_blocking(fd, blocking):
        seen["blocking"] = blocking
        real_set_blocking(fd, blocking)

    monkeypatch.setattr(m.os, "open", spy_open)
    monkeypatch.setattr(m.os, "set_blocking", spy_set_blocking)
    m._write_in_place("table", target, target.stat())
    assert seen["open_flags"] & os.O_NONBLOCK
    assert seen["blocking"] is True
    assert target.read_text(encoding="utf-8") == "table"


@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="no named pipes on this platform")
def test_in_place_never_truncates_a_fifo(monkeypatch, tmp_path):
    m = load_script()
    pipe = tmp_path / "pipe"
    os.mkfifo(pipe)
    reader = os.open(pipe, os.O_RDONLY | os.O_NONBLOCK)
    truncated = []
    monkeypatch.setattr(m.os, "ftruncate", lambda fd, length: truncated.append(fd))
    try:
        m._write_in_place("table", pipe, pipe.stat())
        assert os.read(reader, 100) == b"table"
    finally:
        os.close(reader)
    assert truncated == []


def test_in_place_open_flags_include_o_binary(monkeypatch, tmp_path):
    m = load_script()
    target = tmp_path / "out.txt"
    target.write_text("old", encoding="utf-8")
    bit = 1 << 30
    monkeypatch.setattr(m.os, "O_BINARY", bit, raising=False)
    seen = []
    real_open = os.open

    def spy(path, flags, *args):
        seen.append(flags)
        return real_open(path, flags & ~bit, *args)

    monkeypatch.setattr(m.os, "open", spy)
    m._write_in_place("table", target, target.stat())
    assert seen
    assert seen[0] & bit
    assert target.read_text(encoding="utf-8") == "table"


def test_out_with_a_nul_character_is_reported(monkeypatch, temp_dir):
    rows = _table_rows(load_script(), 1)
    m = load_script()
    stub = _session()
    with pytest.raises(m.CmdException, match=r"^could not write "):
        _spill_run(monkeypatch, rows, quiet=1, out="bad\0name.txt", stub=stub)
    assert stub.objects["interactions"] == "object:group"
    assert list(temp_dir.iterdir()) == []


@pytest.mark.parametrize("out", ["/", "<tmp dir>"])
def test_out_directory_is_refused(monkeypatch, capsys, temp_dir, out):
    out = str(temp_dir) if out == "<tmp dir>" else out
    rows = _table_rows(load_script(), 1)
    m, _stub, s, result = _spill_run(monkeypatch, rows, out=out)
    first, *rest = capsys.readouterr().out.splitlines()
    assert first == f"could not write {out}: Is a directory"
    assert "\n".join(rest) == _table(m, rows, result, s)
    assert list(temp_dir.iterdir()) == []


def test_out_dev_null_reports_no_failure(monkeypatch, capsys, temp_dir):
    rows = _table_rows(load_script(), 1)
    m, _stub, s, result = _spill_run(monkeypatch, rows, out="/dev/null")
    assert capsys.readouterr().out == _table(m, rows, result, s) + "\n"


def test_out_symlink_to_dev_null(monkeypatch, capsys, temp_dir):
    link = Path.cwd() / "link"
    link.symlink_to("/dev/null")
    rows = _table_rows(load_script(), 1)
    _spill_run(monkeypatch, rows, out="link")
    assert "could not write" not in capsys.readouterr().out
    assert link.is_symlink()
    assert link.readlink() == Path("/dev/null")
    assert [p.name for p in Path.cwd().iterdir()] == ["link"]


@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="no named pipes on this platform")
def test_out_fifo_receives_the_table(monkeypatch, capsys, temp_dir):
    path = Path.cwd() / "pipe"
    os.mkfifo(path)
    received = []

    def read():
        with path.open(encoding="utf-8") as handle:
            received.append(handle.read())

    # Started first, so that the command's open for writing finds a reader and never blocks.
    reader = threading.Thread(target=read, daemon=True)
    reader.start()
    rows = _table_rows(load_script(), 1)
    m, _stub, s, result = _spill_run(monkeypatch, rows, out="pipe")
    reader.join(timeout=10)
    if reader.is_alive() and stat.S_ISFIFO(path.stat().st_mode):
        # Release the waiting reader, so that a failure here never leaves a thread blocked.
        os.close(os.open(path, os.O_WRONLY | os.O_NONBLOCK))
    assert not reader.is_alive()
    assert received == [_table(m, rows, result, s)]
    assert stat.S_ISFIFO(path.stat().st_mode)
    capsys.readouterr()


@pytest.mark.skipif(os.geteuid() == 0, reason="root can write a 0444 file")
def test_out_read_only_file_is_refused(monkeypatch, capsys, temp_dir):
    path = Path.cwd() / "table.txt"
    path.write_text("old", encoding="utf-8")
    path.chmod(0o444)
    try:
        rows = _table_rows(load_script(), 1)
        m, _stub, s, result = _spill_run(monkeypatch, rows, out="table.txt")
        first, *rest = capsys.readouterr().out.splitlines()
        assert first == f"could not write {path}: Permission denied"
        assert "\n".join(rest) == _table(m, rows, result, s)
        assert path.read_text(encoding="utf-8") == "old"
        assert [p.name for p in Path.cwd().iterdir()] == ["table.txt"]
    finally:
        path.chmod(0o644)


def test_out_through_a_hard_link(monkeypatch, capsys, temp_dir):
    a, b = Path.cwd() / "a", Path.cwd() / "b"
    a.write_text("old", encoding="utf-8")
    os.link(a, b)
    rows = _table_rows(load_script(), 1)
    m, _stub, s, result = _spill_run(monkeypatch, rows, out="a")
    table = _table(m, rows, result, s)
    assert a.read_text(encoding="utf-8") == table
    assert b.read_text(encoding="utf-8") == table
    assert a.stat().st_ino == b.stat().st_ino
    assert sorted(p.name for p in Path.cwd().iterdir()) == ["a", "b"]
    capsys.readouterr()


def test_out_file_in_read_only_directory(monkeypatch, capsys, temp_dir, tmp_path):
    folder = tmp_path / "locked"
    folder.mkdir()
    path = folder / "table.txt"
    path.write_text("old", encoding="utf-8")
    folder.chmod(0o555)
    try:
        rows = _table_rows(load_script(), 1)
        m, _stub, s, result = _spill_run(monkeypatch, rows, out=str(path))
        assert capsys.readouterr().out == _table(m, rows, result, s) + "\n"
        assert path.read_text(encoding="utf-8") == _table(m, rows, result, s)
        assert [p.name for p in folder.iterdir()] == ["table.txt"]
    finally:
        folder.chmod(0o755)


def test_out_is_the_eighth_positional_argument(monkeypatch, capsys, temp_dir, tmp_path):
    path = tmp_path / "positional.txt"
    rows = _table_rows(load_script(), 1)
    m, _stub, s, result = _spill_run(monkeypatch, rows, "default", "interactions", 0, 1, "auto", str(path))
    assert path.read_text(encoding="utf-8") == _table(m, rows, result, s)
    assert capsys.readouterr().out == ""


def test_interactions_clear_accepts_all(monkeypatch, capsys):
    # validate_name refuses reserved words, but interactions_clear deliberately does not check them.
    _clear(monkeypatch, _session(objects={}, groups={}), name="all")
    assert capsys.readouterr().out == "interactions_clear: nothing to clear for all\n"


def test_write_table_classifies_with_lstat(monkeypatch, tmp_path):
    m = load_script()
    target = tmp_path / "out.txt"
    target.write_text("old", encoding="utf-8")
    seen = []
    real_lstat = os.lstat
    # os.path.realpath lstats the path itself, so it is stubbed out to leave only the classification.
    monkeypatch.setattr(os.path, "realpath", str)

    def spy(path, *args, **kwargs):
        seen.append(Path(path))
        return real_lstat(path, *args, **kwargs)

    monkeypatch.setattr(os, "lstat", spy)
    assert m._write_table("table", target) is None
    assert target in seen
    assert target.read_text(encoding="utf-8") == "table"


def _model_from(atoms, extra=()):
    """Turn built test atoms (plus ``extra`` model atoms) into a stub model, keeping their bonds."""
    index = {a.key: i for i, a in enumerate(atoms)}
    model_atoms = [
        _model_atom(a.key[1], a.elem, a.name, list(a.coord), resn=a.resn, resi=a.resi, chain=a.chain) for a in atoms
    ]
    bonds = [
        SimpleNamespace(index=[index[a.key], index[k]], order=o) for a in atoms for k, o in a.neighbors if a.key < k
    ]
    return SimpleNamespace(atom=[*model_atoms, *extra], bond=bonds)


def test_prefixes_on_ring_charged_group_and_amide_labels():
    # The ring sits in one object and the amide in another, each side with its own Lys NZ.
    m, _s, _grid, atoms = amide_contact()
    ring, amide = atoms[:6], atoms[6:]
    one, two = "1ubq", "1ubq_m01000000"
    lys1 = _model_atom(900, "N", "NZ", [20.0, 0.0, 0.0], resn="LYS", resi="6", charge=1)
    lys2 = _model_atom(901, "N", "NZ", [-20.0, 0.0, 0.0], resn="LYS", resi="7", charge=1)
    index_sets = {
        "(lig)": [(two, a.key[1]) for a in amide] + [(two, 901)],
        "(site)": [(one, a.key[1]) for a in ring] + [(one, 900)],
        "end:polymer.protein": [],
        "end:solvent": [],
    }
    stub = _TwoObjectCmd({one: _model_from(ring, [lys1]), two: _model_from(amide, [lys2])}, index_sets=index_sets)
    s = m.read_structure(stub, "lig", "site", ["amide_pi"], 1)
    grid = m.Grid(s.side(1) + s.side(2))

    (ring_obj,) = m.perception_rings(s)
    assert ring_obj.label().startswith(f"{one}:")
    (group1,) = m.charged_groups(s, 1)
    (group2,) = m.charged_groups(s, 2)
    assert group1.label() == f"{two}:A/LYS 7/+"
    assert group2.label() == f"{one}:A/LYS 6/+"
    (row,) = m.detect_amide_pi(s, grid)
    assert row.end1.label == f"{two}:A/GLY 5/amide"
    assert all(label.startswith(f"{two}:") for label in row.atoms1)
    assert all(label.startswith(f"{one}:") for label in row.atoms2)
    table = m.format_table([row], {0: "obj"}, [], s)
    assert f"{two}:A/GLY 5/N" in table
    assert f"{one}:A/PHE 1/ring6" in table
