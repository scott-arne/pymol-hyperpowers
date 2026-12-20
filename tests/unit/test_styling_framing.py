import math

import pytest

from support.styling import AtomProperties, StubCmd, install_stub, load_script, two_atoms

IDENTITY = [1, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0, -50, 0, 0, 0, 40, 60, 0]


def turn_view(view, axis, angle):
    """Rotate the scene about a camera axis the way the script's ``rotate_xy`` does: ``c' = M c``."""
    a = math.radians(angle)
    c, s = math.cos(a), math.sin(a)
    m = [[1, 0, 0], [0, c, -s], [0, s, c]] if axis == "x" else [[c, 0, s], [0, 1, 0], [-s, 0, c]]
    out = list(view)
    # Camera coordinates are (p - o) @ R, so rotating them by M replaces R with R @ M.T.
    for i in range(3):
        for k in range(3):
            out[3 * i + k] = sum(view[3 * i + j] * m[k][j] for j in range(3))
    return out


def rotated_view(x_deg, y_deg, origin=(1.0, 2.0, 3.0)):
    view = turn_view(IDENTITY, "x", x_deg)
    view = turn_view(view, "y", y_deg)
    view[12:15] = origin
    return view


class FramingStub(StubCmd):
    """A stub with the camera: ``coords`` maps a selection to its points; any other selection is empty."""

    def __init__(self, coords, **kwargs):
        super().__init__(**kwargs)
        self.coords = coords
        self.view = list(IDENTITY)

    def get_coords(self, selection, *args, **kwargs):
        return self._record("get_coords", (selection, *args), kwargs, lambda: self.coords.get(selection, []))

    def get_state(self, *args, **kwargs):
        return self._record("get_state", args, kwargs, lambda: self.state)

    def orient(self, selection, *args, **kwargs):
        self._record("orient", (selection, *args), kwargs)

    def turn(self, axis, angle, *args, **kwargs):
        def act():
            self.view = turn_view(self.view, axis, float(angle))

        self._record("turn", (axis, angle, *args), kwargs, act)

    def get_view(self, *args, **kwargs):
        return self._record("get_view", args, kwargs, lambda: tuple(self.view))

    def set_view(self, view, *args, **kwargs):
        self._record("set_view", (view, *args), kwargs, lambda: setattr(self, "view", list(view)))

    def get_object_list(self, selection, *args, **kwargs):
        return self._record("get_object_list", (selection, *args), kwargs, lambda: ["obj"])


def framing_stub(monkeypatch, state=1):
    focus = [(x, y, 0.0) for x in (-3.0, 0.0, 3.0) for y in (-1.0, 1.0)]
    stub = FramingStub({"lig": focus}, state=state, settings={"field_of_view": 20.0})
    install_stub(monkeypatch, stub)
    return load_script(), stub


def test_camera_round_trip():
    m = load_script()
    view = rotated_view(30, 40)
    p = (4.0, -2.0, 7.5)
    assert m.camera_to_model(view, m.to_camera(view, p)) == pytest.approx(p)


def test_to_camera_follows_pymol_convention():
    m = load_script()
    view = [0, 1, 0, 0, 0, 1, 1, 0, 0, 0, 0, -10, 1, 1, 1, 0, 0, 0]
    # c_j = sum_i (p - o)_i * view[3 i + j]: p - o = (1, 2, 3) gives (3, 1, 2).
    assert m.to_camera(view, (2, 3, 4)) == pytest.approx((3, 1, 2))


def test_covered_face_on_view_loses_to_uncovered():
    m = load_script()
    focus = [(x, y, 0.0) for x in (-2, 0, 2) for y in (-1, 0, 1)]
    blocker = [(x, y, 5.0) for x, y, _ in focus]
    assert m.covered_fraction(focus, blocker) == 1.0
    assert m.view_score(focus, blocker) < m.view_score(focus, [(x, y, -5.0) for x, y, _ in focus])


def test_end_on_view_loses_to_face_on():
    m = load_script()
    rod = [(x, 0.0, z) for x in (0.0, 1.0) for z in range(-5, 6)]
    assert m.view_score(m.rotate_xy(rod, 90, 0), []) > m.view_score(rod, [])


def test_thin_sliver_scores_below_a_compact_set():
    m = load_script()
    sliver = [(0.0, 0.0, 0.0), (0.1, 10.0, 0.0)]
    compact = [(0.0, 0.0, 0.0), (1.0, 2.0, 0.0)]
    assert m.view_score(sliver, []) == pytest.approx(1.0)
    assert m.view_score(compact, []) == pytest.approx(2.0)
    assert m.view_score(sliver, []) < m.view_score(compact, [])


def test_rotate_xy_matches_the_turn_convention():
    m = load_script()
    # Worked by hand from the right-handed turn: about y, x' = x cos + z sin and z' = -x sin + z cos;
    # about x, y' = y cos - z sin and z' = y sin + z cos.
    assert m.rotate_xy([(1, 0, 0)], 0, 90)[0] == pytest.approx((0, 0, -1), abs=1e-9)
    assert m.rotate_xy([(0, 1, 0)], 90, 0)[0] == pytest.approx((0, 0, 1), abs=1e-9)


def test_best_rotation_avoids_a_blocker():
    m = load_script()
    focus = [(x, y, 0.0) for x in (-3, 0, 3) for y in (-1, 1)]
    blocker = [(x, y, 6.0) for x in (-3, 0, 3) for y in (-1, 1)]
    x_deg, y_deg, covered = m.best_rotation(focus, blocker)
    assert covered == 0.0
    assert (x_deg, y_deg) != (0, 0)


def test_fit_distance_value():
    m = load_script()
    assert m.fit_distance(10, 5, 0, 20, 1.5, 0.06) == pytest.approx(40.22, abs=0.01)
    assert m.fit_distance(10, 5, 3, 20, 1.5, 0.06) == pytest.approx(43.22, abs=0.01)


def test_frame_reads_the_current_state(monkeypatch):
    m, stub = framing_stub(monkeypatch, state=3)
    m.style_frame("lig", quiet="1")
    reads = [kw for name, _, kw in stub.calls if name == "get_coords"]
    assert reads
    assert all(kw.get("state") == 3 for kw in reads)


def test_frame_rejects_bad_mode(monkeypatch):
    m, stub = framing_stub(monkeypatch)
    with pytest.raises(m.CmdException, match="mode"):
        m.style_frame("lig", mode="closeup")
    assert not [c for c in stub.calls if c[0] in ("orient", "turn", "set_view")]


def test_frame_rejects_bad_number_before_moving(monkeypatch):
    m, stub = framing_stub(monkeypatch)
    with pytest.raises(m.CmdException, match="buffer"):
        m.style_frame("lig", buffer="wide")
    assert not [c for c in stub.calls if c[0] in ("orient", "turn", "set_view")]


def test_frame_site_sets_distance_and_clips(monkeypatch):
    m, stub = framing_stub(monkeypatch)
    covered = m.style_frame("lig", quiet="1")
    assert covered == 0.0
    view = stub.view
    # The focus is a 6 x 2 box at depth 0 around the origin, so the clips sit 3 and 12 A around it.
    assert view[9:12] == pytest.approx((0, 0, view[11]))
    distance = -view[11]
    assert distance > 0
    assert view[15] == pytest.approx(distance - 3)
    assert view[16] == pytest.approx(distance + 12)


def test_site_front_clip_is_three_angstroms_before_the_focus(monkeypatch):
    m, stub = framing_stub(monkeypatch)
    stub.objects = {"obj": "object:molecule"}
    stub.enabled = {"obj"}
    # An enabled atom 8 A in front of the focus and inside the image does not move the plane: the
    # plane cuts it, and the cut faces show ray_interior_color.
    stub.coords["obj"] = [*stub.coords["lig"], (0.0, 0.0, 8.0)]
    m.style_frame("lig", quiet="1")
    view = stub.view
    distance = -view[11]
    assert view[15] == pytest.approx(distance - 3)
    assert view[16] == pytest.approx(distance + 12)


# The atoms of the surface copy within the carve cutoff of the carve, as style_frame selects them.
KEPT_BY_CARVE = "(obj_surf) within 7.0 of (obj_carve)"


def carved_stub(monkeypatch, *, near=8.0, carve=True):
    """``framing_stub`` plus a ``style_surface`` copy of ``obj`` whose kept atom lies ``near`` A before the focus.

    ``obj`` holds two polymer atoms of radius 1.7, at depth ``near`` and 5 A behind the focus, and the
    ligand atom ``lig`` at the focus. ``carve`` carves the surface around ``lig``.
    """
    m, stub = framing_stub(monkeypatch)
    polymer = two_atoms("obj")
    polymer[0]["coord"] = (0.0, 0.0, near)
    polymer[1]["coord"] = (0.0, 0.0, -5.0)
    ligand = {**two_atoms("obj")[0], "index": 3, "ID": 3, "coord": (0.0, 0.0, 0.0)}
    stub.atoms = [{**a, "p": AtomProperties()} for a in (*polymer, ligand)]
    stub.objects = {"obj": "object:molecule"}
    stub.selections = {
        "(obj) and polymer and not hydro": [("obj", 1), ("obj", 2)],
        "lig": [("obj", 3)],
        KEPT_BY_CARVE: [("obj_surf", 1), ("obj_surf", 2)],
    }
    m.style_surface("obj", scheme="plain", carve="lig" if carve else "", ao="0")
    return m, stub


def test_site_front_clip_clears_a_carved_surface(monkeypatch):
    m, stub = carved_stub(monkeypatch)
    m.style_frame("lig", quiet="1")
    view = stub.view
    distance = -view[11]
    # 1 A in front of the near side of the kept atom 8 A before the focus, whose radius is 1.7 A.
    assert view[15] == pytest.approx(distance - 8.0 - 1.7 - 1.0)
    assert view[16] == pytest.approx(distance + 12)


def test_site_front_clip_clears_two_named_carved_surfaces(monkeypatch):
    m, stub = carved_stub(monkeypatch, near=6.0)
    # A second carved surface of obj under name=pocket, copied after the near atom moved to 8 A.
    stub.atoms[0]["coord"] = (0.0, 0.0, 8.0)
    stub.selections["(pocket_surf) within 7.0 of (pocket_carve)"] = [("pocket_surf", 1), ("pocket_surf", 2)]
    m.style_surface("obj", scheme="plain", carve="lig", ao="0", name="pocket")
    assert {"obj_surf", "pocket_surf"} <= set(stub.objects)
    assert [s for s, _, _ in m.carved_surface(stub, "obj")] == ["obj_surf", "pocket_surf"]
    m.style_frame("lig", quiet="1")
    view = stub.view
    distance = -view[11]
    # In front of the nearer surface: its kept atom lies 8 A before the focus, with radius 1.7 A.
    assert view[15] == pytest.approx(distance - 8.0 - 1.7 - 1.0)


def test_a_surface_failing_its_check_does_not_hide_another_carved_surface(monkeypatch):
    m, stub = carved_stub(monkeypatch, near=6.0)
    stub.atoms[0]["coord"] = (0.0, 0.0, 8.0)
    stub.selections["(pocket_surf) within 7.0 of (pocket_carve)"] = [("pocket_surf", 1), ("pocket_surf", 2)]
    m.style_surface("obj", scheme="plain", carve="lig", ao="0", name="pocket")
    for atom in stub.atoms:
        if atom["model"] == "obj_surf":
            atom["p"].hp_st_owner = "users"
    assert [s for s, _, _ in m.carved_surface(stub, "obj")] == ["pocket_surf"]


def test_site_front_clip_never_moves_back_for_a_carved_surface(monkeypatch):
    m, stub = carved_stub(monkeypatch, near=-1.0)
    m.style_frame("lig", quiet="1")
    assert stub.view[15] == pytest.approx(-stub.view[11] - 3)


def test_uncarved_surface_keeps_the_three_angstrom_plane(monkeypatch):
    m, stub = carved_stub(monkeypatch, carve=False)
    m.style_frame("lig", quiet="1")
    assert stub.view[15] == pytest.approx(-stub.view[11] - 3)


def test_a_user_object_under_the_surface_name_keeps_the_three_angstrom_plane(monkeypatch):
    m, stub = carved_stub(monkeypatch)
    # The user replaced the output with an object of the same name, so it fails its ownership check.
    for atom in stub.atoms:
        if atom["model"] == "obj_surf":
            atom["p"].hp_st_owner = "users"
    assert not m.is_owned(stub, m.read_record(stub), "obj_surf")
    m.style_frame("lig", quiet="1")
    assert stub.view[15] == pytest.approx(-stub.view[11] - 3)


def test_frame_prints_the_covered_percentage(monkeypatch, capsys):
    m, _stub = framing_stub(monkeypatch)
    m.style_frame("lig")
    assert "of the focus covered" in capsys.readouterr().out


def test_fit_centres_and_sets_clips(monkeypatch):
    m, stub = framing_stub(monkeypatch)
    stub.coords["lig"] = [(x + 10.0, y, z) for x, y, z in stub.coords["lig"]]
    m.style_fit("lig", width="900", height="600")
    view = stub.view
    assert view[12:15] == pytest.approx((10.0, 0.0, 0.0))
    assert view[9:11] == pytest.approx((0, 0))
    # Half-width 3 against half-height 1 at aspect 1.5: the width limits, 3 / 1.5 = 2.
    expected = m.fit_distance(3, 1, 0, 20.0, 1.5, 0.06)
    assert -view[11] == pytest.approx(expected)
    assert view[15] == pytest.approx(expected - 0 - 5)
    assert view[16] == pytest.approx(expected - 0 + 5)


@pytest.mark.parametrize(
    "points", [[(0.0, 0.0, 0.0)], [(0.0, 0.0, 0.0), (0.0, 0.0, -8.0)]], ids=["one-atom", "on-axis"]
)
def test_fit_keeps_zero_area_selections_between_the_clips(monkeypatch, points):
    m, stub = framing_stub(monkeypatch)
    stub.coords["pt"] = points
    m.style_fit("pt")
    view = stub.view
    for p in points:
        away = -view[11] - m.to_camera(view, p)[2]
        assert view[15] < away < view[16]


def test_fit_accepts_a_margin_below_one(monkeypatch):
    m, stub = framing_stub(monkeypatch)
    m.style_fit("lig", margin="0.95")
    assert -stub.view[11] > 0


def test_fit_rejects_a_margin_of_one(monkeypatch):
    m, stub = framing_stub(monkeypatch)
    with pytest.raises(m.CmdException, match="margin"):
        m.style_fit("lig", margin="1.0")
    assert not [c for c in stub.calls if c[0] == "set_view"]


def test_overview_fits_every_focus_object(monkeypatch):
    m, stub = framing_stub(monkeypatch)
    near = stub.coords["lig"]
    far = [(x + 60.0, y, z) for x, y, z in near]
    stub.coords["both"] = near + far
    stub.coords["byobj (both)"] = near + far
    stub.coords["obj"] = near
    m.style_frame("both", mode="overview", quiet="1")
    wide = -stub.view[11]
    stub.coords["byobj (both)"] = near
    m.style_frame("both", mode="overview", quiet="1")
    assert wide > -stub.view[11]
