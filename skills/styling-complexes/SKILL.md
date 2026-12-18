---
name: styling-complexes
description: Use when making a figure of a protein-ligand complex in PyMOL - binding-site figures, pocket views, ligand close-ups for a paper, bridging waters in a figure, or a series of aligned complexes shown side by side.
---

# Styling complexes

## Overview

`style_complex` turns a prepared protein-ligand scene into a binding-site figure in one call: grey cartoon, grey pocket carbons, an accent colour on the ligand, white hydrogens, the bridging waters shown and the rest hidden, and the view framed on the ligand. It records every change, so `style_clear` undoes it. Use it rather than colouring, hiding and framing by hand.

A request from the user overrides any default here.

## Prerequisites

- **The scene from `using-pymol`:** bond orders, polar hydrogens, the `byres` site selection, sticks, the side-chain helper. `style_complex` never hides backbone atoms and never changes which hydrogens are shown, so that display stays as `using-pymol` built it.
- **`styling-core`:** its rules apply here (ray-traced preview of about 600 px, `style_render` for the file, `style_reset` and `style_clear` to undo). Read it for the core commands.
- **Load the script** from the core skill (the path is relative to this skill's directory): `run <skill dir>/../styling-core/scripts/pymol_styling.py`. Loading again keeps the session record.

## Workflow

Commands go through `do`, one per line. `lig` and `site` are the `using-pymol` selections.

1. `view 1, store` if the user may want the current camera back; framing moves it and nothing restores it.
2. `style_scene` for the publication look (see `styling-core`).
3. `style_complex lig`. It prints the cartoon transparency it chose and why, the ligand's accent, the number of bridging waters and of site residues.
   - `site=` defaults to the protein residues within 4 Å of the ligand (`byres (polymer.protein within 4 of lig) and not lig`). `lig` must lie in one object; `site` may span objects.
   - `chains=1` colours the cartoon by chain from `palette` (default `Light`) instead of grey.
   - `frame=1` (default) runs `style_frame lig, mode=site` with its default image size of 900 x 640 px: the front clip plane goes 3 Å in front of the ligand and the back one 12 Å behind it, and cartoon the front plane cuts shows grey cut faces (`ray_interior_color`, set by `style_scene`). `style_complex` takes no width or height. `frame=0` keeps your view.
   - `transparency=auto` (default) sets `cartoon_transparency 0.35` when the framed view leaves more than 30% of the ligand covered; otherwise 0. A ligand atom counts as covered when a protein backbone atom (N, CA, C or O of the ligand's object, pocket residues included, as the cartoon draws them) that the view keeps (inside the image and between the clip planes, so backbone in front of the 3 Å front plane does not count) lies within 1.5 Å of it on screen and nearer the camera. This is not the share `style_frame` prints, which leaves the pocket out. The size of the site does not count. With `frame=0`, `auto` gives 0. `transparency=0` or another number from 0 to 1 sets it directly.
4. **Re-frame for the final image size** unless the final image is 900 x 640 px: `style_frame lig, mode=site, width=<w>, height=<h>`, after `style_complex` and before the preview and `style_render`. Framing depends on the aspect, so without this the image can get wide borders or clip the site.
   - `<w>` and `<h>` are the final image's pixels: 1200 and 1200 for `size=cell_ga`, 975 and 525 for `size=acs_toc` at 300 dpi, or the `width` and `height` you give `style_render`, converted to pixels at `dpi` when given in `in` or `mm`.
   - A render that keeps the window aspect (no `size`, which renders `acs1`, or `acs2`, `nature1`, `nature2`, or a `width` or `height` alone) gets the viewport size from `get_viewport`.
   - The re-frame turns to the same view. The covered share it prints is `style_frame`'s own, by the nearby backbone outside the pocket, so it can differ from the share `style_complex` printed. It does not change the transparency: `style_complex` chose that at its 900 x 640 framing, and `style_frame` never sets it.
   - Skip this step after `frame=0`.
5. `interactions` as needed (`highlighting-interactions`), before or after styling. Each command undoes only its own changes, in either order.
6. Preview with a ray-traced `screenshot` of about 600 px, then `style_render <out>`.
7. Undo with `style_clear <obj>` (one object) or `style_reset` (everything).

## Rules

- **One accent per ligand.** Several ligands styled in turn (`style_ligand` on each, or `style_complex` on each) get different Okabe-Ito accents, never a red/green pair. Do not recolour ligands meant to be told apart in red and green.
- **Transparency costs stick outlines; say so when you use it.** In `ray_trace_mode 1` a transparent cartoon also removes the outlines of opaque sticks in front of it, and no transparency setting brings them back. When `style_complex` prints a transparency above 0, or you set one, tell the user that the cartoon is transparent and that sticks in front of it may lose their outlines, and check the ray-traced preview. If the user prefers outlines, rerun with `transparency=0`.
- **Bridging waters are shown, not graded.** `style_complex` shows a water as a red sphere when its O is within 3.3 Å of an N or O of the ligand and of an N or O of the site, and hides every other water in the objects that hold the ligand and site. To say how good each bridge is, run `interactions lig, site, classes=default+water_bridge` and report from its table.
- **A series compares like with like.** For aligned complexes run `style_scene ortho=1` first, then `style_grid <obj1> <obj2> ...`, which turns on `grid_mode`, sets the camera orthographic, colours every object the same way and gives them one view. Use the same `size` and the same view for every image of a series.

## Quick reference

| Goal | Command |
|---|---|
| Load | `run <skill dir>/../styling-core/scripts/pymol_styling.py` |
| Binding-site figure | `style_complex lig` |
| Chains in colour | `style_complex lig, chains=1, palette=Tint` |
| Keep the cartoon opaque | `style_complex lig, transparency=0` |
| Keep the current view | `style_complex lig, frame=0` |
| Re-frame for `size=cell_ga` | `style_frame lig, mode=site, width=1200, height=1200` |
| Another accent | `style_ligand lig, accent=hp_st_accent_3` |
| Grade the bridging waters | `interactions lig, site, classes=default+water_bridge` |
| Aligned series | `style_scene ortho=1`, then `style_grid obj1 obj2 obj3` (`chains=1` for chain colours) |
| Render | `style_render /path/figure.png` |
| Undo | `style_clear <obj>` or `style_reset` |

`style_complex` arguments and defaults: `lig`, `site=` (residues within 4 Å), `chains=0`, `palette=Light`, `transparency=auto`, `frame=1`, `quiet=0`. `style_grid` arguments: `objs` (names separated by spaces), `chains=0`.

## Common mistakes

| Mistake | Result | Fix |
|---|---|---|
| Hiding `name C+N+O` by hand to tidy the pocket | Backbone atoms that take part in an interaction disappear, undoing the overrides `using-pymol` and `interactions` set | Leave the backbone to the side-chain helper and `interactions`; `style_complex` never hides it |
| `style_render` at a size other than 900 x 640 px straight after `style_complex` | The site is framed for 900 x 640: wide borders, or the pocket cut off at the edges | `style_frame lig, mode=site, width=<w>, height=<h>` with the final image size, then render |
| A transparent cartoon without telling the user | Sticks in front of it lose their outlines, unexplained | Say that the cartoon is transparent and costs those outlines, or use `transparency=0` |
| Choosing bridging waters with your own cutoff, or showing every water | Waters that do not bridge, or a crowded figure | `style_complex` shows the bridging ones; grade them with `interactions ... classes=default+water_bridge` |
| Colouring with built-in names (`red`, `grey70`, `tv_orange`) | A startup script may have redefined them, and `style_clear` does not track them | Let `style_complex` colour, or use the `hp_st_` names |
| Comparing a series with different views, sizes or settings | Differences come from the styling, not the structures | `style_scene ortho=1`, `style_grid`, the same `size` for each render |
| Two ligands in red and green | Not readable for many colour-blind readers | Let `style_ligand` choose the accents |
| `delete` or `scene recall` to undo styling | Settings and records stay behind | `style_clear <obj>` or `style_reset` |
