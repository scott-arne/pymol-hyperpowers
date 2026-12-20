---
name: styling-lattices
description: Use when making a figure of crystal packing in PyMOL - crystal packing, symmetry mates, the asymmetric unit, the unit cell, crystal contacts, or the interface between two molecules of a crystal lattice.
---

# Styling lattices

## Overview

`style_lattice` shows an object with its crystal-symmetry mates, either as a cutaway of the packing or as one packing interface. It makes the mates with `symexp`, groups them, colours them by symmetry operator and tags each with its operator code so that selections can name it. It records its changes, so `style_clear` and `style_reset` undo them. Use it rather than `symexp` and `disable` by hand: the hand-built versions fail in the ways listed under Common mistakes.

A request from the user overrides any default here.

## Prerequisites

- **An object with crystal symmetry**, for example `fetch 1ubq`. An object without it is refused: `'<obj>' has no crystal symmetry`.
- **`styling-core`:** its rules apply here (ray-traced preview of about 600 px, `style_render` for the file, `style_reset` and `style_clear` to undo). Read it for the core commands.
- **Load the script** from the core skill (the path is relative to this skill's directory): `run <skill dir>/../styling-core/scripts/pymol_styling.py`. Loading again keeps the session record.
- **`highlighting-interactions`,** for the interface table: `run <skill dir>/../highlighting-interactions/scripts/pymol_interactions.py`.

## Workflow

Commands go through `do`, one per line.

1. `style_scene` for the publication look (see `styling-core`). The camera is not restored by `style_clear`; `view 1, store` first when the user may want the old view back.
2. `style_lattice <obj>` makes the mates `<obj>_m<code>` in the group `<obj>_mates`, where `<code>` is the two-digit operator and three cell offsets that `symexp` gives (for example `0300-1-1`). It colours the ASU `hp_st_asu` and each mate by its operator, shows the unit cell in grey (cutaway modes), and returns `mates`, `hidden`, `mate` and `group`.
   - `mode=cutaway_surface` (default) draws the ASU and mates as surfaces; `mode=cutaway_cartoon` draws cartoons. Both disable the mates more than 5 Å nearer the camera than the ASU, so the ASU is not hidden behind its neighbours. They set `ray_trace_disco_factor 0.3` and `depth_cue 1`.
   - `mode=interface` shows the ASU and one mate with the residues of their contact (`byres` within 4.5 Å) as sticks, and frames them. `mate=<name>` picks the mate; without it, the mate with most polymer atoms within `cutoff` of the ASU's polymer atoms (waters and ligands do not count). It creates the selections `<obj>_iface_asu` and `<obj>_iface_mate` and prints the steps to run next (charges, then `interactions`).
   - `cutoff=4` is the reach in Å within which `symexp` makes mates. `symexp` reaches only one cell either way, so there is no larger supercell.
   - `cell` defaults to empty: the unit cell is shown for the cutaway modes and hidden for `interface`, where its edges cross the close-up. `cell=1` or `cell=0` overrides either way. When the cell is off it stays shown only if it was shown before any styling command touched the object.
   - `name=` replaces `<obj>` in the output names. To draw a second set of mates, pass another `name=`.
3. Turn the scene to the final view, then run `style_lattice` again. The cutaway depends on the view: mates are disabled by their position relative to the camera, so after turning, the wrong ones are hidden. A re-run under the same `name=` replaces the previous mates.
4. For a packing interface, first set formal charges if they are not set: the two `alter` lines of `using-pymol` (Adding polar hydrogens) on `polymer.protein` reach the mates too. Then run the command the interface mode printed, `interactions <obj>_iface_asu, <obj>_iface_mate` (see `highlighting-interactions`). With selections in two objects, each label in the table starts with the object name (`<obj>:` or `<obj>_m<code>:`).
5. Preview with a ray-traced `screenshot` of about 600 px, then `style_render <out>`.
6. Undo with `style_clear <obj>` (the mates, group, selections and settings) or `style_reset` (everything).

A name it would create that already belongs to something else is refused with nothing changed; rename the other object or pass `name=`.

## Rules

- **Crystal contacts are not biological interfaces.** Contacts between mates come from how the molecules packed, and most are not assemblies that exist in solution. Say in the caption and in your reply which you show: a crystal contact, or an interface the user has reason to call biological.
- **Select an operator through `segi`.** Every mate's atoms carry the operator and cell code in `segi`, so `segi 0300-1-1` selects one operator's copy across mates, and `<obj>_m<code>` selects one mate. Use these, not coordinates, in later commands.
- **Say which cell is shown.** The mates come from the cell and its neighbours within `cutoff`; do not describe the picture as the whole crystal.
- **Run it after turning**, as the workflow says, and before the final render.

## Quick reference

| Goal | Command |
|---|---|
| Load | `run <skill dir>/../styling-core/scripts/pymol_styling.py` |
| Packing, surfaces | `style_lattice 1ubq` |
| Packing, cartoons | `style_lattice 1ubq, mode=cutaway_cartoon` |
| Wider reach, no cell | `style_lattice 1ubq, cutoff=8, cell=0` |
| Closest packing interface | `style_lattice 1ubq, mode=interface` |
| A chosen mate | `style_lattice 1ubq, mode=interface, mate=1ubq_m0300-1-1` |
| Formal charges before the interface table | the two `alter ... formal_charge` lines on `polymer.protein` in `using-pymol`, Adding polar hydrogens |
| Interface interactions | `interactions 1ubq_iface_asu, 1ubq_iface_mate` |
| After turning the scene | `style_lattice 1ubq` |
| Undo | `style_clear 1ubq` or `style_reset` |

`style_lattice` arguments and defaults: `obj`, `mode=cutaway_surface`, `cutoff=4`, `cell=` (on for cutaways, off for interface), `mate=`, `name=`.

## Common mistakes

| Mistake | Result | Fix |
|---|---|---|
| `disable <obj>_m* and segi 03*`, or another selection expression, to hide mates | `disable` takes object names, not selections, so nothing is hidden or the wrong thing is | Name each object: `disable 1ubq_m0300-1-1` |
| `enable <mate>` while `<obj>_mates` is disabled | The mate is not drawn in the GUI though it is enabled; headless checks of `get_names` still list it, so a test passes while the picture is empty | `enable <obj>_mates` first, then the mate; `style_lattice` does both |
| Keeping the cutaway after turning the scene | Mates now in front of the ASU hide it, and mates that were hidden are not needed | Run `style_lattice` again |
| A transparent grey overview of the whole lattice | The mates are hidden behind it and the figure is hard to read | Show the cutaway, or the interface |
| Renaming the chains of the copies (`alter ..., chain=...`) to tell them apart | The copies already carry the ASU's chain IDs; renaming them breaks the `chain A` selections written against those IDs, and the interactions table already tells the copies apart by object name | Select by `segi`, or by the mate's object name |
| Running `interactions` on the interface before setting formal charges | The table lacks salt bridges and cation-pi, with no warning; on the 1UBQ Lys6-Glu51 contact it shows only the two H-bonds, without the two salt bridges and the cation-pi that the charges add | Set the charges first (the `using-pymol` `alter` lines on `polymer.protein`), then run `interactions` |
| Presenting a crystal contact as the biological assembly | A reader takes a packing artefact as a complex | Name it a crystal contact in the caption, unless the user says otherwise |
| Expecting `style_clear` to restore the camera | The view stays where `style_lattice` left it | `view 1, store` before the command, `view 1, recall` after |
