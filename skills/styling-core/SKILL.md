---
name: styling-core
description: Use when making a publication figure or styling a figure in PyMOL - figure styling, rendering or ray tracing an image for a paper, outlines, chain colour palettes, colour-blind-safe colours, framing or fitting the view, journal figure sizes (ACS, Nature, Cell), or focal blur and depth of field.
---

# Styling core

## Overview

A styling script ships with this skill. Its commands turn a scene into a publication figure: a scene preset for lighting and outlines, chain palettes and ligand accents, framing, and a ray-traced export at journal sizes. Every change it makes is recorded in the session, so `style_reset` and `style_clear` put the scene back. Use these commands instead of setting lighting, outlines and colours by hand: the script records each original value before it changes it, so the scene can be put back.

Load it through `do` (the path is relative to this skill's directory):

`run <skill dir>/scripts/pymol_styling.py`

Loading it again re-registers the commands and keeps the session record, so it is safe to run in every turn. The domain skills (`styling-complexes` and the other `styling-` skills) load the same script.

## Rules every styling skill states

- **Build the scene with `using-pymol` first:** bond orders, polar hydrogens, the `byres` site, sticks. Run `interactions` (`highlighting-interactions`) before or after styling as needed; each undoes only its own changes.
- **Preview with a ray-traced screenshot of about 600 px:** `screenshot` with `ray=true`, for example 600 x 400. An OpenGL screenshot never shows outlines: PyMOL draws them only in the ray tracer.
- **A request from the user overrides any default here.**

## Workflow

Commands go through `do`, one per line.

1. **Scene:** `style_scene` applies the `publication` preset: white background, RGB colour space, black outlines (`ray_trace_mode 1`), soft lighting, depth cue. `style_scene ortho=1` gives an orthographic camera for aligned comparisons; `fov` sets the perspective angle (default 20). Both are written on every call, so `style_scene` without them returns to perspective at 20 degrees. The other presets (`goodsell`, `toon`, `rubber`, `xray`) are illustrative looks; use them only when the user asks for one.
2. **Colours:** `style_chains <obj>` colours each chain's carbons, cartoon and surface from a palette (Light by default). `style_ligand <sel>` gives a ligand's carbons an accent that stands out from every colour styling has put on screen, and a stick radius of 0.22. Several ligands styled in turn get different accents.
3. **Secondary structure (optional):** `style_tidy_ss <sel>` turns helices and strands shorter than 4 residues into loop, for a cleaner cartoon.
4. **Framing:** `style_frame <focus>` turns the camera to the view that hides least of the focus, then fits it (`mode=site`, the default: the focus plus 4 Å, with the front clip plane 3 Å in front of the focus and the back one 12 Å behind it) or the whole object (`mode=overview`, which fits with `style_fit`, so no second fit is needed). The site's front plane removes foreground that would hide the focus. When the object holding the focus has a carved `style_surface` surface, the front plane goes 1 Å in front of the carved surface instead, if that is nearer, so the surface's near side stays whole (`styling-surfaces`). Where it cuts a cartoon, the cut faces show `ray_interior_color`, which every `style_scene` preset sets to light grey (`hp_st_gray70`); without `style_scene` they are PyMOL's black. `style_frame` prints the share of the focus covered by the nearby backbone outside the focus's pocket, as its search scored the chosen turn, before the front plane removes any of that backbone. To fit a selection without turning, use `style_fit <sel>, <width>, <height>`: it fits the selection's projected extent to the image, where `zoom` leaves wide borders. Give both commands the width and height of the final image, or the viewport size when the render keeps the window aspect; their defaults (900 and 640) may not match it. `style_complex frame=1` frames at those defaults, so for any other final size run `style_frame` again with that size before rendering (`styling-complexes`).
5. **Preview:** a ray-traced `screenshot` of about 600 px. Look at outlines, colours and borders before rendering.
6. **Render:** `style_render <out>` ray-traces a PNG and never loads it into the session. Give `out` as an absolute path; a relative one resolves against PyMOL's working directory. With no size it renders `acs1` (3.33 in at 300 dpi, 999 px wide) with the window aspect. For the render only, it sets:
   - the outline gain (`ray_trace_gain`) from the image scale in Å per pixel, so outlines stay a sensible width at overview and at close range (`outline=auto`; with the `goodsell` or `toon` preset it keeps the preset's 0.1). `outline=<number>` (0 to 1) sets the gain yourself;
   - the loop radius (`cartoon_loop_radius`) from the same image scale, so thin loops are not drawn as all outline at overview scale. It never goes below the session's own value and leaves loops alone at close range;
   - `cartoon_sampling 14` and `surface_quality 1`, and with `transparent=1` a transparent background.

   All of these return to their earlier values after the render, also when it fails. The preview screenshot does not get them, so in an overview the preview's loops can look darker than the render's.
7. **Undo:** `style_clear <obj>` undoes the styling of one object and deletes the objects styling made from it. `style_reset` undoes every styling change in the session, global settings included. Neither touches the objects and backbone overrides of `interactions`; `interactions_clear` removes those.

A rerun of a styling command replaces only the outputs made under the same `name=`; runs under different names coexist. Between named runs the atom colours and radii, the object settings, the unit cell and the enabled flag stay shared, and the last run wins.

Store the view first (`view 1, store`) when the user may want the old camera back: framing commands move the camera and nothing restores it.

## What reset restores and what it does not

| Restored by `style_reset` (and, for one object, `style_clear <obj>`) | Not restored |
|---|---|
| Global settings the commands changed, colour space and background (`style_reset` only) | The camera: `style_frame`, `style_fit` and `style_complex` leave the view and clip planes where they put them. Store it first with `view 1, store`, recall with `view 1` |
| Object settings (`cartoon_transparency`, `stick_radius` set per object, and so on) | Named colours: the `hp_st_` colours stay defined, because PyMOL cannot delete a single colour. They do nothing until used |
| Atom colours, `vdw`, `ss` and representations, enabled flags, a shown unit cell | Anything you changed by hand that no styling command changed |
| Objects and selections the commands created (deleted) | |

The record lives in the session, so it survives saving and loading a `.pse`; `style_reset` works on a loaded session. `reinitialize` deletes the objects and the `hp_st_` colours but not the record, so the next styling command (or loading the script) defines the colours again and starts an empty record: nothing styled before a `reinitialize` can be reset afterwards.

## Palettes

| Palette | Colours | Colour-blind safe | Use |
|---|---|---|---|
| `Light` (default) | 8 | yes (Paul Tol "light") | pale, readable under black outlines |
| `Tint` | 7 | yes (Okabe-Ito blended 50% with white) | pale, an alternative to Light |
| `Muted` | 9 | not one of the colour-blind choices here (Paul Tol "muted") | darker colours, when the user wants them; use Light or Tint when colour-blind safety matters |
| `Bright` | 8 | no (Ferla's set from `pretty.py`) | only when the user asks for it |

More chains than palette colours repeat the palette, and `style_chains` names the repeated chains. Say so when that happens. Ligand accents are Okabe-Ito colours, so two ligands never get a red/green pair.

The script defines every colour it uses under an `hp_st_` name. Use those names (for example `hp_st_gray70`, `hp_st_accent_1`) when you colour by hand: startup scripts can redefine built-in names, and one turned `blue` pale sky.

## Focal blur

`style_blur <out>, focus=<sel>` makes a depth-of-field image: it averages frames taken from a small spiral of camera turns about the focus, so the focus stays sharp and the rest blurs. Some readers find it helpful and others distracting. Offer it; ask the user before using it; never apply it unasked.

- It estimates the total time from the first frame and stops with an error when the estimate exceeds `budget` (default 300 s). 24 ray-traced frames at 900 x 640 took about 14 s.
- `preview=1` makes the frames without ray-tracing, for a quick check of the blur.
- The view and the light are restored and the frames deleted, also on error. The image is never loaded into the session.

## Quick reference

| Command | Arguments (defaults) | Does |
|---|---|---|
| `run <skill dir>/scripts/pymol_styling.py` | | Load or reload; keeps the record |
| `style_scene` | `preset=publication`, `ortho=0`, `fov=20`, `quiet=0` | Global look; presets `publication`, `goodsell`, `toon`, `rubber`, `xray` |
| `style_chains <obj>` | `palette=Light`, `quiet=0` | Colour chains: `Light`, `Muted`, `Tint`, `Bright` |
| `style_ligand <sel>` | `accent=` (chosen), `radius=0.22`, `quiet=0` | Accent the ligand's carbons; `accent=hp_st_accent_1` to `hp_st_accent_7` |
| `style_tidy_ss <sel>` | `min_len=4` | Short helices and strands to loop |
| `style_frame <focus>` | `mode=site`, `context=` (nearby backbone), `buffer=4`, `width=900`, `height=640`, `quiet=0` | Clearest view, fitted; prints the covered share |
| `style_fit <sel>` | `width=900`, `height=640`, `margin=0.06` | Fit the projected extent, keeping the direction |
| `style_render <out>` | `size=`, `width=`, `height=`, `dpi=300`, `transparent=0`, `outline=auto` | Ray-traced PNG; sizes `acs1`, `acs2`, `acs_toc`, `nature1`, `nature2`, `cell_ga`, or `width`/`height` in px, `in` or `mm` |
| `style_blur <out>` | `focus=`, `aperture=2.5`, `samples=24`, `budget=300`, `preview=0`, `width=`, `height=` | Focal blur, only when the user agrees |
| `style_clear <obj>` | `quiet=0` | Undo one object's styling |
| `style_reset` | `quiet=0` | Undo all styling |

Journal sizes: `acs1` 3.33 in wide, `acs2` 7 in, `acs_toc` 3.25 x 1.75 in, `nature1` 89 mm, `nature2` 183 mm, `cell_ga` 1200 x 1200 px. A missing height keeps the window aspect. `size` cannot be combined with `width` or `height`.

## Common mistakes

| Mistake | Result | Fix |
|---|---|---|
| Judging outlines from an OpenGL screenshot | No outlines in the picture, whatever the settings | `screenshot` with `ray=true` at about 600 px |
| `zoom` to frame an elongated complex | Wide empty borders | `style_fit <sel>, <width>, <height>`, or `style_frame` |
| A fixed `ray_trace_gain`, or loops left thin, at overview scale | Loops turn black: a 0.2 Å loop is about 2 px wide at a 999 px overview, and the outline fills it | Render with `style_render outline=auto`, which sets the gain and the loop radius from the image scale for the render only |
| Writing the final image with the `render` tool or `png` | None of the render-only settings: outline gain, loop radius, sampling | `style_render <out>` |
| `cartoon_transparency` on a cartoon in front of sticks | In `ray_trace_mode 1` a transparent cartoon also removes the outlines of opaque sticks in front of it; no transparency setting brings them back | Leave the cartoon opaque, or use transparency and tell the user it costs those outlines; check the ray-traced preview |
| Colouring with built-in names like `blue` or `gray70` | A startup script may have redefined them | Use the `hp_st_` names |
| `delete` to remove styling output | The object goes, but the settings, colours and representations styling changed stay changed | `style_clear <obj>` or `style_reset` |
| Applying focal blur unasked | A contentious effect the user did not choose | Offer it and wait for a yes |
| Expecting `style_reset` to bring back the view | The camera stays where framing left it | `view 1, store` before framing |
