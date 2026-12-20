import contextlib
import math
import time
from pathlib import Path

import pytest

from support.styling import StubCmd, install_stub, load_script

DEFAULT_SETTINGS = {"ray_trace_gain": 0.06, "cartoon_sampling": -1, "surface_quality": 0, "cartoon_loop_radius": 0.2}
# A view whose camera sits 40 angstroms from the origin of rotation.
CAMERA_VIEW = [1, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0, -40, 0, 0, 0, 30, 60, 0]


class RenderStub(StubCmd):
    """A stub that can ray-trace: ``png`` writes a small file after a delay and notes the gain it saw."""

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.view = list(CAMERA_VIEW)
        self.gain_at_png = []

    def get(self, name, *args, **kwargs):
        # The field of view is not one of the settings a test compares afterwards.
        if name == "field_of_view" and name not in self.settings:
            return 20.0
        return super().get(name, *args, **kwargs)

    def get_viewport(self, *args, **kwargs):
        return self._record("get_viewport", args, kwargs, lambda: (900, 600))

    def get_view(self, *args, **kwargs):
        return self._record("get_view", args, kwargs, lambda: tuple(self.view))

    def set_view(self, view, *args, **kwargs):
        self._record("set_view", (view, *args), kwargs, lambda: setattr(self, "view", list(view)))

    def origin(self, selection, *args, **kwargs):
        self._record("origin", (selection, *args), kwargs)

    def turn(self, axis, angle, *args, **kwargs):
        # Any change to the view shows whether it was restored.
        self._record("turn", (axis, angle, *args), kwargs, lambda: self.view.__setitem__(0, self.view[0] + 0.01))

    def png(self, filename, *args, **kwargs):
        def act():
            self.gain_at_png.append(self.settings.get("ray_trace_gain"))
            time.sleep(0.1)
            Path(filename).write_bytes(b"png")

        self._record("png", (filename, *args), kwargs, act)


def render_stub(monkeypatch, **tables):
    stub = RenderStub(**tables)
    install_stub(monkeypatch, stub)
    return load_script(), stub


def test_outline_gain_passes_the_measured_points_and_clamps():
    m = load_script()
    assert m.outline_gain(0.03) == pytest.approx(0.1184, abs=1e-4)
    assert m.outline_gain(0.17) == pytest.approx(0.0397, abs=1e-4)
    assert m.outline_gain(0.005) == 0.15
    assert m.outline_gain(1.0) == 0.03
    assert m.outline_gain(0.0) == 0.15


def test_loop_radius_floor_and_cap():
    m = load_script()
    assert m.loop_radius(0.03, 0.2) == 0.2
    assert m.loop_radius(0.213, 0.2) == pytest.approx(0.3408)
    assert m.loop_radius(1.0, 0.2) == 0.5
    assert m.loop_radius(0.213, 0.6) == 0.6


def test_image_scale():
    assert load_script().image_scale(40.222, 20, 640) == pytest.approx(0.02216, abs=1e-5)


@pytest.mark.parametrize(
    ("args", "expected"),
    [
        (("", "", "", 300, 1.5), (999, 666)),
        (("acs_toc", "", "", 300, 1.5), (975, 525)),
        (("nature1", "", "", 300, 1.0), (1051, 1051)),
        (("cell_ga", "", "", 300, 1.5), (1200, 1200)),
        (("", "7in", "", 300, 2.0), (2100, 1050)),
        (("", "800", "", 300, 1.5), (800, 533)),
        (("", "89mm", "40mm", 300, 1.5), (1051, 472)),
        (("", "", "600", 300, 1.5), (900, 600)),
    ],
)
def test_render_size(args, expected):
    assert load_script().render_size(*args) == expected


def test_render_size_rejects_bad_input():
    m = load_script()
    with pytest.raises(m.CmdException, match="size"):
        m.render_size("poster", "", "", 300, 1.5)
    with pytest.raises(m.CmdException, match="width"):
        m.render_size("", "wide", "", 300, 1.5)
    with pytest.raises(m.CmdException, match="size"):
        m.render_size("acs1", "800", "", 300, 1.5)


def test_short_segments():
    m = load_script()
    residues = [(str(i), s) for i, s in enumerate("LHHHLSSSSLHHHHHL")]
    assert m.short_segments(residues, 4) == ["1", "2", "3"]


def test_blur_offsets():
    m = load_script()
    offsets = m.blur_offsets(24, 2.5)
    assert len(offsets) == 24
    assert offsets[0] == (0.0, 0.0)
    assert math.hypot(*offsets[-1]) == pytest.approx(1.25)


def test_average_rgba_refuses_no_frames():
    with pytest.raises(ValueError, match="average_rgba needs at least one frame"):
        load_script().average_rgba(None, iter(()))


def test_render_restores_settings_and_never_loads(monkeypatch, tmp_path):
    m, stub = render_stub(monkeypatch, settings=dict(DEFAULT_SETTINGS))
    result = m.style_render(str(tmp_path / "f.png"), width="600", height="400")
    assert result == (600, 400)
    assert stub.settings == DEFAULT_SETTINGS
    assert any(n == "png" and kw["ray"] == 1 and kw["width"] == 600 for n, _, kw in stub.calls)
    assert not any(n == "load" for n, _, _ in stub.calls)
    assert (tmp_path / "f.png").exists()


def test_render_changes_quality_settings_only_for_the_render(monkeypatch, tmp_path):
    m, stub = render_stub(monkeypatch, settings=dict(DEFAULT_SETTINGS))
    seen = {}
    original = stub.png

    def png(filename, *args, **kwargs):
        seen.update({k: stub.settings.get(k) for k in ("cartoon_sampling", "surface_quality", "ray_opaque_background")})
        original(filename, *args, **kwargs)

    stub.png = png
    m.style_render(str(tmp_path / "f.png"), width="600", height="400", transparent="1")
    assert seen == {"cartoon_sampling": 14, "surface_quality": 1, "ray_opaque_background": 0}
    assert "ray_opaque_background" not in stub.settings


def test_auto_outline_follows_the_image_scale(monkeypatch, tmp_path):
    m, stub = render_stub(monkeypatch, settings=dict(DEFAULT_SETTINGS))
    m.style_render(str(tmp_path / "f.png"), width="640", height="640")
    expected = m.outline_gain(m.image_scale(40.0, 20.0, 640))
    assert stub.gain_at_png == [pytest.approx(expected)]
    assert stub.settings["ray_trace_gain"] == 0.06


def test_numeric_outline_is_used_for_the_render(monkeypatch, tmp_path):
    m, stub = render_stub(monkeypatch, settings=dict(DEFAULT_SETTINGS))
    m.style_render(str(tmp_path / "f.png"), width="600", height="400", outline="0.09")
    assert stub.gain_at_png == [0.09]
    assert stub.settings["ray_trace_gain"] == 0.06
    for bad in ("thick", "1.5", "-0.1"):
        with pytest.raises(m.CmdException, match="outline must be auto or a number"):
            m.style_render(str(tmp_path / "f.png"), outline=bad)
    assert stub.gain_at_png == [0.09]


@pytest.mark.parametrize("preset", ["goodsell", "toon"])
def test_goodsell_keeps_its_gain_under_auto(monkeypatch, tmp_path, preset):
    m, stub = render_stub(monkeypatch, settings={**DEFAULT_SETTINGS, "ray_trace_gain": 0.1})
    record = m.read_record(stub)
    record["preset"] = preset
    m.write_record(stub, record)
    m.style_render(str(tmp_path / "f.png"), width="600", height="400")
    assert stub.gain_at_png == [0.1]
    assert stub.settings["ray_trace_gain"] == 0.1
    assert not any(n == "set" and a[0] == "ray_trace_gain" for n, a, _ in stub.calls)


def test_render_restores_settings_when_the_render_fails(monkeypatch, tmp_path):
    m, stub = render_stub(monkeypatch, settings=dict(DEFAULT_SETTINGS), fail={"png": 1})
    with pytest.raises(m.CmdException, match="injected png"):
        m.style_render(str(tmp_path / "f.png"), width="600", height="400")
    assert stub.settings == DEFAULT_SETTINGS


def test_render_restores_loop_radius(monkeypatch, tmp_path):
    m, stub = render_stub(monkeypatch, settings=dict(DEFAULT_SETTINGS))
    # A distant camera gives a coarse scale, so the render thickens the loops.
    stub.view[11] = -400.0
    seen = []
    original = stub.png

    def png(filename, *args, **kwargs):
        seen.append(stub.settings.get("cartoon_loop_radius"))
        original(filename, *args, **kwargs)

    stub.png = png
    m.style_render(str(tmp_path / "f.png"), width="600", height="400", outline="0")
    expected = m.loop_radius(m.image_scale(400.0, 20.0, 400), 0.2)
    assert seen == [pytest.approx(expected)]
    assert expected > 0.2
    assert stub.settings == DEFAULT_SETTINGS

    stub.fail = {"png": 2}
    with pytest.raises(m.CmdException, match="injected png"):
        m.style_render(str(tmp_path / "g.png"), width="600", height="400")
    assert len(seen) == 2
    assert seen[1] == pytest.approx(expected)
    assert stub.settings == DEFAULT_SETTINGS


def test_blur_budget_and_restore(monkeypatch, tmp_path):
    m, stub = render_stub(monkeypatch)
    view = list(stub.view)
    with pytest.raises(m.CmdException, match="exceeds budget=1"):
        m.style_blur(str(tmp_path / "b.png"), budget="1", preview="1")
    assert stub.view == view
    assert list(tmp_path.iterdir()) == []
    assert sum(1 for n, _, _ in stub.calls if n == "png") == 1
    with pytest.raises(m.CmdException, match="samples"):
        m.style_blur(str(tmp_path / "b.png"), samples="1")


def test_blur_turns_about_the_focus_origin_in_every_frame(monkeypatch, tmp_path):
    m, stub = render_stub(monkeypatch)
    focus_origin = [5.0, 6.0, 7.0]
    stub.origin = lambda selection, *a, **k: stub.view.__setitem__(slice(12, 15), focus_origin)
    origins = []
    original_png = stub.png

    def png(filename, *args, **kwargs):
        origins.append(stub.view[12:15])
        original_png(filename, *args, **kwargs)

    stub.png = png
    view = list(stub.view)
    # The stub frames are not real images, so averaging fails after the frame loop under test.
    with contextlib.suppress(Exception):
        m.style_blur(str(tmp_path / "b.png"), budget="1000", preview="1", samples="4", focus="all")
    assert origins == [focus_origin] * 4
    assert stub.view == view


def test_blur_frames_are_removed_when_a_frame_fails(monkeypatch, tmp_path):
    m, stub = render_stub(monkeypatch, fail={"png": 2})
    frames = []
    original = stub.png

    def png(filename, *args, **kwargs):
        frames.append(filename)
        original(filename, *args, **kwargs)

    stub.png = png
    view = list(stub.view)
    with pytest.raises(m.CmdException, match="injected png"):
        m.style_blur(str(tmp_path / "b.png"), budget="1000", preview="1", focus="all")
    assert stub.view == view
    assert len(frames) == 2
    assert not Path(frames[0]).parent.exists()
    assert any(n == "origin" for n, _, _ in stub.calls)


def _tidy_stub(monkeypatch, **kwargs):
    codes = "LHHHLSSSSL"
    atoms = []
    for i, code in enumerate(codes):
        for j, name in enumerate(("CA", "C")):
            atoms.append(
                {
                    "model": "obj",
                    "index": 2 * i + j + 1,
                    "ID": 2 * i + j + 1,
                    "elem": "C",
                    "name": name,
                    "resn": "ALA",
                    "resi": str(i + 1),
                    "chain": "A",
                    "segi": "",
                    "color": 3,
                    "vdw": 1.7,
                    "ss": code,
                    "reps": 33,
                    "coord": (float(i), 0.0, 0.0),
                }
            )
    ca = "(all) and polymer and name CA"
    stub = StubCmd(
        atoms=atoms,
        objects={"obj": "object:molecule"},
        selections={
            ca: [("obj", a["index"]) for a in atoms if a["name"] == "CA"],
            f"byres ({ca})": [("obj", a["index"]) for a in atoms],
            "nothing": [],
        },
        **kwargs,
    )
    install_stub(monkeypatch, stub)
    return load_script(), stub, atoms


def test_tidy_ss_flattens_short_runs_and_rebuilds(monkeypatch):
    m, stub, atoms = _tidy_stub(monkeypatch)
    assert m.style_tidy_ss("all") == 3
    assert "".join(a["ss"] for a in atoms if a["name"] == "CA") == "LLLLLSSSSL"
    assert "".join(a["ss"] for a in atoms if a["name"] == "C") == "LLLLLSSSSL"
    assert any(n == "rebuild" for n, _, _ in stub.calls)
    assert m.style_tidy_ss("all", "2") == 0
    with pytest.raises(m.CmdException, match="min_len"):
        m.style_tidy_ss("all", "few")


def test_tidy_ss_rolls_back_when_the_rebuild_fails(monkeypatch):
    m, stub, atoms = _tidy_stub(monkeypatch, fail={"rebuild": 1})
    record = m.read_record(stub)
    with pytest.raises(m.CmdException, match="injected rebuild"):
        m.style_tidy_ss("all")
    assert "".join(a["ss"] for a in atoms) == "LL" + "HH" * 3 + "LL" + "SS" * 4 + "LL"
    assert m.read_record(stub) == record


def test_tidy_ss_rejects_an_empty_selection(monkeypatch):
    m, _stub, _atoms = _tidy_stub(monkeypatch)
    with pytest.raises(m.CmdException, match="nothing"):
        m.style_tidy_ss("nothing")


def test_tidy_ss_requires_a_whole_number_min_len(monkeypatch):
    m, _stub, _atoms = _tidy_stub(monkeypatch)
    with pytest.raises(m.CmdException, match="min_len"):
        m.style_tidy_ss("all", min_len="2.9")


@pytest.mark.parametrize("text", ["inf", "-inf", "nan", "Infinity"])
def test_non_finite_numbers_are_rejected(text):
    m = load_script()
    with pytest.raises(m.CmdException, match="width"):
        m.parse_number(text, "width")


def test_pixel_sizes_and_samples_must_be_whole_numbers(monkeypatch, tmp_path):
    m, _stub = render_stub(monkeypatch)
    with pytest.raises(m.CmdException, match="width"):
        m.render_size("", "800.5", "", 300, 1.5)
    with pytest.raises(m.CmdException, match="height"):
        m.render_size("", "", "600.5px", 300, 1.5)
    assert m.render_size("", "2.5in", "", 300, 1.5) == (750, 500)
    with pytest.raises(m.CmdException, match="width"):
        m.style_render(str(tmp_path / "f.png"), width="inf")
    out = str(tmp_path / "b.png")
    with pytest.raises(m.CmdException, match="samples"):
        m.style_blur(out, samples="2.5")
    with pytest.raises(m.CmdException, match="samples"):
        m.style_blur(out, samples="inf")
    with pytest.raises(m.CmdException, match="width"):
        m.style_blur(out, width="800.5")
    with pytest.raises(m.CmdException, match="height"):
        m.style_blur(out, height="inf")
