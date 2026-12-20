"""Tests for parse_mate, operator_colour, cutaway_hidden and style_lattice."""

import copy
import re

import pytest

from support.styling import StubCmd, install_stub, load_script

CODES = ("01000000", "0200-1-1")
# The camera looks down -z with no rotation, so camera z is model z.
IDENTITY_VIEW = [1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, -50.0, 0.0, 0.0, 0.0, 40.0, 60.0, -20.0]
WITHIN = re.compile(r"^(?P<what>.+?) within (?P<dist>[\d.]+) of (?P<other>.+)$")
BYRES = re.compile(r"^byres \((?P<inner>.+)\)$")
POLYMER = re.compile(r"^(?P<base>.+) and polymer$")


class LatticeCmd(StubCmd):
    """A StubCmd that also plays ``symexp``, ``get_symmetry``, ``get_view`` and ``within``."""

    def __init__(self, *, symmetry=True, **tables):
        super().__init__(**tables)
        self.symmetry = symmetry

    def get_symmetry(self, name, *args, **kwargs):
        value = [10.0, 10.0, 10.0, 90.0, 90.0, 90.0, "P 1"] if self.symmetry else None
        return self._record("get_symmetry", (name, *args), kwargs, lambda: value)

    def get_view(self, *args, **kwargs):
        return self._record("get_view", args, kwargs, lambda: tuple(self.view))

    def symexp(self, prefix, obj, selection, cutoff, *args, **kwargs):
        def act():
            for n, code in enumerate(CODES):
                name = f"{prefix}{code}"
                for a in [a for a in self.atoms if a["model"] == obj]:
                    atom = {k: v for k, v in a.items() if k != "p"}
                    atom.update(model=name, coord=(a["coord"][0] + 100.0 * (n + 1), a["coord"][1], a["coord"][2]))
                    atom["p"] = a["p"].__class__(**vars(a["p"]))
                    self.atoms.append(atom)
                self.objects[name] = "object:molecule"
                self.enabled.add(name)

        self._record("symexp", (prefix, obj, selection, cutoff, *args), kwargs, act)

    def _resolve(self, selection):
        text = str(selection).strip()
        while text.startswith("(") and text.endswith(")") and self._balanced(text[1:-1]):
            text = text[1:-1].strip()
        polymer = POLYMER.match(text)
        if polymer:
            # An atom is polymer unless a test marks it ``polymer=False``, as it would a water.
            keys = set(self._resolve(polymer["base"]))
            return [
                (a["model"], a["index"])
                for a in self.atoms
                if (a["model"], a["index"]) in keys and a.get("polymer", True)
            ]
        byres = BYRES.match(text)
        if byres:
            keys = set(self._resolve(byres["inner"]))
            residues = {(a["model"], a["chain"], a["resi"]) for a in self.atoms if (a["model"], a["index"]) in keys}
            return [(a["model"], a["index"]) for a in self.atoms if (a["model"], a["chain"], a["resi"]) in residues]
        within = WITHIN.match(text)
        if within:
            near = float(within["dist"])
            other = [a["coord"] for a in self._selected_atoms(within["other"])]
            return [
                (a["model"], a["index"])
                for a in self._selected_atoms(within["what"])
                if any(sum((p - q) ** 2 for p, q in zip(a["coord"], c, strict=True)) <= near**2 for c in other)
            ]
        return super()._resolve(text)


def _atom(index, model="1ubq", x=0.0, z=0.0):
    return {
        "model": model,
        "index": index,
        "ID": index,
        "elem": "C",
        "name": f"C{index}",
        "resn": "ALA",
        "resi": str(index),
        "chain": "A",
        "segi": "",
        "color": 3,
        "vdw": 1.7,
        "ss": "L",
        "reps": 33,
        "coord": (x, 0.0, z),
    }


def lattice_stub(monkeypatch, *, symmetry=True, **tables):
    """A molecule ``1ubq`` of two atoms whose symexp gives two mates, ``<prefix>01000000`` and ``<prefix>0200-1-1``."""
    atoms = [_atom(1), _atom(2, x=3.0)]
    stub = LatticeCmd(
        symmetry=symmetry,
        atoms=atoms,
        objects={"1ubq": "object:molecule"},
        enabled={"1ubq"},
        view=list(IDENTITY_VIEW),
        **tables,
    )
    install_stub(monkeypatch, stub)
    return load_script(), stub


def _snapshot(stub):
    return (
        sorted(stub.objects),
        sorted(stub.enabled),
        sorted(stub.cell),
        dict(stub.groups),
        [(a["model"], a["color"], a["reps"], a["segi"]) for a in stub.atoms],
        dict(stub.settings),
        {k: v for k, v in stub.object_settings.items() if v},
    )


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("1ubq_m03000000", (3, "03000000")),
        ("1ubq_m0300-1-1", (3, "0300-1-1")),
        ("1ubq_m00000100", (0, "00000100")),
    ],
)
def test_parse_mate(name, expected):
    assert load_script().parse_mate(name, "1ubq_m") == expected


@pytest.mark.parametrize("name", ["1ubq_mates", "1ubq_m0300002", "other_m01000000", "1ubq_m01000200"])
def test_parse_mate_rejects_other_names(name):
    with pytest.raises(ValueError, match="symexp"):
        load_script().parse_mate(name, "1ubq_m")


def test_operator_colours_cycle():
    m = load_script()
    assert [m.operator_colour(i) for i in range(6)] == [
        "hp_st_gray80",
        "hp_st_op_1",
        "hp_st_op_2",
        "hp_st_op_3",
        "hp_st_op_1",
        "hp_st_op_2",
    ]


def test_cutaway_hides_only_mates_in_front():
    assert load_script().cutaway_hidden({"a": 10.1, "b": 4.9, "c": -20.0}, 0.0) == {"a"}


def test_lattice_groups_names_and_segi(monkeypatch):
    m, stub = lattice_stub(monkeypatch)
    result = m.style_lattice("1ubq", mode="cutaway_cartoon")
    assert sorted(result["mates"]) == ["1ubq_m01000000", "1ubq_m0200-1-1"]
    assert {stub.groups[n] for n in result["mates"]} == {"1ubq_mates"}
    assert {a["segi"] for a in stub.atoms if a["model"] == "1ubq_m0200-1-1"} == {"0200-1-1"}
    assert {a["segi"] for a in stub.atoms if a["model"] == "1ubq"} == {""}
    assert result["group"] == "1ubq_mates"
    assert result["mate"] == ""


def test_lattice_runs_symexp_with_the_cutoff_and_colours(monkeypatch):
    m, stub = lattice_stub(monkeypatch)
    m.style_lattice("1ubq", cutoff="5")
    ((_, args, _),) = [c for c in stub.calls if c[0] == "symexp"]
    assert args[1:] == ("1ubq", "(1ubq)", 5.0)
    assert args[0].startswith("_hp_st_tmp_")
    colours = {a["model"]: a["color"] for a in stub.atoms}
    assert colours == {"1ubq": "hp_st_asu", "1ubq_m01000000": "hp_st_op_1", "1ubq_m0200-1-1": "hp_st_op_2"}


def test_cutaway_sets_the_globals_and_hides_the_mates_in_front(monkeypatch):
    m, stub = lattice_stub(monkeypatch)
    # The first mate's centre is 20 A nearer the camera than the ASU (z is toward the camera).
    original = stub.symexp

    def near_first(prefix, obj, selection, cutoff, *args, **kwargs):
        original(prefix, obj, selection, cutoff, *args, **kwargs)
        for a in stub.atoms:
            if a["model"] == f"{prefix}01000000":
                a["coord"] = (0.0, 0.0, 20.0)

    stub.symexp = near_first
    result = m.style_lattice("1ubq")
    assert result["hidden"] == ["1ubq_m01000000"]
    assert "1ubq_m01000000" not in stub.enabled
    assert {"1ubq_m0200-1-1", "1ubq_mates", "1ubq"} <= stub.enabled
    assert stub.settings["ray_trace_disco_factor"] == 0.3
    assert stub.settings["depth_cue"] == 1


def test_cell_is_shown_in_grey(monkeypatch):
    m, stub = lattice_stub(monkeypatch)
    m.style_lattice("1ubq")
    assert "1ubq" in stub.cell
    assert stub.object_settings["1ubq"]["cell_color"] == "hp_st_gray40"


def test_cell_off_leaves_the_cell_alone(monkeypatch):
    m, stub = lattice_stub(monkeypatch)
    m.style_lattice("1ubq", cell="0")
    assert "1ubq" not in stub.cell


def test_interface_hides_the_cell_by_default(monkeypatch):
    _m, stub, _frames, _result = _interface(monkeypatch)
    assert "1ubq" not in stub.cell
    assert "cell_color" not in stub.object_settings.get("1ubq", {})


def test_interface_cell_one_shows_the_cell(monkeypatch):
    _m, stub, _frames, _result = _interface(monkeypatch, cell="1")
    assert "1ubq" in stub.cell
    assert stub.object_settings["1ubq"]["cell_color"] == "hp_st_gray40"


def test_cutaway_cell_zero_hides_the_cell(monkeypatch):
    m, stub = lattice_stub(monkeypatch)
    m.style_lattice("1ubq", cell="0")
    assert "1ubq" not in stub.cell


def test_cutaway_then_interface_ends_with_the_cell_hidden(monkeypatch):
    m, stub, _frames = _interface_setup(monkeypatch)
    m.style_lattice("1ubq")
    assert "1ubq" in stub.cell
    m.style_lattice("1ubq", mode="interface")
    assert "1ubq" not in stub.cell
    m.style_reset(quiet="1")
    assert "1ubq" not in stub.cell


def test_a_cell_shown_before_styling_survives_an_interface_run(monkeypatch):
    m, stub, _frames, _result = _interface_with_cell(monkeypatch)
    assert "1ubq" in stub.cell
    m.style_lattice("1ubq")
    m.style_lattice("1ubq", mode="interface")
    assert "1ubq" in stub.cell
    m.style_reset(quiet="1")
    assert "1ubq" in stub.cell


def test_name_chooses_the_base(monkeypatch):
    m, _stub = lattice_stub(monkeypatch)
    result = m.style_lattice("1ubq", name="fig")
    assert result["group"] == "fig_mates"
    assert sorted(result["mates"]) == ["fig_m01000000", "fig_m0200-1-1"]


def test_rerun_after_turning_replaces_mates(monkeypatch):
    m, stub = lattice_stub(monkeypatch)
    m.style_lattice("1ubq")
    m.style_lattice("1ubq")
    assert [n for n in stub.objects if n.startswith(("_hp_st_tmp_", "_hp_st_bak_"))] == []
    assert sorted(n for n in stub.objects if n.startswith("1ubq_m")) == [
        "1ubq_m01000000",
        "1ubq_m0200-1-1",
        "1ubq_mates",
    ]


def test_reset_restores_enabled_and_cell(monkeypatch):
    m, stub = lattice_stub(monkeypatch)
    asu_before = [(a["color"], a["reps"]) for a in stub.atoms if a["model"] == "1ubq"]
    m.style_lattice("1ubq")
    m.style_reset(quiet="1")
    assert "1ubq" in stub.enabled
    assert "1ubq" not in stub.cell
    assert [(a["color"], a["reps"]) for a in stub.atoms if a["model"] == "1ubq"] == asu_before
    assert not any(n.startswith("1ubq_m") for n in stub.objects)
    assert "ray_trace_disco_factor" not in stub.settings


def test_h_add_on_a_mate_keeps_it_owned(monkeypatch):
    m, stub = lattice_stub(monkeypatch)
    m.style_lattice("1ubq")
    stub.add_atoms("1ubq_m01000000", 2)  # new atoms carry no p.hp_st_owner
    assert m.is_owned(stub, m.read_record(stub), "1ubq_m01000000")
    m.style_reset(quiet="1")
    assert not any(n.startswith("1ubq_m") for n in stub.objects)


def test_a_disabled_asu_is_enabled_and_restored(monkeypatch):
    m, stub = lattice_stub(monkeypatch)
    stub.enabled.discard("1ubq")
    m.style_lattice("1ubq")
    assert "1ubq" in stub.enabled
    m.style_clear("1ubq", quiet="1")
    assert "1ubq" not in stub.enabled


def _interface(monkeypatch, **kwargs):
    m, stub, frames = _interface_setup(monkeypatch)
    return m, stub, frames, m.style_lattice("1ubq", mode="interface", **kwargs)


def _interface_setup(monkeypatch):
    m, stub = lattice_stub(monkeypatch)
    # The second mate lies against the ASU; the first is far away.
    original = stub.symexp

    def place(prefix, obj, selection, cutoff, *args, **kw):
        original(prefix, obj, selection, cutoff, *args, **kw)
        for a in stub.atoms:
            if a["model"] == f"{prefix}0200-1-1":
                a["coord"] = (3.0 + 2.0 * a["index"], 0.0, 0.0)

    stub.symexp = place
    frames = []
    monkeypatch.setattr(m, "style_frame", lambda *a, **k: frames.append(a))
    return m, stub, frames


def _interface_with_cell(monkeypatch):
    m, stub, frames, result = _interface(monkeypatch)
    # ``_interface`` has already run; start over with the cell shown before any styling.
    m.style_reset(quiet="1")
    stub.cell.add("1ubq")
    return m, stub, frames, result


def test_interface_picks_the_mate_with_most_contacts(monkeypatch, capsys):
    _m, stub, frames, result = _interface(monkeypatch)
    assert result["mate"] == "1ubq_m0200-1-1"
    assert result["hidden"] == ["1ubq_m01000000"]
    assert "1ubq_m01000000" not in stub.enabled
    assert "1ubq_m0200-1-1" in stub.enabled
    assert stub.objects["1ubq_iface_asu"] == "selection"
    assert stub.objects["1ubq_iface_mate"] == "selection"
    assert frames[0][0] == "1ubq_iface_asu or 1ubq_iface_mate"
    assert (
        "style_lattice: next, set formal charges if they are not set (the using-pymol alter lines on "
        "polymer.protein reach the mates too), then run: interactions 1ubq_iface_asu, 1ubq_iface_mate"
    ) in capsys.readouterr().out
    assert not any(c[0] == "interactions" for c in stub.calls)


def _mates_against_the_asu(monkeypatch, water_mate_polymer):
    """The first mate lies against both ASU atoms, the second against one polymer atom."""
    m, stub = lattice_stub(monkeypatch)
    original = stub.symexp

    def place(prefix, obj, selection, cutoff, *args, **kw):
        original(prefix, obj, selection, cutoff, *args, **kw)
        for a in stub.atoms:
            if a["model"] == f"{prefix}01000000":
                a["coord"] = (a["coord"][0] - 100.0, 1.0, 0.0)
                a["polymer"] = water_mate_polymer
            elif a["model"] == f"{prefix}0200-1-1":
                a["coord"] = (1.0 if a["index"] == 1 else 100.0, 0.0, 0.0)

    stub.symexp = place
    monkeypatch.setattr(m, "style_frame", lambda *a, **k: None)
    return m


def test_interface_default_mate_counts_polymer_atoms_only(monkeypatch):
    m = _mates_against_the_asu(monkeypatch, water_mate_polymer=False)
    # The first mate has more atoms in reach, but they are waters.
    assert m.style_lattice("1ubq", mode="interface")["mate"] == "1ubq_m0200-1-1"


def test_interface_default_mate_counts_all_atoms_of_a_polymer_mate(monkeypatch):
    m = _mates_against_the_asu(monkeypatch, water_mate_polymer=True)
    assert m.style_lattice("1ubq", mode="interface")["mate"] == "1ubq_m01000000"


def test_interface_refuses_when_no_mate_has_polymer_in_reach(monkeypatch):
    m, stub = lattice_stub(monkeypatch)
    original = stub.symexp

    def place(prefix, obj, selection, cutoff, *args, **kw):
        original(prefix, obj, selection, cutoff, *args, **kw)
        for a in stub.atoms:
            if a["model"].startswith(prefix):
                a["coord"] = (1.0, 0.0, 0.0)
                a["polymer"] = False

    stub.symexp = place
    with pytest.raises(m.CmdException, match=r"^no mate has polymer atoms within 4 A of 1ubq$"):
        m.style_lattice("1ubq", mode="interface")


def test_interface_colours_contact_carbons(monkeypatch):
    _m, stub, _frames, _result = _interface(monkeypatch)
    colour_calls = [(c[1][0], c[1][1]) for c in stub.calls if c[0] == "color"]
    assert ("hp_st_iface_asu", "(1ubq_iface_asu) and elem C") in colour_calls
    assert ("hp_st_iface_mate", "(1ubq_iface_mate) and elem C") in colour_calls


def test_interface_mate_can_be_named(monkeypatch):
    _m, _stub, _frames, result = _interface(monkeypatch, mate="1ubq_m01000000")
    assert result["mate"] == "1ubq_m01000000"
    assert result["hidden"] == ["1ubq_m0200-1-1"]


def test_interface_rerun_replaces_the_selections(monkeypatch):
    m, stub, _frames, _result = _interface(monkeypatch)
    m.style_lattice("1ubq", mode="interface")
    assert [n for n in stub.objects if n.startswith(("_hp_st_tmp_", "_hp_st_bak_"))] == []
    assert sorted(n for n in stub.objects if n.startswith("1ubq_iface")) == ["1ubq_iface_asu", "1ubq_iface_mate"]


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"mode": "wireframe"}, "mode"),
        ({"cutoff": "-1"}, "cutoff"),
        ({"cell": "2"}, "cell"),
        ({"mate": "1ubq_m01000000"}, "mate applies only"),
        ({"mode": "interface", "mate": "1ubq_m09000000"}, "no such mate"),
    ],
)
def test_refusals_change_nothing(monkeypatch, kwargs, message):
    m, stub = lattice_stub(monkeypatch)
    before = _snapshot(stub)
    with pytest.raises(m.CmdException, match=message):
        m.style_lattice("1ubq", **kwargs)
    assert _snapshot(stub) == before
    assert m.read_record(stub)["owned"] == {}


def test_an_object_without_symmetry_is_refused(monkeypatch):
    m, stub = lattice_stub(monkeypatch, symmetry=False)
    before = _snapshot(stub)
    with pytest.raises(m.CmdException, match="symmetry"):
        m.style_lattice("1ubq")
    assert _snapshot(stub) == before
    assert not any(c[0] == "symexp" for c in stub.calls)


def test_a_missing_object_is_refused(monkeypatch):
    m, stub = lattice_stub(monkeypatch)
    before = _snapshot(stub)
    with pytest.raises(m.CmdException, match="not a molecule"):
        m.style_lattice("nope")
    assert _snapshot(stub) == before


def test_a_foreign_group_name_is_refused(monkeypatch):
    m, stub = lattice_stub(monkeypatch)
    stub.objects["1ubq_mates"] = "object:group"
    before = _snapshot(stub)
    with pytest.raises(m.CmdException, match="was not created by styling"):
        m.style_lattice("1ubq")
    assert _snapshot(stub) == before


def test_a_failure_after_symexp_rolls_everything_back(monkeypatch):
    m, stub = lattice_stub(monkeypatch)
    before = _snapshot(stub)
    stub.fail = {"disable": 1}
    stub.view = list(IDENTITY_VIEW)
    original = stub.symexp

    def far(prefix, obj, selection, cutoff, *args, **kwargs):
        original(prefix, obj, selection, cutoff, *args, **kwargs)
        for a in stub.atoms:
            if a["model"] == f"{prefix}01000000":
                a["coord"] = (0.0, 0.0, 20.0)

    stub.symexp = far
    with pytest.raises(m.CmdException, match="injected disable"):
        m.style_lattice("1ubq")
    assert _snapshot(stub) == before


def _mates_of(stub, base):
    return sorted(n for n in stub.objects if n.startswith(f"{base}_m"))


def test_two_names_keep_two_lattices(monkeypatch):
    m, stub = lattice_stub(monkeypatch)
    m.style_lattice("1ubq")
    m.style_lattice("1ubq", name="alt")
    assert {"1ubq_mates", "alt_mates"} <= set(stub.objects)
    assert len(_mates_of(stub, "1ubq")) == 3
    assert len(_mates_of(stub, "alt")) == 3
    owned = m.read_record(stub)["owned"]
    assert owned["1ubq_mates"]["command"] == "style_lattice"
    assert owned["alt_mates"]["command"] == "style_lattice@alt"


def test_rerun_under_one_name_replaces_only_its_mates(monkeypatch):
    m, stub, _frames, _result = _interface(monkeypatch, name="alt")
    m.style_lattice("1ubq")
    plain = _mates_of(stub, "1ubq")
    alt_mates = _mates_of(stub, "alt")
    m.style_lattice("1ubq", mode="interface", name="alt")
    assert _mates_of(stub, "1ubq") == plain
    assert _mates_of(stub, "alt") == alt_mates
    assert {"alt_iface_asu", "alt_iface_mate"} <= set(stub.objects)
    assert [n for n in stub.objects if n.startswith("_hp_st_")] == []


def test_upgraded_named_lattice_reruns_by_name(monkeypatch):
    m, stub = lattice_stub(monkeypatch)
    m.style_lattice("1ubq")
    m.style_lattice("1ubq", name="fig")
    stored = stub._pymol.session.hp_styling
    stored["version"] = 1
    for entry in stored["owned"].values():
        entry["command"] = "style_lattice"
    plain = _mates_of(stub, "1ubq")
    m.style_lattice("1ubq", name="fig")
    owned = m.read_record(stub)["owned"]
    assert owned["fig_mates"]["command"] == "style_lattice@fig"
    assert owned["1ubq_mates"]["command"] == "style_lattice"
    assert _mates_of(stub, "1ubq") == plain
    assert len(_mates_of(stub, "fig")) == 3
    assert [n for n in stub.objects if n.startswith("_hp_st_")] == []


def test_interface_then_cutaway_rerun(monkeypatch):
    m, stub, _frames, _result = _interface(monkeypatch)
    assert {"1ubq_iface_asu", "1ubq_iface_mate"} <= set(stub.objects)
    assert "1ubq" not in stub.cell
    m.style_lattice("1ubq", mode="cutaway_cartoon")
    assert not {"1ubq_iface_asu", "1ubq_iface_mate"} & set(stub.objects)
    assert set(_mates_of(stub, "1ubq")) == {"1ubq_m01000000", "1ubq_m0200-1-1", "1ubq_mates"}
    assert "1ubq" in stub.cell
    assert set(m.read_record(stub)["owned"]) == {"1ubq_mates", "1ubq_m01000000", "1ubq_m0200-1-1"}


def _failing_cutaway(monkeypatch, *, enabled=True, cell=False):
    """A lattice stub whose cutaway fails at the first ``disable``, after the styling has been applied."""
    m, stub = lattice_stub(monkeypatch)
    if not enabled:
        stub.enabled.discard("1ubq")
    if cell:
        stub.cell.add("1ubq")
    original = stub.symexp

    def far(prefix, obj, selection, cutoff, *args, **kwargs):
        original(prefix, obj, selection, cutoff, *args, **kwargs)
        for a in stub.atoms:
            if a["model"] == f"{prefix}01000000":
                a["coord"] = (0.0, 0.0, 20.0)

    stub.symexp = far
    stub.fail = {"disable": 1}
    mid = []
    disable = stub.disable

    def spy(*args, **kwargs):
        # A deep copy: the snapshot shares the per-object setting dicts that the rollback empties.
        mid.append(copy.deepcopy(_snapshot(stub)))
        return disable(*args, **kwargs)

    stub.disable = spy
    return m, stub, mid


def test_rollback_restores_a_disabled_asu(monkeypatch):
    m, stub, mid = _failing_cutaway(monkeypatch, enabled=False)
    before = _snapshot(stub)
    with pytest.raises(m.CmdException, match="injected disable"):
        m.style_lattice("1ubq")
    # The command had enabled the ASU by the time it failed, so the restore is real.
    assert "1ubq" in mid[0][1]
    assert "1ubq" not in stub.enabled
    assert _snapshot(stub) == before


def test_rollback_restores_a_shown_cell(monkeypatch):
    m, stub, mid = _failing_cutaway(monkeypatch, cell=True)
    before = _snapshot(stub)
    owned_before = dict(m.read_record(stub)["owned"])
    with pytest.raises(m.CmdException, match="injected disable"):
        m.style_lattice("1ubq")
    # The grey cell colour was already applied when the command failed.
    assert mid[0] != before
    assert mid[0][6]["1ubq"]["cell_color"] == "hp_st_gray40"
    assert "1ubq" in stub.cell
    assert m.read_record(stub)["owned"] == owned_before
    assert _snapshot(stub) == before


def test_clear_restores_the_cell(monkeypatch):
    m, stub = lattice_stub(monkeypatch)
    assert "1ubq" not in stub.cell
    m.style_lattice("1ubq")
    assert "1ubq" in stub.cell
    m.style_clear("1ubq", quiet="1")
    assert "1ubq" not in stub.cell


def test_mate_ties_go_to_the_first_name(monkeypatch):
    # The stub makes the mates in reverse name order, so a tie won by insertion order would pick the other.
    monkeypatch.setitem(globals(), "CODES", tuple(reversed(CODES)))
    m, stub = lattice_stub(monkeypatch)
    original = stub.symexp

    def place(prefix, obj, selection, cutoff, *args, **kw):
        original(prefix, obj, selection, cutoff, *args, **kw)
        for a in stub.atoms:
            if a["model"].startswith(prefix):
                a["coord"] = (1.0 if a["index"] == 1 else 100.0, 0.0, 0.0)

    stub.symexp = place
    monkeypatch.setattr(m, "style_frame", lambda *a, **k: None)
    counts = []
    count_atoms = stub.count_atoms

    def spy(selection, *args, **kwargs):
        counts.append(count_atoms(selection, *args, **kwargs))
        return counts[-1]

    stub.count_atoms = spy
    result = m.style_lattice("1ubq", mode="interface")
    assert counts[0] == counts[1] > 0
    assert result["mate"] == "1ubq_m01000000"
