---
name: styling-surfaces
description: Use when making a figure of a molecular surface in PyMOL - protein or binding-pocket surfaces, carved or cut-away pocket surfaces, hydrophobicity colouring (YRB), electrostatic potential surfaces, APBS, ESP maps or QM potential cubes on a density isosurface, or ambient occlusion on a surface.
---

# Styling surfaces

## Overview

`style_surface` draws a surface of the whole polymer on a heavy-atom copy of the object, coloured by hydrophobicity (YRB), plain or by chain, and optionally carved around a pocket. `style_esp` colours that surface by electrostatic potential, from APBS or from a map you loaded. Both record every change, so `style_clear` and `style_reset` undo them. Use them rather than setting carve, occlusion and ramps by hand: the hand-built versions fail in the ways listed under Common mistakes.

A request from the user overrides any default here.

## Prerequisites

- **The scene from `using-pymol`**, when the figure shows a ligand or side chains next to the surface.
- **`styling-core`:** its rules apply here (ray-traced preview of about 600 px, `style_render` for the file, `style_reset` and `style_clear` to undo). Read it for the core commands.
- **Load the script** from the core skill (the path is relative to this skill's directory): `run <skill dir>/../styling-core/scripts/pymol_styling.py`. Loading again keeps the session record.

## Workflow

Commands go through `do`, one per line.

1. `style_scene` for the publication look (see `styling-core`).
2. `style_surface <obj>`. It creates `<obj>_surf`, a copy of `(<obj>) and polymer and not hydro` with only the surface shown, so the curvature is that of the whole protein whatever you carve. Ligands, waters and hydrogens are not in the copy; show them from the original object. The original object's representations are not changed, so hide its own surface or cartoon if they get in the way. It prints nothing and returns the surface's name.
   - `scheme=yrb` (default), `plain` (light grey `hp_st_surface`) or `chains` (the `Light` chain palette; there is no palette argument).
   - `carve=<sel>` shows only the surface within `cutoff` (default 7 Å) of `<sel>`. The command makes the named selection `<obj>_carve` from `<sel>` and points `surface_carve_selection` at it.
   - `ligand=<sel>` runs `style_ligand` on that ligand after colouring, so its accent is chosen against the surface colours. Without it no ligand is recoloured; the carve selection is not taken to be a ligand.
   - It always sets `two_sided_lighting 1` on the surface: the back faces of a carved surface render black without it.
   - `ao=10` (default) turns on ambient occlusion (`ambient_occlusion_mode 1`, `ambient_occlusion_scale 10`); `ao=0` turns it off. Both are global settings, so they apply to the whole scene and only `style_reset` restores them.
   - `transparency=` 0 to 1 (default 0); 0.2 to 0.4 suits a surface over a ligand. Like a transparent cartoon, it costs the outlines of sticks in front of it; say so when you use it.
   - `cavities=1` shows only pockets and tunnels (`surface_cavity_mode 1`).
   - `name=` replaces `<obj>` in the output names and keys the run: a re-run replaces only the outputs made under the same `name=`, and runs under different names coexist. `style_surface 1m17` then `style_surface 1m17, name=pocket` leaves both `1m17_surf` and `pocket_surf`. A `style_esp` re-run under the same name replaces that name's map, ramp and isosurface. A `style_esp` run that would delete a map another name's ramp still uses is refused; re-run that name with another map first.
3. `style_esp <obj>` for an electrostatic figure. It colours `<obj>_surf`, first creating it as `style_surface <obj>, scheme=plain` would when it does not exist, and prints `style_esp: range ±5 kT/e`.
   - `source=apbs` (default) saves the polymer heavy atoms of `<obj>`, runs `pdb2pqr30 --ff=AMBER --apbs-input --keep-chain` and `apbs` (found next to PyMOL's Python, then on `PATH`) and loads the map as `<obj>_esp_map`. Ligands and waters are not in the calculation. EGFR (1M17) took about 10 s and gave a map of about 7 million points. A missing tool raises `style_esp: <tool> not found`; a failure or a run longer than 300 s raises an error ending with the tool's last 20 lines. Either way nothing is left behind.
   - `source=map, map=<name>` colours by a map you loaded, for example a QM potential cube. With `density=<map>` it draws the `iso` (default 0.002) isosurface of the density map as `<obj>_esp_iso` and colours that instead of the surface: the usual small-molecule ESP figure. Maps named by `map=` and `density=` are only read; styling never changes or deletes them.
   - `range=5` is symmetric about zero, in kT/e for APBS. For `source=map` it is in the map's own units, but the printed line always says `au`; give the caption the map's real units.
   - `ramp=rwb` (default) or `rainbow`. The ramp is `<obj>_esp_ramp`. It sets `surface_color` to the ramp and `surface_ramp_above_mode 1`, so the colour is read one solvent radius out, where a ligand atom would sit.
   - The ramp object is left disabled, so PyMOL's colour bar, whose labels render garbled, stays out of the image; give the range in the caption instead. `enable <obj>_esp_ramp` shows the bar.
4. `style_frame <focus>, width=<w>, height=<h>` (see `styling-core`), after `style_surface`, with the final image size. With a carved surface, framing then keeps the carved surface's near side whole, where the usual front plane 3 Å in front of the focus would slice it.
5. Preview with a ray-traced `screenshot` of about 600 px, then `style_render <out>`.
6. Undo with `style_clear <obj>` (that object's surface, carve, map, ramp and settings) or `style_reset` (everything, the global occlusion settings included).

Running either command again under the same name replaces its previous output; an empty `name=`, or one equal to the object, counts as no name. A name it would create that already belongs to something else is refused with `'<name>' exists and was not created by styling; rename it or pass name=`.

## Rules

- **One `range` across a series.** Give every figure of a series the same `range`, and put it in the caption. For APBS quote the printed line (`±5 kT/e`). For `source=map` write the number with the map's own units: the printed `au` is right only for a map you know is in atomic units. A range chosen per figure makes the colours incomparable.
- **`rwb` for proteins, `rainbow` for small-molecule ESP.** `rwb` (red negative, white zero, blue positive) is the convention for protein surfaces. `rainbow` (red, yellow, green at zero, cyan, blue, the Spartan order) is what chemists expect on a small-molecule density isosurface.
- **Ambient occlusion scale 10 on carved surfaces.** Occlusion counts the carved-away atoms, so PyMOL's default scale of 25 turns the cut edges black. Use the default `ao=10`, or `ao=0` for none. If the user asks for another value, use it and mention the black-edge risk once.
- **Let the commands build carves and ramps.** They create the named carve selection and build ramps from float RGB values under `hp_st_` colours, which avoids the failures below.

## YRB

YRB (Hagemans et al., 2015, Front. Mol. Biosci. 2:56) shows hydrophobic carbon in yellow and charged groups in red and blue, so hydrophobic patches and charges read at a glance. The script implements the published rules itself; the authors' script has no licence and runs `remove hydro`. Rules, applied to the heavy-atom copy in this order:

| Atoms | Colour |
|---|---|
| Asp OD1/OD2, Glu OE1/OE2 | red `hp_st_yrb_r` (1.0, 0.4, 0.4) |
| Lys NZ, Arg NE/NH1/NH2 | blue `hp_st_yrb_b` (0.2, 0.5, 0.8) |
| carbon not bonded to N or O | yellow `hp_st_yrb_y` (0.95, 0.78, 0.0) |
| everything else | near-white `hp_st_yrb_w` (0.95, 0.95, 0.95) |

His gets no charge colour, as in the paper. Backbone CA and C are bonded to N or O, so they are white. The rule reads the bonds in the model: a residue modelled as a CA atom alone has no N or O neighbour, so its CA is yellow.

## Quick reference

| Goal | Command |
|---|---|
| Load | `run <skill dir>/../styling-core/scripts/pymol_styling.py` |
| Hydrophobicity surface | `style_surface 1m17` |
| Pocket carved around a ligand, ligand re-accented | `style_surface 1m17, carve=resn AQ4, ligand=resn AQ4` |
| Plain grey surface, half transparent | `style_surface 1m17, scheme=plain, transparency=0.3` |
| Surface by chain | `style_surface 1m17, scheme=chains` |
| Pockets and tunnels only | `style_surface 1m17, cavities=1` |
| APBS electrostatics | `style_esp 1m17` |
| Same, carved | `style_surface 1m17, scheme=plain, carve=resn AQ4`, then `style_esp 1m17` |
| Wider range for a series | `style_esp 1m17, range=10` |
| QM ESP on a density isosurface | `style_esp mol, source=map, map=esp_cube, density=dens_cube, ramp=rainbow, range=0.05` |
| Undo | `style_clear 1m17` or `style_reset` |

`style_surface` arguments and defaults: `obj`, `scheme=yrb`, `carve=`, `cutoff=7`, `ao=10`, `transparency=0`, `cavities=0`, `ligand=`, `name=`. `style_esp`: `obj`, `source=apbs`, `map=`, `range=5`, `ramp=rwb`, `density=`, `iso=0.002`, `name=`.

## Common mistakes

| Mistake | Result | Fix |
|---|---|---|
| An inline expression in `surface_carve_selection` (`set surface_carve_selection, resn AQ4`) | The surface vanishes, with no error | `style_surface <obj>, carve=<sel>`, which makes the named selection `<obj>_carve` |
| `ambient_occlusion_scale 25` (`ao=25`) on a carved surface | Black cut edges: occlusion counts the carved-away atoms | `ao=10`, the default |
| A hand-built `ramp_new` with integer RGB values (`[[1, 0, 0], [1, 1, 1], [0, 0, 1]]`) | PyMOL 3.2 crashes, from Python or the command language | Write every component as a float (`1.0`), or let `style_esp` build the ramp |
| Colour names in a ramp (`[red, white, blue]`) | A startup script can redefine them; one turned `blue` pale sky and washed out the ramp | RGB float lists, or `hp_st_` names |
| YRB from the authors' original script | Its `remove hydro` deletes your hydrogens | `style_surface <obj>`, whose YRB runs on a heavy-atom copy |
| A carved surface without `two_sided_lighting` | Back faces seen through the cut render black | `style_surface` sets it on the surface |
| A different `range` per figure, or none in the caption | Colours cannot be compared, and readers cannot read the scale | One `range` for the series; in the caption, the printed line for APBS, the map's own units for `source=map` |
| Expecting `style_clear` to turn ambient occlusion off | Occlusion is global; `style_clear` restores only that object's changes | `style_reset`, or `style_surface ... ao=0` |
| Deleting the surface or map with `delete` | Settings and records stay behind | `style_clear <obj>` or `style_reset` |
| Rerunning `style_esp` after deleting the map its ramp was built from | The surface lost its colours with the map, and the rerun is refused (`the previous map ... is no longer loaded`) with nothing changed | `style_clear <obj>`, then `style_esp` again |
| Re-running `style_surface` with the same `name=` to keep the earlier surface | The rerun replaces everything made under that name | Give each surface its own `name=` |
