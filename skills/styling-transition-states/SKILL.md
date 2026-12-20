---
name: styling-transition-states
description: Use when making a figure of a transition state or reaction mechanism in PyMOL - transition-state figures, forming and breaking bonds, partial bonds with distance labels, CYLview or HoukMol style balls and sticks, or geometries loaded from XYZ or SDF files.
---

# Styling transition states

## Overview

`style_ts` shows a small-molecule geometry as balls and sticks with Bondi radii and element colours. `ts_bond` draws each forming or breaking bond as a dashed, labelled distance and removes the bond PyMOL guessed for the pair. `ts_relabel` moves the labels off their bonds again after the molecule is turned. All three record their changes, so `style_clear` and `style_reset` undo them. Use them rather than hand-built dashes and labels: the failures are listed under Common mistakes.

A request from the user overrides any default here.

## Input

- Load an XYZ or SDF geometry with `load`, for example `load ts.xyz, ts`. PyMOL reads both; this skill does not parse Gaussian or ORCA output.
- PyMOL bonds atoms by distance. A forming bond at about 2.2 Å is not bonded, and a stretched breaking bond may still be. Ask the user for the forming and breaking atom pairs, or read them from their description of the reaction, and name each pair yourself.
- `ts_bond` needs one atom per argument and refuses an atom whose `ID` is shared within the object. XYZ atoms get unique IDs; check other formats.
- **Load the script** from the core skill (the path is relative to this skill's directory): `run <skill dir>/../styling-core/scripts/pymol_styling.py`. Loading again keeps the session record.
- **`styling-core`:** its rules apply here (ray-traced preview of about 600 px, `style_render` for the file, `style_reset` and `style_clear` to undo).

## Workflow

Commands go through `do`, one per line.

1. `style_scene ortho=1` for the publication look with an orthographic projection, so bond lengths on screen are comparable.
2. `style_ts <obj>`. It sets Bondi radii on the atoms and records the originals, shows sticks and spheres (`sphere_scale` 0.17, 0.11 for hydrogens, `stick_radius` 0.10), colours carbon grey, hydrogen white and other elements by `hp_st_el_<symbol>`, and sets `valence 0`. It prints a reminder when `orthoscopic` is off.
   - `hydrogens=all` (default) shows every hydrogen. `hydrogens=key` hides those on carbon.
   - `keep=<sel>` works only with `hydrogens=key` and shows the hydrogens in `<sel>` all the same: the transferring H, a stereocentre H, an H in a key steric contact. A `keep` that matches no atom of the object raises an error.
   - `bonds=uniform` (default) draws grey bonds; `bonds=element` draws half-bonds coloured by element.
   - `vdw_shell=1` adds `<obj>_vdw`, a copy shown as transparent full Bondi spheres. A call under the same `name=` replaces it, and a call without `vdw_shell=1` removes the shell made under that name. `name=` replaces `<obj>` in its name; to draw a second set, pass another `name=`. The shell shows every hydrogen, even with `hydrogens=key`.
3. `ts_bond <a1>, <a2>` once per forming or breaking pair, for example `ts_bond ts and index 1, ts and index 5`. It returns the distance object's name, `<obj>_ts_<n>`, in the group `<obj>_ts`.
   - `kind=forming` (default) or `breaking`.
   - `colour=0` (default) draws grey dashes; `colour=1` colours them by `kind` (blue for forming, vermillion for breaking).
   - `label=1` (default) writes the distance to two decimals, set off the bond on the side away from the molecule; `label=0` hides the label. Labels are drawn in front of the atoms (label depth 1.75, PyMOL's default), so none hides behind an atom.
   - `name=<base>` (last argument) replaces `<obj>` in both names (`<base>_ts`, `<base>_ts_<n>`); use it when the default name is taken by another object. The pairs stay recorded under `<obj>`, so `ts_relabel <obj>`, `style_clear <obj>` and `style_reset` cover them whatever the base. Running a pair again under another base draws a second pair object in that base's group and leaves the first one where it is.
   - Running it again on the same pair under the same base replaces that pair's object.
4. Turn the molecule to the final view, then `ts_relabel <obj>`. The side away from the molecule depends on the view, so labels set before turning can sit on the bonds or on atoms. It prints a note when no pairs are recorded.
5. Preview with a ray-traced `screenshot` of about 600 px, then `style_render <out>`.
6. Undo with `style_clear <obj>` (the object's radii, bonds, shell and distances) or `style_reset` (everything). Bonds `ts_bond` removed come back with their order.

## Rules

- **Name the pairs explicitly.** Do not rely on PyMOL's bonding to show which bonds are forming or breaking.
- **Offer focal blur, do not apply it.** Depth of field suits a transition state with depth, but it costs render time and changes the look. Offer `style_blur <out>, focus=<sel>` (see `styling-core`) and run it only when the user agrees.
- **Do not promise CYLview's quadrant shading.** CYLview's HoukMol preset shades spheres in quadrants; PyMOL cannot draw that. Say that the figure is in the same spirit (balls and sticks, Bondi radii, dashed partial bonds), not identical.
- **Run `ts_relabel` after every turn** that changes what the user sees, before the final render.

## Quick reference

| Goal | Command |
|---|---|
| Load | `run <skill dir>/../styling-core/scripts/pymol_styling.py` |
| Scene | `style_scene ortho=1` |
| Style a geometry | `style_ts ts` |
| Hide carbon hydrogens, keep one | `style_ts ts, hydrogens=key, keep=ts and index 18` |
| Element-coloured bonds | `style_ts ts, bonds=element` |
| Van der Waals shell | `style_ts ts, vdw_shell=1` |
| Forming bond | `ts_bond ts and index 1, ts and index 5` |
| Breaking bond, coloured, no label | `ts_bond ts and index 1, ts and index 5, kind=breaking, colour=1, label=0` |
| After turning | `ts_relabel ts` |
| Undo | `style_clear ts` or `style_reset` |

`style_ts` arguments and defaults: `obj`, `hydrogens=all`, `keep=`, `bonds=uniform`, `vdw_shell=0`, `name=`. `ts_bond`: `a1`, `a2`, `kind=forming`, `colour=0`, `label=1`, `name=`. `ts_relabel`: `obj`.

## Common mistakes

| Mistake | Result | Fix |
|---|---|---|
| Relying on PyMOL's bonding for the reacting atoms | A forming bond at 2.2 Å is missing, and a stretched breaking bond is drawn as a normal bond | `ts_bond` on every forming and breaking pair |
| Default `dist` or hydrogen-bond dashes for the partial bonds | Wrong dash size, and the atom bond stays underneath | `ts_bond`, which removes the guessed bond and sets the dash size |
| `dash_gap 0.01`, as in `pretty.py` | The dashes close into a solid line | `ts_bond`, which uses `dash_gap 0.16` |
| Turning the molecule after `ts_bond` without `ts_relabel` | Labels stay where they were for the old view and can overlap bonds or atoms | `ts_relabel <obj>` once the view is final |
| Setting `vdw` by hand with `alter` | The originals are lost, so `style_reset` cannot restore them | `style_ts`, which records them |
| Perspective projection | Bond lengths on screen are not comparable | `style_scene ortho=1` |
| `keep=` without `hydrogens=key` | Refused: `keep applies only with hydrogens=key` | Add `hydrogens=key` |
| Deleting a `ts_bond` distance with `delete` | `ts_relabel` silently drops that pair, and leaves the record of the bond it removed until `style_clear` | `style_clear <obj>` or `style_reset` |
