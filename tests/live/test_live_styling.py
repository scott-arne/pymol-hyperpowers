"""Live tests of the styling commands: the script runs inside a real headless PyMOL."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

# pytest and mypy find support/ through tests/ on their paths (pythonpath and mypy_path in pyproject.toml).
from support.pymol_script import RESULT_MARK, probe_script

pytestmark = pytest.mark.live

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "tests" / "data"
SCRIPT = ROOT / "skills" / "styling-core" / "scripts" / "pymol_styling.py"
INTERACTIONS = ROOT / "skills" / "highlighting-interactions" / "scripts" / "pymol_interactions.py"
HSG = DATA / "1hsg.cif"
M17 = DATA / "1m17.cif.gz"
T35 = DATA / "5t35.cif.gz"

# Shared setup for every probe script. ``prep`` builds the using-pymol scene (skills/using-pymol/SKILL.md,
# The display recipe) with the ligand residue name as a parameter, and shows the waters so that
# hiding them is visible. Results go back through RESULT_MARK as JSON. ``OUT`` is the probe's
# temporary directory, which run_pymol passes as TMPDIR.
PRELUDE = f"""
import json, os
from pymol import cmd

OUT = os.environ["TMPDIR"]
HSG = {str(HSG)!r}
M17 = {str(M17)!r}
T35 = {str(T35)!r}
cmd.run({str(SCRIPT)!r})
cmd.run({str(INTERACTIONS)!r})
style_reset = cmd.keyword["style_reset"][0]
style_clear = cmd.keyword["style_clear"][0]
style_frame = cmd.keyword["style_frame"][0]
style_fit = cmd.keyword["style_fit"][0]
style_render = cmd.keyword["style_render"][0]
style_blur = cmd.keyword["style_blur"][0]
style_scene = cmd.keyword["style_scene"][0]
style_chains = cmd.keyword["style_chains"][0]
style_ligand = cmd.keyword["style_ligand"][0]
style_complex = cmd.keyword["style_complex"][0]
interactions = cmd.keyword["interactions"][0]
interactions_clear = cmd.keyword["interactions_clear"][0]
G = style_reset.__globals__


def prep(lig_resn):
    cmd.set("valence", 1)
    cmd.remove("hydro")
    cmd.alter("polymer.protein and ((resn ASP and name OD2) or (resn GLU and name OE2))", "formal_charge=-1")
    cmd.alter("polymer.protein and ((resn LYS and name NZ) or (resn ARG and name NH2))", "formal_charge=1")
    cmd.h_add("polymer.protein and elem N+O+S")
    cmd.h_add(f"resn {{lig_resn}} and elem N+O+S")
    cmd.hide("everything")
    cmd.select("lig", f"resn {{lig_resn}}")
    cmd.select("site", "byres (polymer.protein within 4 of lig)")
    cmd.set("cartoon_side_chain_helper", 1)
    cmd.show("cartoon")
    cmd.show("sticks", "(site or lig) and not (hydro and nbr. elem C)")
    cmd.show("nb_spheres", "resn HOH")


def atoms(selection="all"):
    # Per atom, keyed model:index: colour, representation mask, vdw, ss and the effective side-chain helper.
    rows = {{}}
    cmd.iterate(
        selection,
        "rows[f'{{model}}:{{index}}'] = [color, reps, round(vdw, 3), ss, bool(s.cartoon_side_chain_helper)]",
        space={{"rows": rows}},
    )
    return rows


def flat():
    # Flat shading and no outlines: every pixel of a surface shows its colour exactly.
    for name, value in (("ray_trace_mode", 0), ("ambient", 1.0), ("direct", 0.0), ("specular", 0.0),
                        ("reflect", 0.0), ("depth_cue", 0), ("antialias", 0), ("ray_shadows", 0)):
        cmd.set(name, value)


def spy_render():
    # The outline gain and loop radius in effect at each cmd.png call, as style_render sets them
    # for the render only.
    seen = []
    original = cmd.png

    def png(*args, **kwargs):
        seen.append({{k: float(cmd.get(k)) for k in ("ray_trace_gain", "cartoon_loop_radius")}})
        return original(*args, **kwargs)

    cmd.png = png
    return seen, original


def emit(value):
    print({RESULT_MARK!r} + json.dumps(value))
"""


def probe(tmp_path: Path, body: str, timeout: float = 120) -> Any:
    """Run ``body`` after the prelude and return the JSON it passed to ``emit``."""
    return probe_script(PRELUDE + body, tmp_path, timeout)


# --- Global settings and the session record -------------------------------------------------------

BODY_RESET = """
cmd.load(HSG, "hsg")
cmd.space("cmyk")
cmd.bg_color("grey50")
cmd.set("ambient", 0.3)
keys = [*G["PRESETS"]["publication"], "orthoscopic", "field_of_view"]


def read():
    values = {}
    for key in keys:
        if key == "space":
            values[key] = G["_colour_space"](cmd)
        elif key == "bg_color":
            values[key] = cmd.get("bg_rgb")
        else:
            values[key] = cmd.get(key)
    return values


before = read()
style_scene("goodsell", "1", "40", quiet="1")
during = read()
style_reset(quiet="1")
emit({"before": before, "during": during, "after": read()})
"""


def test_reset_restores_globals_including_space_and_background(tmp_path: Path) -> None:
    r = probe(tmp_path, BODY_RESET)
    assert r["after"] == r["before"]
    # The preset changed them, so the reset had something to restore.
    assert r["during"]["space"] == "rgb"
    assert r["before"]["space"] == "cmyk"
    assert r["during"]["bg_color"] != r["before"]["bg_color"]


BODY_PSE = """
cmd.load(HSG, "hsg")
cmd.set("ambient", 0.3)
ambient_before = cmd.get("ambient")
style_scene(quiet="1")
path = os.path.join(OUT, "styled.pse")
cmd.save(path)
cmd.reinitialize()
cmd.load(path)
loaded = cmd.get("ambient")
style_reset(quiet="1")
emit({"ambient_before": ambient_before, "loaded": loaded, "ambient": cmd.get("ambient")})
"""


def test_record_survives_pse_round_trip(tmp_path: Path) -> None:
    r = probe(tmp_path, BODY_PSE)
    assert r["ambient"] == r["ambient_before"]
    assert r["loaded"] != r["ambient_before"]


BODY_REINIT = """
cmd.load(HSG, "hsg")
first = style_ligand("resn MK1", quiet="1")
# reinitialize deletes the objects and the hp_st_ colours but keeps cmd._pymol.session.
cmd.reinitialize()
cmd.load(HSG, "again")
try:
    second, error = style_ligand("resn MK1", quiet="1"), ""
except Exception as exc:
    second, error = None, str(exc)
emit({"first": first, "second": second, "error": error, "objects": sorted(G["read_record"](cmd)["objects"])})
"""


def test_reinitialize_then_style_again(tmp_path: Path) -> None:
    r = probe(tmp_path, BODY_REINIT)
    assert r == {"first": "hp_st_accent_1", "second": "hp_st_accent_1", "error": "", "objects": ["again"]}


# --- Interactions and styling, in either order ---------------------------------------------------

BODY_IX = """
cmd.load(HSG, "hsg")
prep("MK1")


def scene():
    # Enabled objects only: PyMOL hides the selection indicator whenever a command creates an
    # object (auto_hide_selections), as both scripts do for their scratch copies.
    return {"atoms": atoms(), "names": cmd.get_names("all"), "enabled": cmd.get_names("objects", enabled_only=1)}


def ix():
    interactions("lig", "site", quiet=1)


def ix_clear():
    interactions_clear(quiet=1)


def st():
    style_complex("lig", quiet="1")


def st_clear():
    style_clear("hsg", quiet="1")


original = scene()
scenes = []
for steps in ((ix, st, ix_clear, st_clear), (ix, st, st_clear, ix_clear),
              (st, ix, ix_clear, st_clear), (st, ix, st_clear, ix_clear)):
    for step in steps:
        step()
    scenes.append(scene())
emit({"original": original, "scenes": scenes})
"""


def test_interactions_and_styling_clear_in_either_order(tmp_path: Path) -> None:
    r = probe(tmp_path, BODY_IX, timeout=300)
    assert r["scenes"] == [r["original"]] * 4


# --- Object-level settings, the unit cell, groups and names -------------------------------------

BODY_OWN = """
cmd.load(HSG, "hsg")
own = G["object_own_setting"]
shown = G["cell_shown"]
unset = own(cmd, "cartoon_transparency", "hsg")
cell_before = shown(cmd, "hsg")
with G["Transaction"](cmd) as tx:
    tx.set_object("cartoon_transparency", 0.15, "hsg")
    tx.show_cell("hsg")
value = own(cmd, "cartoon_transparency", "hsg")
emit({
    "unset": unset,
    # PyMOL keeps floats in single precision.
    "set": None if value is None else round(value, 6),
    "cell_before": cell_before,
    "cell_after": shown(cmd, "hsg"),
})
"""


def test_object_own_setting_and_cell(tmp_path: Path) -> None:
    r = probe(tmp_path, BODY_OWN)
    assert r == {"unset": None, "set": 0.15, "cell_before": False, "cell_after": True}


BODY_GROUP = """
cmd.load(HSG, "hsg")
cmd.pseudoatom("_hp_st_listed")
listed = "_hp_st_listed" in cmd.get_names("all")
cmd.delete("_hp_st_listed")


def group_of(name):
    return cmd.get_session(name, partial=1)["names"][0][-1]


def build(temp):
    cmd.create(temp("copy"), "hsg and resn MK1", zoom=0)
    cmd.group(temp("grp"), temp("copy"))
    return {temp("grp"): "hsg_grp", temp("copy"): "hsg_copy"}


for _ in range(2):
    with G["Transaction"](cmd) as tx:
        G["replace_outputs"](tx, "hsg", "live_group", build)
rerun = {"names": cmd.get_names("all"), "copy_group": group_of("hsg_copy")}
cmd.pseudoatom("mine")
cmd.group("hsg_grp", "mine")
cmd.pseudoatom("nested")
cmd.group("my_group", "nested")
cmd.group("hsg_grp", "my_group")
style_clear("hsg", quiet="1")
emit({
    "listed": listed,
    "rerun": rerun,
    "names": cmd.get_names("all"),
    "groups": {n: group_of(n) for n in ("mine", "my_group", "nested")},
})
"""


def test_owned_group_rerun_and_clear_keep_foreign_members(tmp_path: Path) -> None:
    r = probe(tmp_path, BODY_GROUP)
    # The temporaries and backups of a replacement are found through get_names, so it must list them.
    assert r["listed"]
    assert sorted(r["rerun"]["names"]) == ["hsg", "hsg_copy", "hsg_grp"]
    assert r["rerun"]["copy_group"] == "hsg_grp"
    assert sorted(r["names"]) == ["hsg", "mine", "my_group", "nested"]
    assert r["groups"] == {"mine": "", "my_group": "", "nested": "my_group"}


# --- Framing ---------------------------------------------------------------------------------------

BODY_FRAME = """
cmd.load(HSG, "hsg")
focus = "resn MK1"
context = (
    "polymer and name N+CA+C+O and "
    f"(byres (polymer within 12 of ({focus}))) and not (byres (polymer within 4 of ({focus})))"
)
cmd.orient(focus)
oriented = cmd.get_view()
to_camera = G["to_camera"]
f0 = [to_camera(oriented, p) for p in cmd.get_coords(focus).tolist()]
c0 = [to_camera(oriented, p) for p in cmd.get_coords(context).tolist()]
x_deg, y_deg, _ = G["best_rotation"](f0, c0)
reported = style_frame(focus, quiet="1")
view = cmd.get_view()
f = [to_camera(view, p) for p in cmd.get_coords(focus).tolist()]
c = [to_camera(view, p) for p in cmd.get_coords(context).tolist()]
# The same turn with the opposite sign convention, to show that the test can tell them apart.
mirrored = G["covered_fraction"](*(G["rotate_xy"](pts, -x_deg, -y_deg) for pts in (f0, c0)))
emit({
    "reported": reported,
    "recomputed": G["covered_fraction"](f, c),
    "turn": [x_deg, y_deg],
    "mirrored": mirrored,
})
"""


def test_frame_reports_the_covered_fraction_it_leaves(tmp_path: Path) -> None:
    r = probe(tmp_path, BODY_FRAME)
    assert r["reported"] == pytest.approx(r["recomputed"], abs=1e-6)
    # Only a turn whose mirror image covers a different share checks the sign convention.
    assert r["mirrored"] != pytest.approx(r["reported"], abs=1e-6), r


# --- Rendering ---------------------------------------------------------------------------------------

BODY_RENDER = """
import numpy as np
from PIL import Image

cmd.load(T35, "t35")
cmd.viewport(900, 600)
cmd.hide("everything")
cmd.show("cartoon", "polymer")
style_scene(quiet="1")
style_chains("t35", quiet="1")
cmd.orient("t35")
style_fit("t35", "900", "600")
seen, png = spy_render()
loop_radius_before = float(cmd.get("cartoon_loop_radius"))
out = os.path.join(OUT, "overview.png")
size = style_render(out)
cmd.png = png
loop_radius_after = float(cmd.get("cartoon_loop_radius"))
# Loop pixels: those that show the marker colour in a flat render with only the loops in it, drawn
# at the loop radius of the render so that the mask covers the whole width of each loop.
cmd.set("cartoon_loop_radius", seen[0]["cartoon_loop_radius"])
cmd.set_color("t8_marker", [1.0, 0.0, 1.0])
cmd.set_color("t8_other", [0.0, 1.0, 0.0])
cmd.set("cartoon_color", "t8_other", "t35")
cmd.set("cartoon_color", "t8_marker", "t35 and polymer and not ss H+S")
cmd.set("cartoon_color", "t8_other", "t35 and polymer and ss H+S")
flat()
reference = os.path.join(OUT, "loops.png")
cmd.png(reference, width=size[0], height=size[1], ray=1)
ref = np.asarray(Image.open(reference).convert("RGB"), dtype=float) / 255.0
img = np.asarray(Image.open(out).convert("RGB"), dtype=float) / 255.0
loops = (ref[..., 0] > 0.9) & (ref[..., 1] < 0.1) & (ref[..., 2] > 0.9)
dark = img.mean(axis=2) < 0.2
emit({
    "size": list(Image.open(out).size),
    "returned": list(size),
    "gain": seen[0]["ray_trace_gain"],
    "loop_radius": seen[0]["cartoon_loop_radius"],
    "loop_radius_before": loop_radius_before,
    "loop_radius_after": loop_radius_after,
    "loop_pixels": int(loops.sum()),
    "dark_loop_fraction": float((loops & dark).sum() / loops.sum()),
})
"""


def test_render_size_and_overview_loops_stay_coloured(tmp_path: Path) -> None:
    r = probe(tmp_path, BODY_RENDER, timeout=300)
    assert r["size"] == [999, 666]
    assert r["dark_loop_fraction"] < 0.5, r
    # The overview scale (about 0.21 angstrom per pixel) thickens the loops for the render only.
    assert r["loop_radius"] > r["loop_radius_before"], r
    assert r["loop_radius_after"] == r["loop_radius_before"], r
    assert r["returned"] == r["size"]
    assert r["loop_pixels"] > 1000, r


BODY_CLOSE = """
import numpy as np
from PIL import Image

cmd.load(HSG, "hsg")
prep("MK1")
cmd.viewport(900, 600)
style_scene(quiet="1")
result = style_complex("lig", transparency=TRANSPARENCY, quiet="1")
seen, png = spy_render()
out = os.path.join(OUT, "close.png")
size = style_render(out)
cmd.png = png
# The ligand's silhouette, from a flat render of the ligand alone in the same view.
cmd.hide("everything", "not lig")
cmd.set_color("t8_marker", [1.0, 0.0, 1.0])
cmd.color("t8_marker", "lig")
flat()
reference = os.path.join(OUT, "ligand.png")
cmd.png(reference, width=size[0], height=size[1], ray=1)
ref = np.asarray(Image.open(reference).convert("RGB"), dtype=float) / 255.0
img = np.asarray(Image.open(out).convert("RGB"), dtype=float) / 255.0
mask = (ref[..., 0] > 0.9) & (ref[..., 1] < 0.1) & (ref[..., 2] > 0.9)


def shifted(m, dy, dx):
    # m moved by (dy, dx), with the uncovered border False.
    return np.roll(np.pad(m, 1), (dy, dx), axis=(0, 1))[1:-1, 1:-1]


steps = ((0, 1), (0, -1), (1, 0), (-1, 0))
grown = mask.copy()
shrunk = mask.copy()
for dy, dx in steps:
    grown |= shifted(mask, dy, dx)
    shrunk &= shifted(mask, dy, dx)
edge = grown & ~shrunk
dark = img.mean(axis=2) < 0.2
emit({
    "gain": seen[0]["ray_trace_gain"],
    "loop_radius": seen[0]["cartoon_loop_radius"],
    "size": list(size),
    "transparency": result["transparency"],
    "fog_start": float(cmd.get("fog_start")),
    "edge_pixels": int(edge.sum()),
    "dark_edge_fraction": float((edge & dark).sum() / edge.sum()),
})
"""


def test_close_range_outlines_stay_visible(tmp_path: Path) -> None:
    # Transparency 0: a transparent cartoon removes the outlines of the opaque sticks as well (spec,
    # Decisions), which is a separate, documented cost and not what this test measures.
    r = probe(tmp_path, BODY_CLOSE.replace("TRANSPARENCY", '"0"'), timeout=300)
    assert r["gain"] == pytest.approx(0.12, abs=0.02), r
    assert r["dark_edge_fraction"] > 0.3, r
    # At close range the loop radius rule leaves PyMOL's default alone.
    assert r["loop_radius"] == pytest.approx(0.2), r


# The site front clip plane: nothing drawn inside the image may lie in front of it, as a cut cartoon
# shows its unlit inside as black patches.
BODY_FRONT_CLIP = """
import math
import numpy as np
from PIL import Image

cmd.load(HSG, "hsg")
prep("MK1")
cmd.viewport(900, 600)
style_scene(quiet="1")
# An opaque cartoon: a transparent one lightens the cut inside, so the patches would read grey.
result = style_complex("lig", transparency="0", quiet="1")
out = os.path.join(OUT, "site.png")
width, height = style_render(out)
view = cmd.get_view()
to_camera = G["to_camera"]
half = math.tan(math.radians(float(cmd.get("field_of_view"))) / 2.0)
in_frame = cut = 0
for obj in cmd.get_names("objects", enabled_only=1):
    if cmd.get_type(obj) != "object:molecule":
        continue
    for p in cmd.get_coords(obj).tolist():
        x, y, z = to_camera(view, p)
        ex, ey, depth = x + view[9], y + view[10], -(z + view[11])
        if depth > 0 and abs(ex) <= depth * half * width / height and abs(ey) <= depth * half:
            in_frame += 1
            cut += depth < view[15]
# Fog starts 1 A behind the farthest ligand atom, as a fraction of the clip slab.
far = max(-(to_camera(view, p)[2] + view[11]) for p in cmd.get_coords("lig").tolist())
fog_expected = min(max((far + 1.0 - view[15]) / (view[16] - view[15]), 0.0), 1.0)
img = np.asarray(Image.open(out).convert("RGB"), dtype=float) / 255.0
dark = img.mean(axis=2) < 0.1
rows, cols = dark.shape
padded = np.pad(dark, 3)
patch = np.ones_like(dark)
for dy in range(7):
    for dx in range(7):
        patch &= padded[dy:dy + rows, dx:dx + cols]
emit({
    "size": [width, height],
    "in_frame": in_frame,
    "cut": cut,
    "patch_fraction": float(patch.mean()),
    "fog_start": float(cmd.get("fog_start")),
    "fog_expected": fog_expected,
    "covered": result["covered"],
    "transparency": result["transparency"],
})
"""


def test_site_front_clip_cuts_nothing_in_frame(tmp_path: Path) -> None:
    r = probe(tmp_path, BODY_FRONT_CLIP, timeout=300)
    assert r["size"] == [999, 666]
    assert r["in_frame"] > 100, r
    assert r["cut"] == 0, r
    assert r["patch_fraction"] < 0.001, r
    assert r["fog_start"] == pytest.approx(r["fog_expected"], abs=1e-4), r
    # The preset's 0.45 would fog the ligand; the site's fog starts behind it.
    assert r["fog_start"] > 0.45, r


# style_complex frames at style_frame's 900 x 640 default; styling-complexes re-frames for the final size.
BODY_REFRAME = """
import math
from PIL import Image

cmd.load(HSG, "hsg")
prep("MK1")
cmd.viewport(900, 600)
style_scene(quiet="1")
result = style_complex("lig", quiet="1")
transparency = float(cmd.get("cartoon_transparency", "hsg"))
rotation = list(cmd.get_view())[:9]
reported = style_frame("lig", "site", width="1200", height="1200", quiet="1")
context = (
    "polymer and name N+CA+C+O and "
    "(byres (polymer within 12 of (lig))) and not (byres (polymer within 4 of (lig)))"
)
view = cmd.get_view()
to_camera = G["to_camera"]
f = [to_camera(view, p) for p in cmd.get_coords("lig").tolist()]
c = [to_camera(view, p) for p in cmd.get_coords(context).tolist()]
# Pixel position of each ligand atom in a 1200 x 1200 image: perspective from the camera, which
# sits view[9:12] from the origin of rotation, with field_of_view as the vertical angle.
half = math.tan(math.radians(float(cmd.get("field_of_view"))) / 2.0)


def pixel(x, y, z):
    ex, ey, depth = x + view[9], y + view[10], -(z + view[11])
    return [600.0 * (1.0 + ex / (depth * half)), 600.0 * (1.0 - ey / (depth * half))]


pixels = [pixel(*p) for p in f]
# The site mode's frame: the ligand's box plus the 4 A buffer, at the depth of its front face.
xs, ys, front = [p[0] for p in f], [p[1] for p in f], max(p[2] for p in f) + 4.0
buffer_box = [pixel(min(xs) - 4.0, min(ys) - 4.0, front), pixel(max(xs) + 4.0, max(ys) + 4.0, front)]
out = os.path.join(OUT, "cell_ga.png")
size = style_render(out, size="cell_ga")
emit({
    "complex_covered": result["covered"],
    "complex_transparency": result["transparency"],
    "transparency": transparency,
    "transparency_after": float(cmd.get("cartoon_transparency", "hsg")),
    "rotation": rotation,
    "rotation_after": list(cmd.get_view())[:9],
    "reported": reported,
    "recomputed": G["covered_fraction"](f, c),
    "pixels": pixels,
    "buffer_box": buffer_box,
    "returned": list(size),
    "size": list(Image.open(out).size),
})
"""


def test_reframe_for_a_square_render_after_complex(tmp_path: Path) -> None:
    r = probe(tmp_path, BODY_REFRAME, timeout=300)
    assert r["size"] == [1200, 1200]
    assert r["returned"] == r["size"]
    assert r["reported"] == pytest.approx(r["recomputed"], abs=1e-6)
    # The flap backbone lies over MK1, so the cartoon turns transparent.
    assert r["complex_covered"] > 0.30, r
    assert r["complex_transparency"] == 0.35, r
    # The re-frame turns to the same view and leaves the transparency style_complex chose.
    assert r["rotation_after"] == pytest.approx(r["rotation"], abs=1e-4)
    assert r["transparency"] == pytest.approx(r["complex_transparency"])
    assert r["transparency_after"] == pytest.approx(r["transparency"])
    outside = [p for p in r["pixels"] if not (0.0 <= p[0] <= 1200.0 and 0.0 <= p[1] <= 1200.0)]
    assert r["pixels"], r
    assert not outside, outside
    # The ligand alone fits even without the re-frame; the buffer does not (about -244 to 1444 px wide).
    assert all(-1.0 <= v <= 1201.0 for corner in r["buffer_box"] for v in corner), r["buffer_box"]


BODY_BLUR = """
from PIL import Image

cmd.load(HSG, "hsg")
cmd.hide("everything")
cmd.show("sticks", "resn MK1")
cmd.show("cartoon")
cmd.orient("resn MK1")
before = list(cmd.get_view())
light = cmd.get("light")
out = os.path.join(OUT, "blur.png")
style_blur(out, focus="resn MK1", samples="4", width="200", height="150")
written = os.path.exists(out) and Image.open(out).size == (200, 150)
mode = Image.open(out).mode if os.path.exists(out) else None
after = list(cmd.get_view())
late = os.path.join(OUT, "late.png")
try:
    style_blur(late, focus="resn MK1", samples="24", budget="0.001", width="200", height="150")
    budget_error = ""
except Exception as error:
    budget_error = str(error)
after_error = list(cmd.get_view())
emit({
    "written": written,
    "mode": mode,
    "view_restored": max(abs(a - b) for a, b in zip(before, after)) < 1e-4
    and max(abs(a - b) for a, b in zip(before, after_error)) < 1e-4,
    "light_restored": cmd.get("light") == light,
    "budget_error": budget_error,
    "late_written": os.path.exists(late),
    "frames_left": [n for n in os.listdir(OUT) if n.startswith("style_blur_")],
})
"""


def test_blur_writes_restores_and_stops_early(tmp_path: Path) -> None:
    r = probe(tmp_path, BODY_BLUR, timeout=300)
    assert r["written"], r
    assert r["view_restored"], r
    assert "exceeds budget" in r["budget_error"], r
    assert r["mode"] == "RGBA"
    assert r["light_restored"]
    assert not r["late_written"]
    assert r["frames_left"] == []


# --- Restoring a styled complex -------------------------------------------------------------------

BODY_RESTORE = """
cmd.load(M17, "1m17")
prep("AQ4")


def bridging():
    # Waters whose O lies within 3.3 A of an N or O of the ligand and of the site, counted by hand.
    def coords(sel):
        return cmd.get_coords(sel).tolist() if cmd.count_atoms(sel) else []

    lig_no = coords("lig and elem N+O")
    site_no = coords("site and elem N+O")
    near = lambda p, pts: any(sum((p[i] - q[i]) ** 2 for i in range(3)) <= 3.3 ** 2 for q in pts)
    return sum(near(w, lig_no) and near(w, site_no) for w in coords("resn HOH and name O"))


def state():
    return {"atoms": atoms("1m17"), "enabled": cmd.get_names("objects", enabled_only=1)}


before = state()
result = style_complex("lig", quiet="1")
shown_waters = []
cmd.iterate("resn HOH", "shown_waters.append(reps)", space={"shown_waters": shown_waters})
during = state()
style_clear("1m17", quiet="1")
emit({
    "before": before,
    "changed": during != before,
    "after": state(),
    "waters": result["waters"],
    "expected_waters": bridging(),
    "visible_waters": sum(1 for reps in shown_waters if reps),
})
"""


def test_reps_colours_enabled_restored(tmp_path: Path) -> None:
    r = probe(tmp_path, BODY_RESTORE, timeout=300)
    assert r["after"] == r["before"]
    assert r["changed"]
    assert r["waters"] == r["expected_waters"]
    assert r["visible_waters"] == r["waters"]
