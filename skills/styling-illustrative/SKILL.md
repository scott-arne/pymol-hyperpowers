---
name: styling-illustrative
description: Use when making an illustrative figure in PyMOL - graphical abstracts, table-of-contents (TOC) graphics, Goodsell style, a cartoon or toon look, or illustrative figures of large assemblies drawn as spheres or surfaces.
---

# Styling illustrative

## Overview

`style_scene` has four illustrative presets besides `publication`: `goodsell`, `toon`, `rubber` and `xray`. They change only the global look (lighting, outlines, depth cue), so they combine with the chain palettes of `style_chains` and with any representation: cartoon, spheres or surface. They record their changes, so `style_scene publication` and `style_reset` bring the scene back. Use them rather than setting lighting by hand.

A request from the user overrides any default here.

## Prerequisites

- **`styling-core`:** its rules apply here (ray-traced preview of about 600 px, `style_render` for the file, `style_reset` and `style_clear` to undo). Read it for the core commands.
- **Load the script** from the core skill (the path is relative to this skill's directory): `run <skill dir>/../styling-core/scripts/pymol_styling.py`. Loading again keeps the session record.

## When to use the presets

Use one when the picture is for a reader who looks at the shape of a large assembly, not at its atoms: a graphical abstract, a TOC graphic, a cover or a talk slide. For a binding site, a ligand close-up or any figure that argues from interactions, keep `publication` (`styling-complexes`).

| Preset | Look | Settings that differ from `publication` |
|---|---|---|
| `goodsell` | Flat ambient light, black outlines, no fog | `ambient 1`, `direct 0`, `specular 0`, `reflect 0`, `depth_cue 0`, `ray_trace_disco_factor 1`, `ray_trace_depth_factor 1`, `ray_trace_gain 0.1` |
| `toon` | The `goodsell` settings with `ray_trace_mode 3`; PyMOL changes the colours it draws (see Rules) | As `goodsell`, plus `ray_trace_mode 3` |
| `rubber` | Soft, matte | `ambient 0.8`, `direct 0.2`, `specular 0`; depth cue stays on |
| `xray` | One light; on a chain-coloured sphere or surface panel it is hard to tell from `rubber` | `light_count 1`, `reflect 1`; depth cue stays on |

On a chain-coloured sphere or surface panel `goodsell` and `toon` are the clearly different looks; `rubber` and `xray` are close to each other. Say so when the user asks to choose, and offer to render two.

## Workflow

Commands go through `do`, one per line.

1. Build the scene (`using-pymol`): show spheres (`show spheres, <obj> and not solvent`) or a surface (`show surface, <obj> and not solvent`), and hide the solvent (`hide everything, solvent`). Do not `remove` atoms: `style_reset` cannot bring them back.
2. `style_scene goodsell` (or `toon`, `rubber`, `xray`).
3. `style_chains <obj>` colours each chain's carbons, cartoon and surface, and prints the colour of each chain, for example `style_chains: coloured 2 chains of <obj>: A hp_st_light_1, B hp_st_light_2` (an empty chain identifier shows as `""`). The Light palette suits `goodsell`, `rubber` and `xray`; `toon` shifts it (see Rules).
4. **For spheres, colour the whole chain.** `style_chains` colours carbons only, so spheres keep red O and blue N and the chain colours are hard to see. Colour every polymer atom of each chain with the colour it printed, one line per chain from that printed line:

   `color hp_st_light_1, <obj> and chain A and polymer`

   (use the names in the printed line, which are `hp_st_` colours; if you ran with `quiet=1` there is no line, so run it without). Leave hemes, ions and ligands in element colours; `polymer` does not select them. `style_reset` restores the original colours, because `style_chains` saved the atom colours of each chain. A surface needs none of this: `style_chains` already colours it.
5. Preview with a ray-traced `screenshot` of about 600 px, then `style_render <out>`. With `goodsell` and `toon`, `style_render` keeps the preset's outline gain of 0.1 under `outline=auto`; the other presets get the gain the image scale gives. `outline=<number>` overrides either.
6. Undo with `style_reset`, or `style_scene publication` to return only the look.

## Rules

- **`toon` does not keep palette colours.** Under `ray_trace_mode 3` PyMOL makes the colours more saturated: in a test of the Light palette on a four-chain protein, a pale blue became a strong blue, yellow became lemon and green became teal. Judge the colours in a ray-traced preview. If the user needs the exact palette colours, use `goodsell`.
- **Keep depth cue off with flat lighting.** `goodsell` and `toon` set `depth_cue 0`. Turning it back on fades the far parts toward the background, which flat lighting has no shading to balance.
- **Say it is an illustration.** Do not use these presets for a figure whose purpose is to show interactions or exact colours.

## Quick reference

| Goal | Command |
|---|---|
| Load | `run <skill dir>/../styling-core/scripts/pymol_styling.py` |
| Goodsell look | `style_scene goodsell` |
| Cartoon (toon) look | `style_scene toon` |
| Soft matte look | `style_scene rubber` |
| One-light look | `style_scene xray` |
| Chain colours | `style_chains <obj>` (prints the chain and colour of each chain) |
| Chain-coloured spheres | `color <colour>, <obj> and chain <X> and polymer`, one line per chain |
| Render | `style_render <out>, size=acs_toc` |
| Back to the paper look | `style_scene publication` |
| Undo everything | `style_reset` |

## Common mistakes

| Mistake | Result | Fix |
|---|---|---|
| Expecting exact palette colours under `ray_trace_mode 3` (`toon`) | The colours come out more saturated, and some hues shift (green toward teal) | Check the ray-traced preview; use `goodsell` for exact colours |
| Chain-coloured spheres after `style_chains` alone | Carbons take the chain colour, but N and O stay blue and red, so the chains do not read | `color <colour>, <obj> and chain <X> and polymer` for each chain, with the colour `style_chains` printed for that chain |
| Colouring spheres with `polymer` and expecting ligands to follow | Hemes, ions and ligands are not polymer and keep element colours | That is intended; colour them by hand if the user wants |
| Turning `depth_cue` on under `goodsell` or `toon` | Far parts fade; flat lighting has no shading to carry the depth | Leave it at 0 |
| Judging the look from an OpenGL screenshot | No outlines, and the `toon` colours do not show | `screenshot` with `ray=true` at about 600 px |
| An illustrative preset for a binding-site figure | Flat lighting hides the contacts and depth that the figure argues from | `publication` (`styling-complexes`) |
| Setting `ray_trace_mode` or the light by hand to get the look | The settings are not recorded, so `style_reset` leaves them | `style_scene <preset>` |
