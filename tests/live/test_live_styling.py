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
DA_TS = DATA / "da_ts.xyz"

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
DA_TS = {str(DA_TS)!r}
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
style_surface = cmd.keyword["style_surface"][0]
style_esp = cmd.keyword["style_esp"][0]
style_ts = cmd.keyword["style_ts"][0]
ts_bond = cmd.keyword["ts_bond"][0]
ts_relabel = cmd.keyword["ts_relabel"][0]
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


# The site front clip plane cuts the cartoon 3 A in front of the ligand. The cut faces show
# ray_interior_color, light grey from the preset, instead of PyMOL's black patches.
BODY_CUT_FACES = """
import numpy as np
from PIL import Image

cmd.load(HSG, "hsg")
prep("MK1")
cmd.viewport(900, 600)
style_scene(quiet="1")
# An opaque cartoon: a transparent one lightens the cut inside, so the patches would read grey.
result = style_complex("lig", transparency="0", quiet="1")
INTERIOR
out = os.path.join(OUT, "site.png")
width, height = style_render(out)
view = cmd.get_view()
to_camera = G["to_camera"]
nearest = min(-(to_camera(view, p)[2] + view[11]) for p in cmd.get_coords("lig").tolist())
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
    "front": view[15],
    "nearest": nearest,
    "interior": cmd.get("ray_interior_color"),
    "patch_fraction": float(patch.mean()),
    "transparency": result["transparency"],
})
"""


def test_close_render_has_no_black_cut_faces(tmp_path: Path) -> None:
    r = probe(tmp_path, BODY_CUT_FACES.replace("INTERIOR", ""), timeout=300)
    assert r["size"] == [999, 666]
    assert r["transparency"] == 0.0
    assert r["interior"] == "hp_st_gray70", r
    assert r["front"] == pytest.approx(r["nearest"] - 3.0, abs=1e-3), r
    # PyMOL's black cut faces covered 0.18% of this image.
    assert r["patch_fraction"] < 0.001, r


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
    # Follow the auto-transparency rule instead of pinning 1HSG's coverage (0.367) against its 0.30 limit.
    assert r["complex_transparency"] == (0.35 if r["complex_covered"] > 0.30 else 0.0), r
    # The re-frame turns to the same view and leaves the transparency style_complex chose.
    assert r["rotation_after"] == pytest.approx(r["rotation"], abs=1e-4)
    assert r["transparency"] == pytest.approx(r["complex_transparency"])
    assert r["transparency_after"] == pytest.approx(r["transparency"])
    outside = [p for p in r["pixels"] if not (0.0 <= p[0] <= 1200.0 and 0.0 <= p[1] <= 1200.0)]
    assert r["pixels"], r
    assert not outside, outside
    # The ligand alone fits even without the re-frame; the buffer does not (about -244 to 1444 px wide).
    assert all(-1.0 <= v <= 1201.0 for corner in r["buffer_box"] for v in corner), r["buffer_box"]


BODY_FORCED_COVER = """
cmd.load(HSG, "hsg")
prep("MK1")
cmd.viewport(900, 600)
style_scene(quiet="1")
before = float(cmd.get("cartoon_transparency", "hsg"))
# Coverage well above the 0.30 limit whatever the framing, so the transparent path always runs.
G["ligand_coverage"] = lambda cmd, ligand: 0.9
result = style_complex("lig", quiet="1")
chosen = float(cmd.get("cartoon_transparency", "hsg"))
style_frame("lig", "site", width="1200", height="1200", quiet="1")
after_frame = float(cmd.get("cartoon_transparency", "hsg"))
style_reset(quiet="1")
emit({
    "covered": result["covered"],
    "transparency": result["transparency"],
    "before": before,
    "chosen": chosen,
    "after_frame": after_frame,
    "after_reset": float(cmd.get("cartoon_transparency", "hsg")),
})
"""


def test_complex_turns_the_cartoon_transparent_above_the_coverage_limit(tmp_path: Path) -> None:
    r = probe(tmp_path, BODY_FORCED_COVER, timeout=300)
    assert r["covered"] == pytest.approx(0.9), r
    assert r["transparency"] == pytest.approx(0.35), r
    assert r["chosen"] == pytest.approx(0.35), r
    assert r["after_frame"] == pytest.approx(0.35), r
    assert r["after_reset"] == pytest.approx(r["before"]), r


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


BODY_AVERAGE_RGBA = """
import numpy as np

red = np.array([[[255, 0, 0, 255], [0, 0, 0, 0]]], dtype=np.float32)
black = np.array([[[0, 0, 0, 0], [0, 0, 0, 0]]], dtype=np.float32)
emit(G["average_rgba"](np, np.stack([red, black])).tolist())
"""


def test_average_rgba_weights_colour_by_alpha(tmp_path: Path) -> None:
    r = probe(tmp_path, BODY_AVERAGE_RGBA)
    # Alpha is the plain mean, rint(127.5) = 128; colour ignores the transparent frame's black.
    assert r == [[[255, 0, 0, 128], [0, 0, 0, 0]]]


BODY_AVERAGE_RGBA_STREAM = """
import numpy as np

red = np.array([[[255, 0, 0, 255], [0, 0, 0, 0]]], dtype=np.float32)
black = np.array([[[0, 0, 0, 0], [0, 0, 0, 0]]], dtype=np.float32)
emit(G["average_rgba"](np, (frame for frame in (red, black))).tolist())
"""


def test_average_rgba_accepts_a_one_pass_generator(tmp_path: Path) -> None:
    r = probe(tmp_path, BODY_AVERAGE_RGBA_STREAM)
    assert r == [[[255, 0, 0, 128], [0, 0, 0, 0]]]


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
    "covered": result["covered"],
    "transparency": result["transparency"],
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
    # AQ4 sits in an open cleft: no backbone between the clip planes covers it, so the cartoon stays opaque.
    assert r["covered"] <= 0.30, r
    assert r["transparency"] == 0.0, r


# --- Surfaces and electrostatics -------------------------------------------------------------------

BODY_CARVE = """
import numpy as np
from PIL import Image

cmd.load(M17, "1m17")
cmd.hide("everything")
cmd.orient("resn AQ4")
surf = style_surface("1m17", carve="resn AQ4")
cmd.set("ray_opaque_background", 1)
out = os.path.join(OUT, "carve.png")
cmd.png(out, width=300, height=300, ray=1)
img = np.asarray(Image.open(out).convert("RGB"), dtype=float) / 255.0
background = np.array(cmd.get_setting_tuple("bg_rgb")[1], dtype=float)
emit({
    "surf": surf,
    "names": sorted(cmd.get_names("all")),
    "carve_type": cmd.get_type("1m17_carve"),
    "carve_selection": cmd.get("surface_carve_selection", surf),
    "carve_cutoff": float(cmd.get("surface_carve_cutoff", surf)),
    "two_sided": int(cmd.get("two_sided_lighting", surf)),
    "ao_mode": int(cmd.get("ambient_occlusion_mode")),
    "ao_scale": float(cmd.get("ambient_occlusion_scale")),
    "size": list(Image.open(out).size),
    "non_background": int((np.abs(img - background).max(axis=2) > 0.02).sum()),
})
"""


def test_carved_surface_draws(tmp_path: Path) -> None:
    r = probe(tmp_path, BODY_CARVE, timeout=300)
    assert r["non_background"] > 1000, r
    assert r["size"] == [300, 300]
    assert r["surf"] == "1m17_surf"
    assert r["names"] == ["1m17", "1m17_carve", "1m17_surf"]
    # The carve is always a named selection: an inline expression made the surface vanish.
    assert r["carve_type"] == "selection"
    assert r["carve_selection"] == "1m17_carve"
    assert r["carve_cutoff"] == pytest.approx(7.0)
    assert r["two_sided"] == 1
    assert r["ao_mode"] == 1
    assert r["ao_scale"] == pytest.approx(10.0)


BODY_CARVED_FRAME = """
import numpy as np
from PIL import Image

cmd.load(M17, "m17")
prep("AQ4")
style_scene(quiet="1")
cmd.hide("everything")
cmd.show("sticks", "lig and not (hydro and nbr. elem C)")
style_surface("m17", "yrb", "lig", ao="0", ligand="lig")
style_frame("lig", quiet="1")
view = list(cmd.get_view())
to_camera = G["to_camera"]
distance = -view[11]
rows = []
cmd.iterate_state(1, "m17_surf within 7 of m17_carve", "rows.append((x, y, z, vdw))", space={"rows": rows})
near_side = min(distance - to_camera(view, (x, y, z))[2] - vdw for x, y, z, vdw in rows)
three = min(-(to_camera(view, p)[2] + view[11]) for p in cmd.get_coords("lig").tolist()) - 3.0
flat()
grey = np.array(cmd.get_color_tuple("hp_st_gray70"))


def grey_pixels(name):
    out = os.path.join(OUT, name)
    cmd.png(out, width=300, height=300, ray=1)
    img = np.asarray(Image.open(out).convert("RGB"), dtype=float) / 255.0
    return int((np.abs(img - grey).max(axis=2) < 0.02).sum())


carved = grey_pixels("carved.png")
front = view[15]
view[15] = three
cmd.set_view(view)
emit({
    "front": front,
    "three": three,
    "near_side": near_side,
    "kept_atoms": len(rows),
    "interior": cmd.get("ray_interior_color"),
    "grey_carved": carved,
    "grey_three": grey_pixels("three.png"),
})
"""


def test_site_frame_keeps_the_carved_surface_whole(tmp_path: Path) -> None:
    r = probe(tmp_path, BODY_CARVED_FRAME, timeout=300)
    assert r["kept_atoms"] > 0, r
    assert r["interior"] == "hp_st_gray70", r
    # No kept atom of the carved surface reaches in front of the front plane, which sits 1 A in
    # front of the nearest one and nearer the camera than the 3 A plane.
    assert r["near_side"] >= r["front"], r
    assert r["front"] == pytest.approx(r["near_side"] - 1.0, abs=1e-3), r
    assert r["front"] < r["three"], r
    # The 3 A plane cut the near lip into grey cut faces.
    assert r["grey_carved"] < r["grey_three"], r


BODY_YRB = """
cmd.load(M17, "1m17")
style_surface("1m17", scheme="yrb")
index = {key: cmd.get_color_index(f"hp_st_yrb_{key}") for key in "yrbw"}
# Residue names and atom names decide the groups, not PyMOL's bonds, which the command reads.
has = lambda name: f"byres (1m17_surf and name {name})"
groups = {
    # Carbons with an N or O neighbour, in residues that hold that neighbour: backbone CA (N) and
    # C (O), Ser CB (OG), Lys CE (NZ). Some residues of 1M17 are modelled as a CA atom alone.
    "polar_carbon": (
        f"(name CA and {has('N')}) or (name C and {has('O')})"
        f" or (resn SER and name CB and {has('OG')}) or (resn LYS and name CE and {has('NZ')})"
    ),
    # A CA with no other atom in its residue has no N or O neighbour, so the rule makes it yellow.
    "lone_ca": f"name CA and not {has('N+C+O')}",
    "aliphatic_carbon": "resn LEU and name CD1+CD2",
    "acidic_oxygen": "(resn ASP and name OD1+OD2) or (resn GLU and name OE1+OE2)",
    "basic_nitrogen": "(resn LYS and name NZ) or (resn ARG and name NE+NH1+NH2)",
}
colours = {}
for key, selection in groups.items():
    seen = []
    cmd.iterate(f"1m17_surf and ({selection})", "seen.append(color)", space={"seen": seen})
    colours[key] = {"count": len(seen), "colours": sorted(set(seen))}
emit({"index": index, "colours": colours})
"""


def test_yrb_colours_by_bonded_neighbours(tmp_path: Path) -> None:
    r = probe(tmp_path, BODY_YRB, timeout=300)
    index, colours = r["index"], r["colours"]
    assert len(set(index.values())) == 4, index
    assert all(group["count"] > 0 for group in colours.values()), colours
    # A carbon bonded to N or O is not hydrophobic; it falls under "everything else".
    assert colours["polar_carbon"]["colours"] == [index["w"]], colours
    assert colours["aliphatic_carbon"]["colours"] == [index["y"]], colours
    assert colours["lone_ca"]["colours"] == [index["y"]], colours
    assert colours["acidic_oxygen"]["colours"] == [index["r"]], colours
    assert colours["basic_nitrogen"]["colours"] == [index["b"]], colours


BODY_APBS = """
import contextlib, io, time
from PIL import Image

cmd.load(M17, "1m17")
cmd.hide("everything")
cmd.orient("1m17")
printed = io.StringIO()
start = time.monotonic()
with contextlib.redirect_stdout(printed):
    result = style_esp("1m17")
seconds = time.monotonic() - start
points = int(cmd.get_volume_field(result["map"], copy=0).size)
out = os.path.join(OUT, "esp.png")
cmd.png(out, width=600, height=450, ray=1)
rendered = os.path.exists(out) and Image.open(out).size == (600, 450)
emit({
    "result": result,
    "printed": printed.getvalue().strip().splitlines(),
    "seconds": seconds,
    "points": points,
    "map_type": cmd.get_type(result["map"]),
    "ramp_type": cmd.get_type(result["ramp"]),
    "surface_color": cmd.get("surface_color", result["surface"]),
    "above_mode": int(cmd.get("surface_ramp_above_mode", result["surface"])),
    "rendered": rendered,
    # The session still answers after loading the map and ray-tracing with it.
    "atoms": cmd.count_atoms("all"),
})
"""


@pytest.mark.timeout(660)
def test_apbs_on_1m17_renders_and_session_answers(tmp_path: Path) -> None:
    r = probe(tmp_path, BODY_APBS, timeout=600)
    assert r["map_type"] == "object:map", r
    assert r["rendered"], r
    assert r["atoms"] > 0, r
    assert r["result"] == {"surface": "1m17_surf", "map": "1m17_esp_map", "ramp": "1m17_esp_ramp", "range": 5.0}
    assert r["printed"][-1] == "style_esp: range ±5 kT/e", r["printed"]
    assert r["ramp_type"] == "object:ramp"
    assert r["surface_color"] == "1m17_esp_ramp"
    assert r["above_mode"] == 1
    # The spec measured about 7 million grid points for 1M17.
    assert r["points"] > 1_000_000, r


BODY_RAMP = """
cmd.load(M17, "1m17")
cmd.map_new("gauss", "gaussian", 1.0, "1m17 and resn AQ4")
results = {}
for kind in ("rwb", "rainbow"):
    levels, colours = G["esp_ramp"](kind, 5)
    cmd.ramp_new(f"ramp_{kind}", "gauss", levels, colours)
    results[kind] = {
        "type": cmd.get_type(f"ramp_{kind}"),
        "floats": all(type(c) is float for rgb in colours for c in rgb) and all(type(v) is float for v in levels),
    }
emit({"results": results, "ramp_type": results["rwb"]["type"], "atoms": cmd.count_atoms("all")})
"""


def test_integer_ramp_guard(tmp_path: Path) -> None:
    # PyMOL 3.2 crashed in ramp_new on integer RGB components; esp_ramp converts every one to float.
    r = probe(tmp_path, BODY_RAMP)
    assert r["ramp_type"] == "object:ramp"
    assert r["results"] == {
        "rwb": {"type": "object:ramp", "floats": True},
        "rainbow": {"type": "object:ramp", "floats": True},
    }
    assert r["atoms"] > 0


BODY_ESP_RESET = """
cmd.load(M17, "1m17")
default = cmd.get("surface_color")
# An atom-level surface colour on the source, which a plain copy would carry to the surface.
cmd.set("surface_color", "hp_st_gray25", "(1m17)")


def atom_colours(obj):
    seen = []
    cmd.iterate(f"{obj} and name CA", "seen.append(s.surface_color)", space={"seen": seen})
    return sorted(set(seen), key=repr)


source_atoms = atom_colours("1m17")
style_surface("1m17")
after_surface = {"object": cmd.get("surface_color", "1m17_surf"), "atoms": atom_colours("1m17_surf")}
style_esp("1m17")
after_esp = cmd.get("surface_color", "1m17_surf")
style_reset(quiet="1")
emit({
    "default": default,
    "source_atoms": source_atoms,
    "after_surface": after_surface,
    "after_esp": after_esp,
    "names": sorted(cmd.get_names("all")),
    "object": cmd.get("surface_color", "1m17"),
    "global": cmd.get("surface_color"),
    "source_atoms_after": atom_colours("1m17"),
})
"""


@pytest.mark.timeout(660)
def test_esp_then_reset_leaves_surface_color_default(tmp_path: Path) -> None:
    r = probe(tmp_path, BODY_ESP_RESET, timeout=600)
    assert r["default"] == "default"
    gray25 = r["source_atoms"]
    assert len(gray25) == 1, r
    assert gray25[0] is not None, r
    # style_surface unsets the atom-level colour the copy inherited, so the scheme shows.
    assert r["after_surface"] == {"object": "default", "atoms": [None]}, r
    assert r["after_esp"] == "1m17_esp_ramp"
    # The reset deletes the surface, map and ramp and leaves the user's own settings as they were.
    assert r["names"] == ["1m17"], r
    assert not [n for n in r["names"] if "esp" in n or n.startswith("_hp_st_")]
    assert r["object"] == "default"
    assert r["global"] == "default"
    assert r["source_atoms_after"] == gray25


BODY_ESP_RAMP_HIDDEN = """
import numpy as np
from PIL import Image

cmd.load(M17, "m17")
cmd.hide("everything")
# A map of the whole protein, strong enough at range 0.05 to colour every part of the surface.
cmd.map_new("pot", "gaussian", 1.0, "m17")
cmd.orient("resn AQ4")
style_esp("m17", "map", "pot", "0.05")
first = cmd.get_names("public_objects", enabled_only=1)
surface_color = cmd.get("surface_color", "m17_surf")
flat()
out = os.path.join(OUT, "esp.png")
cmd.png(out, width=300, height=300, ray=1)
img = np.asarray(Image.open(out).convert("RGB"), dtype=float) / 255.0
style_esp("m17", "map", "pot", "0.05")
emit({
    "first": first,
    "second": cmd.get_names("public_objects", enabled_only=1),
    "ramp_type": cmd.get_type("m17_esp_ramp"),
    "surface_color": surface_color,
    "coloured": int((np.abs(img[..., 0] - img[..., 2]) > 0.2).sum()),
})
"""


def test_esp_leaves_the_ramp_disabled(tmp_path: Path) -> None:
    r = probe(tmp_path, BODY_ESP_RAMP_HIDDEN, timeout=300)
    # PyMOL's colour bar for an enabled ramp renders with garbled labels.
    assert r["ramp_type"] == "object:ramp", r
    assert "m17_esp_ramp" not in r["first"], r
    assert "m17_esp_ramp" not in r["second"], r
    assert "m17_surf" in r["second"], r
    # The disabled ramp still colours the surface red and blue.
    assert r["surface_color"] == "m17_esp_ramp", r
    assert r["coloured"] > 1000, r


# Shared by the rerun probes: a whole-protein map strong enough at these ranges to colour the
# surface, and ``shot`` returning the flat render and its count of clearly red or blue pixels.
ESP_RERUN_SETUP = """
import numpy as np
from PIL import Image

cmd.load(M17, "m17")
cmd.hide("everything")
cmd.map_new("pot", "gaussian", 1.0, "m17")
cmd.orient("resn AQ4")
flat()


def shot(tag):
    out = os.path.join(OUT, tag + ".png")
    cmd.png(out, width=200, height=200, ray=1)
    img = np.asarray(Image.open(out).convert("RGB"), dtype=float) / 255.0
    return img, int((np.abs(img[..., 0] - img[..., 2]) > 0.2).sum())


def state(tag):
    img, coloured = shot(tag)
    return {"surface_color": cmd.get("surface_color", "m17_surf"), "coloured": coloured}
"""

BODY_ESP_RERUN = (
    ESP_RERUN_SETUP
    + """
runs = []
# The third run crashed PyMOL 3.2 while ramps were renamed during the replacement.
for value_range in ("0.05", "0.08", "0.06"):
    style_esp("m17", "map", "pot", value_range)
    runs.append(state("run" + value_range))
emit({"runs": runs, "names": sorted(cmd.get_names("all"))})
"""
)


def test_esp_rerun_keeps_the_surface_coloured(tmp_path: Path) -> None:
    r = probe(tmp_path, BODY_ESP_RERUN, timeout=300)
    for run in r["runs"]:
        # A renamed ramp left the colour name on a dead entry, so the surface read "invalid".
        assert run["surface_color"] == "m17_esp_ramp", r
        assert run["coloured"] > 1000, r
    assert r["names"] == ["m17", "m17_esp_ramp", "m17_surf", "pot"], r


BODY_ESP_FAILED_RERUN = (
    ESP_RERUN_SETUP
    + """
style_esp("m17", "map", "pot", "0.05")
style_esp("m17", "map", "pot", "0.08")
before_img, before_coloured = shot("before")
real_set = cmd.set
armed = [True]


def failing_set(name, *args, **kwargs):
    # Fails the rerun's last step, after the ramp has its new range, once only so the undo can set it back.
    if name == "surface_ramp_above_mode" and armed[0]:
        armed[0] = False
        raise G["CmdException"]("injected failure")
    return real_set(name, *args, **kwargs)


cmd.set = failing_set
try:
    style_esp("m17", "map", "pot", "0.3")
    error = None
except Exception as exc:
    error = str(exc)
finally:
    cmd.set = real_set
after_img, after_coloured = shot("after")
failed = {
    "error": error,
    "surface_color": cmd.get("surface_color", "m17_surf"),
    "coloured": after_coloured,
    "same_image": bool(np.array_equal(before_img, after_img)),
    "names": sorted(cmd.get_names("all")),
    "enabled": cmd.get_names("public_objects", enabled_only=1),
}
style_esp("m17", "map", "pot", "0.05")
emit({"before_coloured": before_coloured, "failed": failed, "next": state("next")})
"""
)


def test_esp_failed_rerun_keeps_the_previous_colouring(tmp_path: Path) -> None:
    r = probe(tmp_path, BODY_ESP_FAILED_RERUN, timeout=300)
    failed = r["failed"]
    assert "injected failure" in (failed["error"] or ""), r
    assert failed["surface_color"] == "m17_esp_ramp", r
    # The ramp is back at the previous range, so the render matches the one before the failed run.
    assert failed["same_image"], r
    assert failed["coloured"] == r["before_coloured"] > 1000, r
    assert failed["names"] == ["m17", "m17_esp_ramp", "m17_surf", "pot"], r
    assert "m17_esp_ramp" not in failed["enabled"], r
    assert r["next"]["surface_color"] == "m17_esp_ramp", r
    assert r["next"]["coloured"] > 1000, r


BODY_ESP_RERUN_WITHOUT_PREVIOUS_MAP = (
    ESP_RERUN_SETUP
    + """
import copy

cmd.map_new("pot2", "gaussian", 1.0, "m17")
style_esp("m17", "map", "pot", "0.05")
cmd.delete("pot")
before_img, before_coloured = shot("before")
before_record = copy.deepcopy(G["read_record"](cmd))
before_names = sorted(cmd.get_names("all"))
try:
    style_esp("m17", "map", "pot2", "0.08")
    error = None
except Exception as exc:
    error = str(exc)
after_img, after_coloured = shot("after")
emit({
    "error": error,
    "before_coloured": before_coloured,
    "coloured": after_coloured,
    "same_image": bool(np.array_equal(before_img, after_img)),
    "same_record": G["read_record"](cmd) == before_record,
    "before_names": before_names,
    "names": sorted(cmd.get_names("all")),
    "surface_color": cmd.get("surface_color", "m17_surf"),
})
"""
)


def test_esp_rerun_is_refused_once_the_previous_map_is_deleted(tmp_path: Path) -> None:
    r = probe(tmp_path, BODY_ESP_RERUN_WITHOUT_PREVIOUS_MAP, timeout=300)
    # The ramp is updated in place, and without the previous map a failed rerun could not rebuild it.
    # PyMOL's CmdException prints with an " Error: " prefix.
    assert (r["error"] or "").endswith(
        "style_esp: the previous map 'pot' of m17_esp_ramp is no longer loaded, so a failed rerun"
        " could not be undone; run style_clear m17 first"
    ), r
    assert r["same_image"], r
    assert r["coloured"] == r["before_coloured"], r
    assert r["same_record"], r
    assert r["names"] == r["before_names"] == ["m17", "m17_esp_ramp", "m17_surf", "pot2"], r
    assert r["surface_color"] == "m17_esp_ramp", r


# --- Transition states ----------------------------------------------------------------------------

BODY_TS = """
cmd.load(DA_TS, "ts")
vdw_before = {}
cmd.iterate("ts", "vdw_before.setdefault(elem, vdw)", space={"vdw_before": vdw_before})


def vdw_by_element():
    seen = {}
    cmd.iterate("ts", "seen.setdefault(elem, round(vdw, 3))", space={"seen": seen})
    return seen


style_ts("ts")
vdw_after_ts = vdw_by_element()
for first, second in ((1, 5), (4, 6)):
    ts_bond(f"ts and index {first}", f"ts and index {second}")
objects_after_bonds = sorted(cmd.get_names("all"))
style_reset()
emit({
    "vdw_before": {k: round(v, 3) for k, v in vdw_before.items()},
    "vdw_after_ts": vdw_after_ts,
    "objects_after_bonds": objects_after_bonds,
    "vdw_after_reset": vdw_by_element(),
    "objects_after_reset": sorted(cmd.get_names("all")),
})
"""


def test_ts_scene_and_reset(tmp_path: Path) -> None:
    r = probe(tmp_path, BODY_TS)
    assert r["vdw_after_ts"]["C"] == 1.7, r
    assert r["objects_after_bonds"] == ["ts", "ts_ts", "ts_ts_1", "ts_ts_2"], r
    assert r["vdw_after_reset"] == {k: round(v, 3) for k, v in r["vdw_before"].items()}, r
    assert r["objects_after_reset"] == ["ts"], r


BODY_TS_ORDER = """
cmd.load(DA_TS, "ts")
model = cmd.get_model("ts")
first = next(b for b in model.bond if all(model.atom[i].symbol == "C" for i in b.index))
a1, a2 = (f"ts and index {model.atom[i].index}" for i in first.index)


def order():
    return [b.order for b in cmd.get_model(f"({a1}) or ({a2})").bond]


# XYZ files carry no bond orders, so the double bond is made here.
cmd.unbond(a1, a2)
cmd.bond(a1, a2, 2)
before = order()
ts_bond(a1, a2)
removed = order()
style_clear("ts")
after_clear = order()
ts_bond(a1, a2)
style_reset()
emit({"before": before, "removed": removed, "after_clear": after_clear, "after_reset": order()})
"""


def test_ts_bond_restores_a_double_bond_after_clear_and_reset(tmp_path: Path) -> None:
    r = probe(tmp_path, BODY_TS_ORDER)
    assert r["before"] == [2], r
    assert r["removed"] == [], r
    assert r["after_clear"] == [2], r
    assert r["after_reset"] == [2], r


BODY_LABEL = """
cmd.load(DA_TS, "ts")
cmd.orient("ts")
name = ts_bond("ts and index 1", "ts and index 5")
x, y, z = (float(v) for v in cmd.get("label_position", name).strip("[]() ").split(","))
# PyMOL keeps no label text: it formats the measured distance with label_distance_digits when it
# draws, so the text is rebuilt from the distance object's own two points. In the session data,
# entry[5][2][0][1] is the object's state 0 coordinate list (names entry, object, states, Coord).
entry = next(n for n in cmd.get_session(name)["names"] if n and n[0] == name)
measured = entry[5][2][0][1]
p, q = measured[:3], measured[3:]
length = sum((p[i] - q[i]) ** 2 for i in range(3)) ** 0.5
digits = int(cmd.get("label_distance_digits", name))
# The bond's direction on screen: camera axis j takes model axis i with weight view[3 * i + j].
view = cmd.get_view()
d = [q[i] - p[i] for i in range(3)]
bx, by = (sum(d[i] * view[3 * i + j] for i in range(3)) for j in range(2))
emit({
    "length": (x * x + y * y) ** 0.5,
    "z": z,
    "text": f"{length:.{digits}f}",
    "expected_text": f"{cmd.get_distance('ts and index 1', 'ts and index 5'):.2f}",
    "perpendicular": abs(x * by - y * bx) / (bx * bx + by * by) ** 0.5,
})
"""


def test_label_text_and_offset(tmp_path: Path) -> None:
    r = probe(tmp_path, BODY_LABEL)
    assert r["length"] == pytest.approx(1.5, abs=0.01), r
    assert r["z"] == 1.75, r
    assert r["text"] == r["expected_text"], r
    assert r["perpendicular"] > 0.1, r


BODY_ELEMENTS = """
G["define_colours"](cmd)
mismatches = []
expected = {}
for elem in ("Fe", "Se", "Mg"):
    cmd.pseudoatom(f"clean_{elem}", elem=elem)
    cmd.color("atomic", f"clean_{elem}")
    colour = []
    cmd.iterate(f"clean_{elem}", "colour.append(color)", space={"colour": colour})
    atomic = tuple(round(c, 3) for c in cmd.get_color_tuple(colour[0]))
    ours = tuple(round(c, 3) for c in cmd.get_color_tuple(f"hp_st_el_{elem}"))
    if atomic != ours:
        mismatches.append([elem, atomic, ours])
emit({"mismatches": mismatches})
"""


def test_element_colours_match_clean_pymol(tmp_path: Path) -> None:
    r = probe(tmp_path, BODY_ELEMENTS)
    assert r["mismatches"] == [], r


BODY_KEEP = """
cmd.load(DA_TS, "ts")


def shown():
    rows = {}
    cmd.iterate("ts and hydro", "rows[index] = bool(reps)", space={"rows": rows})
    return rows


style_ts("ts", hydrogens="key")
hidden_all = shown()
style_ts("ts", hydrogens="key", keep="ts and index 18")
emit({"hidden_all": hidden_all, "kept": shown(), "n_hydrogens": cmd.count_atoms("ts and hydro")})
"""


def test_style_ts_keep_shows_the_named_hydrogens(tmp_path: Path) -> None:
    r = probe(tmp_path, BODY_KEEP)
    # Every hydrogen of da_ts.xyz sits on carbon, so hydrogens=key hides all ten.
    assert r["n_hydrogens"] == 10, r
    assert not any(r["hidden_all"].values()), r
    assert [i for i, on in r["kept"].items() if on] == ["18"], r


# --- Crystal lattices ---------------------------------------------------------------------------

UBQ = DATA / "1ubq.cif.gz"

BODY_LATTICE = f"""
cmd.load({str(UBQ)!r}, "1ubq")
style_lattice = cmd.keyword["style_lattice"][0]
r = style_lattice("1ubq")
to_camera, centre = G["to_camera"], G["_centre"]
view = list(cmd.get_view())


def camera_z(name):
    return to_camera(view, centre(cmd, name))[2]


# Members of the group per PyMOL itself, and the enabled flag of the mates as PyMOL reports it.
members = cmd.get_object_list("(" + r["group"] + ")")
enabled = set(cmd.get_names("objects", enabled_only=1))
segi = []
cmd.iterate(r["mates"][0], "segi_list.append(segi)", space={{"segi_list": segi}})
emit({{
    "all_in_group": sorted(members) == sorted(r["mates"]),
    "segi": segi[0],
    "mates": r["mates"],
    "asu_z": camera_z("1ubq"),
    "disabled_z": [camera_z(m) for m in r["mates"] if m not in enabled],
    "enabled_z": [camera_z(m) for m in r["mates"] if m in enabled],
    "hidden": r["hidden"],
}})
"""


def test_lattice_on_1ubq(tmp_path: Path) -> None:
    r = probe(tmp_path, BODY_LATTICE)
    assert r["all_in_group"]
    assert len(r["segi"]) == 8
    assert r["disabled_z"]
    assert r["enabled_z"]
    assert len(r["disabled_z"]) == len(r["hidden"])
    assert all(z - r["asu_z"] > 5 for z in r["disabled_z"])
    assert all(z - r["asu_z"] <= 5 for z in r["enabled_z"])


BODY_IFACE = f"""
cmd.load({str(UBQ)!r}, "1ubq")
style_lattice = cmd.keyword["style_lattice"][0]
r = style_lattice("1ubq", "interface")
rows = interactions("1ubq_iface_asu", "1ubq_iface_mate", quiet=1)
emit({{"mate": r["mate"], "rows": rows}})
"""


BODY_IFACE_CHARGES = f"""
cmd.load({str(UBQ)!r}, "1ubq")
style_lattice = cmd.keyword["style_lattice"][0]
r = style_lattice("1ubq", "interface")
before = interactions("1ubq_iface_asu", "1ubq_iface_mate", quiet=1)
cmd.alter("polymer.protein and ((resn ASP and name OD2) or (resn GLU and name OE2))", "formal_charge=-1")
cmd.alter("polymer.protein and ((resn LYS and name NZ) or (resn ARG and name NH2))", "formal_charge=1")
rows = interactions("1ubq_iface_asu", "1ubq_iface_mate", quiet=1)
emit({{"mate": r["mate"], "before": before, "rows": rows}})
"""


def test_interface_table_with_charges_has_a_salt_bridge(tmp_path: Path) -> None:
    r = probe(tmp_path, BODY_IFACE_CHARGES, timeout=300)
    # The default pick counts polymer atoms only, so the waters of 1UBQ do not move it to another mate.
    assert r["mate"] == "1ubq_m03000000"
    assert not [row for row in r["before"] if row["class"] == "salt_bridge"]
    bridges = [row for row in r["rows"] if row["class"] == "salt_bridge"]
    assert any(
        "1ubq:A/LYS 6/NZ" in row["atoms1"] and any(a.startswith("1ubq_m03000000:A/GLU 51/") for a in row["atoms2"])
        for row in bridges
    )


def test_interface_table_names_both_objects(tmp_path: Path) -> None:
    r = probe(tmp_path, BODY_IFACE, timeout=300)
    assert r["mate"]
    assert r["rows"]
    assert all(a.split(":")[0] in ("1ubq", r["mate"]) for row in r["rows"] for a in row["atoms1"] + row["atoms2"])
    assert {a.split(":")[0] for row in r["rows"] for a in row["atoms1"] + row["atoms2"]} == {"1ubq", r["mate"]}


BODY_TWO_SURFACES = """
cmd.load(M17, "1m17")
style_surface("1m17")
style_surface("1m17", carve="resn AQ4", name="pocket")
before = sorted(cmd.get_names("all"))
style_reset(quiet="1")
emit({"before": before, "after": sorted(cmd.get_names("all"))})
"""


def test_two_named_surfaces_coexist_and_reset(tmp_path: Path) -> None:
    r = probe(tmp_path, BODY_TWO_SURFACES, timeout=300)
    assert "1m17_surf" in r["before"], r
    assert "pocket_surf" in r["before"], r
    assert "pocket_carve" in r["before"], r
    for name in ("1m17_surf", "pocket_surf", "pocket_carve"):
        assert name not in r["after"], r
