# Styling skills design

Date: 2026-12-17
Status: design approved section by section by the user on 2026-12-17; two Codex review rounds done, with the round 2 findings fixed afterwards at the user's direction; user review of the written spec pending.

Six new skills that tell an agent how to turn a PyMOL scene into a publication figure: a shared core (scene presets, palettes, framing, export, focal blur) and five domains (protein-ligand complexes, surfaces and electrostatics, transition states, crystal lattices, illustrative styles). One script in the core skill does the work for all six.

The design started from a brainstorm record written by another agent and was then checked against the literature and in PyMOL 3.2 (open source). Settings were rendered in a live session and the results reviewed by the user in the brainstorming companion. Where testing contradicted the record, this spec follows the test. The test renders are not committed; the values they established are recorded under each domain below.

The Python package does not change. The base spec forbids prescriptive science inside the package (`2026-11-20-pymol-hyperpowers-design.md`, Scope), so the skills and their script live under `skills/`, as `using-pymol` and `highlighting-interactions` do, and ship through the repository's Claude Code plugin.

## Decisions

- **Six skills, one shared script.** Each domain has its own SKILL.md, so an agent loads only the rules for the figure it is making, and a precise description per skill routes requests better than one broad description. All Python lives in `skills/styling-core/scripts/pymol_styling.py`; each domain SKILL.md tells the agent to load it from `../styling-core/scripts/`. Rejected:
  - one script per domain that imports the core module: PyMOL's `run` gives a script no package context, so the imports need path manipulation, and the state record would be split across modules;
  - independent per-domain scripts, each with its own state handling and undo (Codex's "capsules" approach): six copies of the same record-and-restore logic, and undo only in reverse order;
  - one skill with a reference file per domain: a single description has to trigger for six kinds of figure.
- **State model: one baseline for global settings, records per object, an owned-object list.** Many styling settings exist only globally in PyMOL (lighting, outlines, background, fog, camera mode, colour space), so the record's "object-scoped functions only" cannot hold. The first time a styling command changes a global setting it records the original value; `style_reset` restores all of them. Presets are cheap to re-apply, so switching looks means applying another preset rather than undoing one. This was the user's choice. Rejected:
  - a layered stack in which clearing any preset recomputes the globals from the remaining layers (Codex): exact undo in any order, at the cost of a transaction manager and rules for user edits made while layers are active. The single-baseline record can grow into layers later;
  - a declarative scene compiler that rebuilds the whole scene from one request (Codex): it would overwrite what `using-pymol`, `interactions` and the agent's own edits add to the same scene.
- **Every colour is defined by RGB under an `hp_st_` name, including white, black and the greys.** The user's `pretty.py` redefines PyMOL's built-in names (`blue` becomes pale sky), which washed out an ESP ramp built from `[red, white, blue]` during testing. Ramps take RGB lists, never colour names. The `hp_st_` prefix keeps styling colours apart from the interactions script's `hp_<class>` colours. PyMOL cannot delete a named colour, so these names stay in the session after `style_reset`; the reserved prefix makes that harmless. The full table is under Colours.
- **Retire `setPretty` from the user's startup.** `~/.pymolrc` loads `pretty.py` and runs `setPretty`, so every session starts in CMYK colour space, with surfaces 50% transparent and five built-in colour names changed. The core preset replaces it. The two lines are removed at the end of stage 1, after confirming with the user once more. Rejected: keeping it and having every preset defend against it, which leaves ordinary PyMOL work outside the skills with the altered names.
- **RGB output, no CMYK step.** ACS asks for RGB and warns that CMYK files may shift colour; Nature and Cell ask for RGB. `pretty.py`'s `cmd.space("cmyk")` only previews print colours. Rejected: a CMYK default.
- **The script uses only the standard library and the PyMOL API, except `style_blur`.** The repository's test environment has neither numpy nor PIL, and the pure logic (framing score, projected fit, colour distances, label offsets) needs nothing beyond 3-vectors. `style_blur` imports numpy and PIL inside the function; both ship with PyMOL. This follows the interactions script's decision.
- **Transparent cartoons are an option with a stated cost.** In `ray_trace_mode 1`, a transparent cartoon removes the outlines from the opaque sticks in front of it as well; `transparency_mode` 1 and 3, `ray_transparency_oblique`, `ray_transparency_contrast` and `ray_transparency_spec_cut` did not restore them. The user wants 0.35 when the pocket is busy or blocked or the figure is about pocket interactions, so `transparency=auto` applies it under those conditions and the skill tells the agent to mention the cost. The record's claim that transparency makes the opaque ligand "pop" is not repeated.
- **Outline thickness follows the scale.** Outlines have a fixed width in pixels: at overview zoom `ray_trace_gain 0.12` turned thin loops nearly black, and 0.04 fixed it, while at close-up zoom 0.008 and 0.12 looked the same. `style_render` computes the gain from Å per pixel. The record's fixed range (0.005–0.01) is dropped. The gain alone does not keep loops coloured at overview scale: in the 5T35 overview at 999 px (0.21 Å/px) a loop of radius 0.2 Å is about 2 px wide, mostly outline, and 75% of its pixels were dark at every gain from 0.001 to 0.6. `style_render` therefore also thickens loops for the render when the scale is coarse (added 2026-12-17 after the stage 1 live test; the user chose this over rendering overviews larger or dropping the claim).
- **Focal blur only when the user asks.** The user considers it useful but contentious, so the skill tells the agent to offer it, not apply it.
- **Transition-state input is XYZ or SDF, and the agent names the forming and breaking pairs.** PyMOL reads both formats. Rejected (user's choice): parsing Gaussian or ORCA output, with or without reading the imaginary mode to detect the bonds.
- **Lattice mates are told apart by object name in the interactions table.** Mates from `symexp` keep the ASU's chain IDs, so a table between ASU and mate printed `A/LYS 6 ... A/GLU 51` on both sides. Renaming the chains of the copies would break `chain A` selections the agent writes, so the interactions table prefixes the object name when the two sides come from different objects. This is a change to `highlighting-interactions`.
- **The four chain palettes are named Light, Muted, Tint and Bright, with Light the default.** User's choice after comparing renders of 5T35. Light and Tint are designed for colour-blind readers; Bright is the Ferla set from `pretty.py`, which is not.

## Skill files

```
skills/
  styling-core/
    SKILL.md
    scripts/pymol_styling.py     # every command for all six skills
  styling-complexes/SKILL.md
  styling-surfaces/SKILL.md
  styling-transition-states/SKILL.md
  styling-lattices/SKILL.md
  styling-illustrative/SKILL.md
```

Each SKILL.md has the same parts as the existing skills: frontmatter whose description gives triggering conditions only, an overview, the workflow, a quick-reference table, and a common-mistakes table built from the failures found in testing. Each domain skill names `styling-core` as its prerequisite and says to load the script with `run <skill dir>/../styling-core/scripts/pymol_styling.py`. Loading the script again re-registers its commands and keeps the session record.

Rules every styling skill states:

- Build the scene with `using-pymol` first; run `interactions` before or after styling as needed.
- Preview with a ray-traced screenshot at about 600 px (`screenshot` with `ray=true`). An OpenGL screenshot never shows outlines, because PyMOL draws outlines only in the ray tracer and has no silhouette setting.
- A request from the user overrides any default.

## State model

Stored in PyMOL's session storage under `cmd._pymol.session.hp_styling`, so a saved `.pse` carries it, the way the interactions record does (decision record `2026-12-17-interactions-records-live-in-the-session.md`). The record is a dict with a `version` field (1).

PyMOL's `reinitialize` deletes every object and every colour defined with `set_color`, but leaves `cmd._pymol.session` in place, so the record would outlive the session it describes (found in the stage 1 gallery, 2026-12-18: a new ligand skipped an accent held by a deleted object, and every colouring command failed with "Unknown color"). Every command therefore first checks that the `hp_st_` colours exist. When they are missing, the session was reinitialized: the command defines the colours again and replaces the record with an empty one before doing anything else. Loading a `.pse` brings back both its colours and its record, so a loaded session keeps its record.

### What is restored

| Category | Recorded as | Restored by |
|---|---|---|
| Global settings, colour space, background colour | baseline: setting name to original value, written the first time any styling command changes it, never overwritten after | `style_reset` |
| Object-level settings (`stick_radius`, `cartoon_transparency`, `transparency`, `surface_carve_*`, `two_sided_lighting`, `sphere_scale` and the rest set per object) | object record: object name to setting name to original value | `style_clear <obj>`, `style_reset` |
| Atom colours, `vdw`, `ss`, and atom representation masks (`reps`, the bitmask `iterate` reads and `alter` writes) | atom properties `p.hp_st_color`, `p.hp_st_vdw`, `p.hp_st_ss`, `p.hp_st_reps`, written on first change only, so they survive a `.pse` and follow `create` copies | `style_clear <obj>`, `style_reset` |
| Enabled flag of objects and groups the command did not create but enabled or disabled; the object-level unit-cell representation (`show cell`) | object record: original enabled flag and whether the cell was shown | `style_clear <obj>`, `style_reset` |
| Bonds removed by `ts_bond` | object record: atom identifiers (`ID`), order | `style_clear <obj>`, `style_reset` |
| Objects, groups, maps, ramps and named selections the command created | owned list (below) | deleted by `style_clear <obj>` (those created for it) and `style_reset` (all) |

Not restored, by design, and said so in `styling-core`: the camera. `style_frame`, `style_fit`, `style_complex frame=1` and `style_lattice` change the view and clip planes and leave them; the agent stores a view first (`view 1, store`) when the user may want it back. `style_blur` restores the view (the 18-value view, which includes the rotation origin and clip planes) and the light, because it only moves the camera to make frames. Named colours persist (Decisions).

A command that takes a selection spanning several objects records each object's changes under that object, so `style_clear <obj>` restores exactly that object's part. Commands that create output name a target object: the object of their first selection argument. That selection must lie in one object; a selection spanning objects is an error for those commands (`style_surface`, `style_esp`, `style_ts`, `ts_bond`, `style_lattice`).

### Owned output and names

- Every name a command creates is `<target>_<suffix>` (for example `1m17_surf`, `1m17_carve`, `ts_vdw`, `1ubq_mates`). Names are checked against PyMOL's name rules first (`cmd.get_legal_name` must return the name unchanged) and the command refuses a target whose derived name is not legal.
- A derived name that already exists and is not on the owned list is a foreign object or selection: the command refuses with `'<name>' exists and was not created by styling; rename it or pass name=`. Commands that create output take `name=` to choose another base.
- Ownership is checked, not taken from the name alone. At creation the command records each output's type (`cmd.get_type`) and a marker: molecule objects get the atom property `p.hp_st_owner` set to a per-output token on every atom (it survives a `.pse` and `set_name`); maps, isosurfaces and measurement objects record their extent (`cmd.get_extent`, rounded to 0.01 Å); named selections record their atom count; groups and ramps record their type. Before replacing or deleting a recorded name, the command checks the type and marker. On a mismatch the name is treated as foreign: a command refuses as above, `style_clear` and `style_reset` skip it and say so, and the entry is dropped from the owned list. A recorded name that no longer exists is dropped too, so an output the user renamed becomes theirs.
- A re-run on the same target replaces that command's previous output in four steps: build the new output under temporary names (`_hp_st_tmp_<n>_<suffix>`); rename the previous owned outputs to backup names (`_hp_st_bak_<n>_<suffix>`) with `set_name`; rename the temporaries to the final names and update the owned list; delete the backups. If any of the first three steps fails, the command deletes the temporaries, renames the backups back, and restores the owned list, so the previous output is as it was. If deleting a backup fails, the new output stays and the command reports the leftover backup names.
- Group deletion follows the interactions rule: a group member is deleted only if it is on the owned list; any other member is moved to the top level.

### Rollback

A command records each original value before it writes. If it fails partway, it restores everything that call changed (all categories in the table, including representation masks and enabled flags), undoes a replacement as described above, and deletes any temporaries before re-raising.

Styling never touches interaction objects, their colours or the backbone `cartoon_side_chain_helper` overrides that `interactions` records. `interactions_clear` and `style_reset` each undo only their own changes, in either order.

## Core commands (`styling-core`)

All commands are registered with `cmd.extend`. Selections are parenthesized internally. Each command checks that its selections match atoms and raises an error naming an empty one.

### `style_scene preset=publication, ortho=0, fov=`

Sets the global look. Every preset writes the same full set of keys, so the result of applying a preset never depends on which preset ran before it. The columns for `goodsell`, `toon`, `rubber` and `xray` are explained under Illustrative.

| Setting | `publication` (default) | `goodsell` | `toon` | `rubber` | `xray` |
|---|---|---|---|---|---|
| `space` | rgb | rgb | rgb | rgb | rgb |
| `bg_color` | `hp_st_white` | `hp_st_white` | `hp_st_white` | `hp_st_white` | `hp_st_white` |
| `ray_opaque_background` | 1 | 1 | 1 | 1 | 1 |
| `ray_trace_mode` | 1 | 1 | 3 | 1 | 1 |
| `ray_trace_color` | `hp_st_black` | `hp_st_black` | `hp_st_black` | `hp_st_black` | `hp_st_black` |
| `ray_trace_gain` | 0.06 | 0.1 | 0.1 | 0.06 | 0.06 |
| `ambient` | 0.45 | 1.0 | 1.0 | 0.8 | 0.45 |
| `direct` | 0.5 | 0 | 0 | 0.2 | 0.5 |
| `specular` | 0.2 | 0 | 0 | 0 | 0.2 |
| `shininess` | 30 | 30 | 30 | 30 | 30 |
| `reflect` | 0.45 | 0 | 0 | 0.45 | 1 |
| `light_count` | 2 | 2 | 2 | 2 | 1 |
| `ray_shadows` | 0 | 0 | 0 | 0 | 0 |
| `depth_cue` | 1 | 0 | 0 | 1 | 1 |
| `fog_start` | 0.45 | 0.45 | 0.45 | 0.45 | 0.45 |
| `antialias` | 2 | 2 | 2 | 2 | 2 |
| `ray_trace_disco_factor` | 0.05 | 1 | 1 | 0.05 | 0.05 |
| `ray_trace_depth_factor` | 0.1 | 1 | 1 | 0.1 | 0.1 |
| `cartoon_discrete_colors` | 1 | 1 | 1 | 1 | 1 |
| `cartoon_fancy_helices` | 1 | 1 | 1 | 1 | 1 |
| `transparency` | 0 | 0 | 0 | 0 | 0 |
| `valence` | 1 | 1 | 1 | 1 | 1 |
| `ray_interior_color` | `hp_st_gray70` | `hp_st_gray70` | `hp_st_gray70` | `hp_st_gray70` | `hp_st_gray70` |
| `orthoscopic` | from `ortho` | from `ortho` | from `ortho` | from `ortho` | from `ortho` |
| `field_of_view` | from `fov` | from `fov` | from `fov` | from `fov` | from `fov` |

`ortho` defaults to 0; `ortho=1` sets `orthoscopic 1` for aligned comparisons and transition states. `fov` defaults to 20 (PyMOL's default); a larger value gives the wide-perspective effect (BLOPIG 2021 used 70). Because both are written on every call, running `style_scene` again without them returns to perspective at 20°.

The record stores the name of the preset last applied; `style_render outline=auto` reads it (see `style_render`).

### Palettes: `style_chains <obj>, palette=Light` and `style_ligand <sel>, accent=, radius=0.22`

`style_chains` colours each chain of `<obj>` with the next palette colour, in the order below, and colours carbons, the cartoon and the surface alike. More chains than colours cycle the palette and print a warning naming the repeated chains. Unless `quiet=1`, the summary line lists each chain with its colour (`style_chains: coloured 4 chains of hhb: A hp_st_light_1, B hp_st_light_2, ...`), so an agent working through printed output alone can use the colours (Task 22 Codex gate, 2026-12-19).

| Palette | Colours, in order |
|---|---|
| Light (Paul Tol "light") | `#77AADD` `#EEDD88` `#FFAABB` `#44BB99` `#EE8866` `#99DDFF` `#BBCC33` `#AAAA00` |
| Muted (Paul Tol "muted") | `#88CCEE` `#DDCC77` `#CC6677` `#117733` `#332288` `#AA4499` `#44AA99` `#999933` `#882255` |
| Tint (Okabe-Ito sky blue, orange, reddish purple, bluish green, blue, vermillion, yellow, each blended 50% with white in sRGB, rounded half up) | `#ABDAF4` `#F3CF80` `#E6BCD3` `#80CFB9` `#80B9D9` `#EAAF80` `#F8F2A1` |
| Bright (Ferla, from `pretty.py`) | pale turquoise `#AFEEEE`, mustard `#FFDB58`, light coral `#F08080`, light purple `#CF9FFF`, light blue `#87CEFA`, feijoa `#A5D785`, light orange `#FFA07A`, robin's egg `#00CCCC` |

`style_ligand` colours the carbons of `<sel>` with an accent and sets its stick radius to `radius`. Accents, in order: bluish green `#009E73`, orange `#E69F00`, blue `#0072B2`, vermillion `#D55E00`, reddish purple `#CC79A7`, sky blue `#56B4E9`, dark grey `#404040`. With no `accent=`, it takes the first accent whose CIELAB distance (ΔE76) from every colour the styling commands have put on screen (chain palette, surface scheme, pocket grey) is at least 25. Several ligands styled in turn take successive accents. Okabe-Ito accents are distinguishable under the common colour-vision deficiencies, so ligands meant to be told apart never get a red/green pair.

Assumption: ΔE76 ≥ 25 separates the accent from YRB yellow and the Light palette, validate via the unit test of the accent choice and the stage 1 and 2 galleries.

### Colours

The script defines every colour it uses with `set_color` when it loads, under the names below, and uses only these names. Ramps take the RGB values directly. PyMOL's built-in names (`white`, `gray70`, `blue`) are never used, because a startup script can redefine them.

| Name | RGB | Used by |
|---|---|---|
| `hp_st_white` | `#FFFFFF` | background, hydrogens, label outlines |
| `hp_st_black` | `#000000` | outlines (`ray_trace_color`), labels |
| `hp_st_gray25`, `hp_st_gray40`, `hp_st_gray55`, `hp_st_gray70`, `hp_st_gray80`, `hp_st_gray85` | 0.25, 0.40, 0.55, 0.70, 0.80, 0.85 on each channel | TS dashes, unit cell, TS bonds, pocket and TS carbons and cut cartoon faces, operator 00 mates, protein cartoon |
| `hp_st_light_1` … `_8`, `hp_st_muted_1` … `_9`, `hp_st_tint_1` … `_7`, `hp_st_bright_1` … `_8` | the palette table, in order | `style_chains` |
| `hp_st_accent_1` … `_7` | the accent list, in order | `style_ligand` |
| `hp_st_water` | `#E0301E` | bridging waters |
| `hp_st_surface` | `#E6E6E6` | `scheme=plain` |
| `hp_st_yrb_y`, `_r`, `_b`, `_w` | the YRB table | `scheme=yrb` |
| `hp_st_asu` | `#0072B2` | lattice ASU |
| `hp_st_op_1`, `_2`, `_3` | (0.733, 0.800, 0.933), (0.933, 0.867, 0.733), (0.800, 0.900, 0.800) | lattice mates by operator |
| `hp_st_iface_asu`, `hp_st_iface_mate` | `#7FB6DE`, `#E69F00` | lattice interface carbons |
| `hp_st_ts_forming`, `hp_st_ts_breaking` | `#0072B2`, `#D55E00` | `ts_bond colour=1` |
| `hp_st_el_<symbol>` | O `#E0301E`, N `#3050F8`, S `#FFD130`, P `#FF8000`, F `#90E050`, Cl `#1FF01F`, Br `#A62929`, I `#940094`; other elements copied from PyMOL's element table (`layer1/Color.cpp`) into the script | `style_ts` |

### `style_frame <focus>, mode=site, context=, buffer=, width=900, height=640`

The framing search, verified on 1HSG, 1M17 and the 1UBQ crystal interface:

1. `orient` on the focus.
2. Try each rotation about the screen x axis from 0 to 345° in 15° steps, combined with y tilts of −30, −15, 0, 15 and 30°.
3. For each, project the focus atoms and the context atoms to the screen. A focus atom is covered when a context atom lies within 1.5 Å of it on screen and nearer the camera. Score = projected focus area (screen bounding box) × (1 − covered fraction)². A pure least-occlusion score picked an end-on view in testing; the area term prevents that.
4. Apply the best rotation.
5. `mode=site`: fit the focus plus `buffer` (default 4 Å) and set the front clip plane 3 Å in front of the focus and the back plane 12 Å behind it. The front plane removes foreground the framing search does not score. Where it cuts cartoon, the cut faces show `ray_interior_color` (`hp_st_gray70`, set by every preset) instead of PyMOL's black. (2026-12-18, stage 1 gallery: a front plane in front of every atom in the frame removed 1HSG's black patches but kept foreground that hid 1M17's ligand and pushed the ligand into the fog; the user chose the 3 Å plane with grey cut faces.) When the object containing the focus has a carved `style_surface` output, the front plane instead goes 1 Å in front of the nearest point of the carved surface (the nearest atom of `<obj>_surf` within the carve cutoff of `<obj>_carve`, less its van der Waals radius), if that is nearer the camera than the 3 Å plane; the carve has already removed the foreground, and the 3 Å plane sliced the surface's near lip into a grey band over the pocket (2026-12-18, stage 2 gallery). An uncarved surface keeps the 3 Å plane. `mode=overview`: keep the direction and fit the whole object containing the focus by its projected extent (`style_fit`).

`context` defaults to the backbone atoms (N, CA, C, O) of polymers within 12 Å of the focus that are not in the focus's pocket, the residues with any atom within 4 Å of the focus (`byres (polymer within 4 of <focus>)`). The command prints the covered fraction of the chosen view, measured against this context before the front plane removes anything. `style_complex` does not use it for `transparency=auto`; it measures the backbone the view keeps (see `style_complex`).

### `style_fit <sel>, width, height, margin=0.06`

Fits the projected screen extent of `<sel>` to the image aspect: recentres the origin on the projected box, sets the camera distance from `field_of_view` and the aspect so that the wider dimension fills the frame less the margin, and sets the clip planes 5 Å beyond the selection's depth. PyMOL's `zoom` fits a bounding sphere and left large empty borders around the elongated 5T35 complex.

### `style_tidy_ss <sel>, min_len=4`

Sets `ss` to `L` for helices and strands shorter than `min_len` residues in `<sel>`, then `rebuild` (BLOPIG 2021). The original assignments are recorded on the atoms; `style_clear` restores them.

### `style_render <out>, size=, width=, height=, dpi=300, transparent=0, outline=auto`

Ray-traces to a PNG file and never loads it into the session.

- `size` names a target. `acs1`: 3.33 in wide. `acs2`: 7 in wide. `acs_toc`: 3.25 × 1.75 in. `nature1`: 89 mm wide. `nature2`: 183 mm wide. `cell_ga`: 1200 × 1200 px. Otherwise `width` and `height` in px, or with an `in` or `mm` suffix. Physical sizes are converted at `dpi`. Missing height keeps the window aspect. With none of `size`, `width` and `height` given, the render uses `acs1` (999 px wide at 300 dpi) with the window aspect.
- `transparent=1` sets `ray_opaque_background 0` for the render only.
- For the render only, `cartoon_sampling` goes to 14 and `surface_quality` to 1, then both return to their previous values.
- `outline=auto`: with the `publication`, `rubber` or `xray` preset (or none recorded), sets `ray_trace_gain` for the render from the image scale s (Å per pixel at the depth of the origin): gain = clamp(0.013 · s^−0.63, 0.03, 0.15). This is the power law through the two measured points: 0.12 at 0.03 Å/px and 0.04 at 0.17 Å/px. With `goodsell` or `toon`, it keeps the preset's 0.1, which the Goodsell look depends on. `outline=<number>` sets the gain for the render directly. Either way the previous gain returns after the render.
- For the render only, `cartoon_loop_radius` goes to max(current, min(1.6 · s, 0.5)), with s the same image scale, so a loop is at least about 3 px wide and never thinner than the user's own value; it returns to its previous value after the render. This applies with every preset and any `outline` value. At 0.21 Å/px it gives 0.34 Å; at close range (s ≤ 0.125) it leaves the default 0.2 alone.

Assumption: the power law and its clamp keep outlines visible at close range, and the loop radius rule keeps loops coloured at overview scale, validate via a live test that renders 5T35 at overview and 1HSG at close range and the stage 1 gallery. (The first form of this assumption, that the gain law alone keeps loops coloured, failed that live test.)

### `style_blur <out>, focus=, aperture=2.5, samples=24, budget=300, preview=0, width=, height=`

The focal-blur rewrite. The skill tells the agent to ask the user before using it.

1. Record the view and the light; set the rotation origin to the centre of `focus`.
2. For each sample i, turn about x and y by the Fermat-spiral offsets of the original script (θ = i·π·110/144, r = ½·aperture·√(i/(samples−1))), write a frame with `cmd.png` (ray-traced unless `preview=1`), and restore the view.
3. After the first frame, if its time × samples exceeds `budget` seconds, stop, restore, and raise an error giving the estimate.
4. Average the frames with numpy and write `<out>`.
5. Always restore the view and the light and delete the temporary frames, also on error.

Measured: 24 ray-traced frames at 900 × 640 took 14 s. The image is never loaded into the session; the original script's final `cmd.load` replaced the user's scene.

### `style_reset` and `style_clear <obj>`

As described under State model. Both print what they restored and deleted.

## Complexes (`styling-complexes`)

Prerequisite: the scene from `using-pymol` (polar hydrogens, `byres` site, side-chain helper).

### `style_complex <lig>, site=, chains=0, palette=Light, transparency=auto, frame=1`

- `site` defaults to `byres (polymer.protein within 4 of <lig>) and not <lig>`, the `using-pymol` site. `<lig>` must lie in one object; `site` may span objects.
- Protein cartoon `hp_st_gray85`, or with `chains=1`, `style_chains` with `palette`.
- Pocket carbons `hp_st_gray70`, stick radius 0.15. Ligand: `style_ligand` (stick radius 0.22). Hydrogens `hp_st_white`.
- The command never hides backbone atoms and never changes which hydrogens are shown, so the `using-pymol` display and the backbone overrides from `interactions` stay as they are.
- Waters: a water is shown when its O lies within 3.3 Å of an N or O of the ligand and of an N or O of `site` (the upper edge of the interactions skill's Medium band for a water-bridge leg). Shown waters are spheres at `sphere_scale 0.25` in `hp_st_water`; other waters are hidden. This geometry rule alone decides; the command does not read `interactions` output.
- `frame=1` runs `style_frame <lig>, mode=site`.
- `transparency=auto` sets `cartoon_transparency 0.35` when the framed view leaves more than 30% of the ligand covered, and prints that it did and why. Here a ligand atom is covered when an atom of the protein backbone (`name N+CA+C+O` of `polymer.protein`, pocket residues included, which is what the cartoon draws) that the view keeps lies within 1.5 Å of it on screen and nearer the camera. This differs from the context of the framing search, which leaves the pocket out; transparency only helps where cartoon covers the ligand (user's choice, 2026-12-18). `0` or a number sets it directly.

Assumption: 30% covered is the right trigger, validate via the stage 1 gallery on 1HSG (buried) and 1M17 (open cleft). (The stage 1 gallery dropped the second trigger, more than 12 site residues: a 4 Å site usually has 15 to 30 residues, so it made 1M17's open cleft transparent at 0% covered. The user chose coverage only, 2026-12-18.)

### `style_grid <objs>, chains=0`

For aligned complexes: turns on `grid_mode`, sets the camera orthographic, and applies the same colours and view to each object, so a series compares like with like.

### Skill rules

- One ligand accent per ligand; no red/green pair for ligands meant to be told apart.
- Transparency costs the stick outlines; say so when using it.
- For bridging waters, run `interactions ... classes=default+water_bridge` to grade them; styling only shows them.

## Surfaces (`styling-surfaces`)

### `style_surface <obj>, scheme=yrb, carve=, cutoff=7, ao=10, transparency=0, cavities=0, ligand=`

- Builds the surface on `<obj>_surf`, a copy of the polymer heavy atoms of `<obj>`, so the curvature is that of the whole protein. The copy is an owned object and is created with only the surface shown.
- `carve=<sel>`: creates the named selection `<obj>_carve` from `<sel>` and sets `surface_carve_selection` and `surface_carve_cutoff` on the copy. An inline expression in `surface_carve_selection` made the surface vanish with no error in testing, so the command always makes the named selection itself.
- Sets `two_sided_lighting 1` (the back faces of a carved surface render black without it).
- `ao=<scale>` sets `ambient_occlusion_mode 1` and `ambient_occlusion_scale`; `ao=0` turns it off. On a carved surface a scale of 25 (PyMOL's default) turned the cut edges black, because occlusion counts the atoms that were carved away; 10 was subtle.
- `transparency=0.2–0.4` sets surface transparency (BLOPIG 2024); the outline cost applies as for cartoons.
- `cavities=1` sets `surface_cavity_mode 1` (pockets and tunnels only).
- Schemes: `yrb`, `plain` (`hp_st_surface`), `chains` (the chain palette).
- `ligand=<sel>`: after colouring, runs `style_ligand <sel>` with no `accent=`, so that ligand's accent is re-chosen against the surface colours. Without `ligand=`, no ligand is recoloured; the carve selection is not assumed to be a ligand.

YRB is implemented from Hagemans et al. (2015), not copied: their script has no licence and runs `remove hydro`, which deletes the user's hydrogens. Rules, applied to the heavy-atom copy in this order:

| Atoms | Colour |
|---|---|
| Asp OD1/OD2, Glu OE1/OE2 | red `hp_st_yrb_r` (1.0, 0.4, 0.4) |
| Lys NZ, Arg NE/NH1/NH2 | blue `hp_st_yrb_b` (0.2, 0.5, 0.8) |
| carbon not bonded to N or O | yellow `hp_st_yrb_y` (0.950, 0.78, 0.0) |
| everything else | `hp_st_yrb_w` (0.95, 0.95, 0.95) |

His gets no charge colour, as in the paper (it is treated as neutral): its carbons follow the carbon rule and its nitrogens fall under "everything else".

### `style_esp <obj>, source=apbs, map=, range=5, ramp=rwb, density=, iso=0.002`

- The surface coloured is `<obj>_surf`. If it does not exist, the command first creates it as `style_surface <obj>, scheme=plain` would (an owned object); if it exists and is not owned, the command refuses under the foreign-name rule. The ramp is the owned object `<obj>_esp_ramp`, left disabled so PyMOL's colour bar, whose labels render garbled, stays out of the image; the range goes in the caption (2026-12-18, stage 2 gallery). Only `source=apbs` creates a map, the owned object `<obj>_esp_map`. Maps named by `map=` and `density=` are borrowed: the command only reads them, never renames, changes or deletes them, and `style_clear` and `style_reset` leave them alone.
- `source=apbs`: saves the polymer heavy atoms of `<obj>` to a temporary directory, runs the `pdb2pqr30` (`--ff=AMBER --apbs-input --keep-chain`) and `apbs` executables found in PyMOL's installation (next to the running Python, then on `PATH`), loads the `.dx` map, and colours the surface by it. A missing executable, a non-zero exit, or a run longer than 300 s raises an error ending with the last 20 lines of the tool's output, and leaves no objects behind. Measured: about 20 s for EGFR (1M17, about 300 residues).
- `source=map, map=<name>`: uses a map already loaded, for example a QM electrostatic-potential cube. With `density=<map>`, the command draws the `iso` (default 0.002 au) isosurface of the density map as the owned object `<obj>_esp_iso` and colours it by the potential map instead of `<obj>_surf`, the usual small-molecule ESP figure.
- `range` is symmetric about zero and in the map's units (kT/e for APBS, au for a QM cube). The command prints the range so it can go into the figure caption. The skill tells the agent to reuse one range across a series.
- Ramps, built from RGB lists whose components the script converts with `float()`. In PyMOL 3.2, `ramp_new` given integer components (`[[1, 0, 0], [1, 1, 1], [0, 0, 1]]`, from Python or the command language) crashed the process; the same colours as floats worked. The `styling-surfaces` skill lists this among its common mistakes for hand-built ramps.
  - `rwb`: −range `#B2182B`, 0 `#FFFFFF`, +range `#2166AB`.
  - `rainbow` (Spartan and Anslyn-Dougherty order, green at zero): red (0.85, 0, 0) at −range, yellow (1.0, 0.85, 0) at −range/2, green (0.1, 0.75, 0.2) at 0, cyan (0, 0.7, 0.9) at +range/2, blue (0, 0.15, 0.85) at +range.
- Sets `surface_ramp_above_mode 1` on the surface, so the colour is read one solvent radius out, where a ligand atom can be.

Assumption: the APBS map size (7 million grid points for 1M17) does not destabilise PyMOL, validate via the live test that runs `style_esp source=apbs` on 1M17, ray-traces a 600 px render, and checks that the session still answers. A PyMOL GUI session crashed later in the session that had this map loaded, during a lattice render; the cause is unknown and it did not recur headless. If the test shows a problem, `style_esp` coarsens the grid in the generated APBS input.

## Transition states (`styling-transition-states`)

Input: an XYZ or SDF file loaded with `load`. PyMOL guesses bonds from distances, so a forming bond at about 2.2 Å stays unbonded and a stretched breaking bond may still be bonded; `ts_bond` handles both.

### `style_ts <obj>, hydrogens=all, keep=, bonds=uniform, vdw_shell=0`

- Sets Bondi van der Waals radii (the table in `pretty.py`) on the atoms of `<obj>` and runs `rebuild`; the original radii are recorded. `pretty.py` applies the radii once when it loads, before any molecule exists, so they never reached later structures.
- Shows sticks and spheres. `sphere_scale` 0.17, 0.11 for H. `stick_radius` 0.10. With `bonds=uniform` (default), `stick_color` `hp_st_gray55`; with `bonds=element`, half-bonds coloured by element.
- Colours: C `hp_st_gray70`, H `hp_st_white`, every other element `hp_st_el_<symbol>` (Colours table).
- `valence 0` on the object; the skill tells the agent to run `style_scene` with `ortho=1`.
- `hydrogens=key, keep=<sel>` hides hydrogens on carbon except those in `keep` (the transferring H, stereocentre H, H in a key steric contact); `all` shows every hydrogen.
- `vdw_shell=1` creates `<obj>_vdw`, a copy shown as full Bondi spheres at `sphere_transparency 0.7`, replacing `pretty.py`'s `Add_VDW`. The shell shows every hydrogen whatever `hydrogens` says, because it draws the molecule's van der Waals envelope (decided at the Stage 3 gallery).

### `ts_bond <a1>, <a2>, kind=forming, colour=0, label=1, name=`

- Each argument must select one atom, and both atoms must be in the same object; otherwise the command raises an error naming the selection.
- If PyMOL bonded the pair, the bond is removed and recorded.
- Creates a distance object `<obj>_ts_<n>` in the owned group `<obj>_ts`, with `<n>` the next free integer: `dash_radius 0.06`, `dash_length 0.18`, `dash_gap 0.16`, colour `hp_st_gray25`. With `colour=1`, forming bonds are `hp_st_ts_forming` (Okabe-Ito blue) and breaking bonds `hp_st_ts_breaking` (vermillion). Running `ts_bond` again on the same pair replaces that pair's object. `name=` replaces `<obj>` in both derived names (`<name>_ts`, `<name>_ts_<n>`), as for the other creating commands. `pretty.py`'s `dash_gap 0.01` drew forming bonds as solid lines.
- With `label=1`: two decimals (`label_distance_digits 2`), `label_font_id 7`, `label_size 22`, `hp_st_black` with an `hp_st_white` outline, and `label_position` offset about 1.5 Å perpendicular to the bond on screen, on the side away from the molecule's projected centre, at depth 1.75 (PyMOL's default label z), so a label is drawn in front of an atom rather than hidden behind it (decided at the Stage 3 gallery).

### `ts_relabel <obj>`

Recomputes the label offsets for the current view. The offset direction depends on the view, so the skill tells the agent to run it after turning the molecule.

### Skill rules

- Name the forming and breaking pairs explicitly; do not rely on PyMOL's bonding.
- CYLview's HoukMol preset shades spheres in quadrants; PyMOL cannot draw that, so do not promise it.
- Focal blur fits TS figures with depth; offer it, do not apply it.

## Lattices (`styling-lattices`)

### `style_lattice <obj>, mode=cutaway_surface, cutoff=4, cell=, mate=`

1. Runs `symexp` with prefix `<obj>_m` and the cutoff, and groups the mates in `<obj>_mates`, an owned group. Each mate gets `segi` set to the operator and cell code from its object name (`symexp` names a mate prefix + two-digit operator + three cell offsets, for example `03000000` or `0300-1-1`), so selections can name an operator. Checked in PyMOL 3.2: `segi` stores `0300-1-1` and a 20-character value unchanged.
2. Colours the ASU `hp_st_asu` and each mate by its operator: operator 00 `hp_st_gray80`, then `hp_st_op_1`, `_2`, `_3`, cycling for space groups with more operators.
3. Modes:
   - `cutaway_surface`: ASU and mates as surfaces; mates whose centre lies more than 5 Å nearer the camera than the ASU's centre are disabled; `ray_trace_disco_factor 0.3` (removed speckle on the surfaces in testing); fog on.
   - `cutaway_cartoon`: the same cutaway with cartoons.
   - `interface`: only the ASU and one mate (`mate=<object>`, or the mate with the most polymer atoms within `cutoff` of the ASU's polymer atoms; waters do not count, since on 1UBQ they outnumber the protein contacts and decided the pick, Task 21 Codex gate, 2026-12-18); contact residues (`byres` within 4.5 Å) as sticks, ASU contact carbons `hp_st_iface_asu`, mate contact carbons `hp_st_iface_mate`; framed with `style_frame` on the contact residues. The command prints the next step: set formal charges if they are not set (the `using-pymol` `alter` lines on `polymer.protein` reach the mates too), then run `interactions` between the two contact selections. Without charges the 1UBQ interface table has two H-bonds and misses both salt bridges and a cation-pi, with no warning (stage 4 gallery, 2026-12-18).
4. `cell=1` shows the unit cell with `cell_color` `hp_st_gray40`. The default, empty, means on for the cutaway modes and off for `interface`, where cell edges cross the close-up as stray lines (stage 4 gallery, 2026-12-18). With the cell off, it stays shown only if it was shown before any styling command touched the object.
5. Visibility goes through the group: the command enables `<obj>_mates`, then enables or disables each member by name. A member of a disabled group is not drawn even when enabled, and `disable` takes object names, not selection expressions; both traps came up in testing.

The cutaway depends on the view, so the skill tells the agent to re-run `style_lattice` after turning the scene.

Not included: the transparent grey overview, which the user found hard to read, and multi-cell supercells (`symexp` reaches only ±1 cell).

## Illustrative (`styling-illustrative`)

The presets are part of `style_scene`; this skill holds the rules for when to use them (graphical abstracts, TOC graphics, large assemblies) and how to combine them with chain palettes on spheres or surfaces.

The full settings are in the `style_scene` table. What sets each apart:

| Preset | Differs from `publication` in | Status |
|---|---|---|
| `goodsell` | flat lighting (`ambient 1.0`, `direct 0`, `specular 0`, `reflect 0`), no fog, `ray_trace_disco_factor 1`, `ray_trace_depth_factor 1`, `ray_trace_gain 0.1` | tested on 4HHB: exact palette colours |
| `toon` | as `goodsell`, with `ray_trace_mode 3` | tested: quantizes colour (pale blue became cyan); the skill says so |
| `rubber` | `ambient 0.8`, `direct 0.2`, `specular 0` | untested |
| `xray` | `reflect 1`, `light_count 1` (BLOPIG 2024) | untested |

Assumption: `rubber` and `xray` give usable looks, validate via the stage 5 gallery; a preset that does not is dropped.

## Changes outside the styling skills

- `skills/highlighting-interactions/scripts/pymol_interactions.py`: when the two selections' atoms come from different objects, every atom and group label in the table and in the returned dicts' `atoms1`/`atoms2` is prefixed with the object name (`1ubq:A/LYS 6/NZ`). Labels are unchanged when both sides are in one object. The SKILL.md table description and the unit tests are updated.
- `pyproject.toml`: add `skills/styling-core/scripts/pymol_styling.py` to the ruff `py310` per-file target, the per-file ignores the interactions script has (`T201`, `PLC0415`, `INP001`), and the mypy `files` list. The numpy and PIL imports inside `style_blur` carry `# type: ignore[import-not-found]`, since the test environment has neither.
- `tests/support/fake_pymol.py` and `tests/support/pymol_script.py`: the fake grows what the styling unit tests call: object-scoped `get`/`set`, `set_color`, `get_legal_name`, `set_name`, `enable`/`disable`, `iterate`/`alter` over `reps`, `ss`, `vdw`, `color` and `p.*` properties, and `cmd._pymol.session` storage.
- `tests/data/`: gzipped mmCIF fixtures for the live tests, `1m17.cif.gz`, `1ubq.cif.gz` and `5t35.cif.gz`, and `da_ts.xyz`, a Diels-Alder transition-state geometry built for the tests. `1hsg.cif` is already there. The styling live tests load these files and never fetch from the network.
- `README.md`: a section on the styling skills, beside the existing skill sections.
- `.claude-plugin/plugin.json` and `marketplace.json`: the description mentions publication styling.
- `.gitignore`: add `.hyperpowers/` (the brainstorming companion's files).
- `~/.pymolrc` (outside the repository, end of stage 1, after confirming with the user): remove the line that loads `pretty.py` and the `setPretty` line. `pretty.py` itself is not changed.
- Version: `vrzn bump minor` at the end.

## Error handling

- An empty selection raises an error naming it.
- A command that fails partway restores what it changed in that call, then re-raises (State model).
- `style_esp` failures report the tool's output tail and leave no objects.
- `style_blur` restores the view and light in all cases and stops early against its budget.
- `style_reset` and `style_clear` on a session without a record print that nothing was recorded.
- A record with a higher `version` than the script knows is refused with a message to update the script; a lower version is read with defaults for missing fields.

## Testing

Unit tests (`tests/unit/test_styling_*.py`), using `tests/support/fake_pymol.py` and `pymol_script.py` to load the script without PyMOL:

- baseline: first write records, later writes do not overwrite, `style_reset` restores and empties;
- object records and atom properties, `style_clear` per object, rollback after a failure partway through a command;
- owned objects: listed members deleted, foreign members moved to the top level;
- palettes: order, cycling with a warning, Tint blending, accent choice by ΔE76 including exclusion of YRB yellow;
- framing: score on synthetic coordinates (a covered face-on view loses to an uncovered one; an end-on view loses to a face-on one); `style_fit` camera distance and recentring;
- outline gain function and its clamp; size presets to pixels at a given dpi;
- TS label offset direction (perpendicular to the bond on screen, away from the projected centre); `ts_bond` records and restores a removed bond;
- YRB classification on a small residue set (Arg CB yellow, Arg NH1 blue, backbone O white, His CB yellow and His ND1 white);
- every preset writes the same set of keys, and applying `goodsell` then `publication` gives the same settings as `publication` alone;
- colours: every colour name the script uses starts with `hp_st_` and is defined at load; the Tint values equal the 50% blend of the Okabe-Ito values;
- names: a foreign object with the derived name is refused; an owned output the user deleted and replaced with their own object of the same name is refused and survives `style_reset`; a re-run replaces the owned output and leaves no temporaries or backups; a failure during the rename step leaves the previous output as it was;
- `style_esp source=map` and `density=`: the borrowed maps are unchanged after the command, after a re-run and after `style_reset`;
- ramp construction (symmetric, RGB lists of floats only, rainbow green at zero);
- lattice: `segi` encoding, operator tint assignment, cutaway classification from camera-space centres;
- `style_tidy_ss` length rule and restore;
- interactions table: object prefix only when the sides span two objects.

Live tests (`tests/live/test_live_styling.py`, against a real PyMOL as the existing live tests do):

- every global setting returns after `style_reset`, including colour space and background;
- the record survives saving and loading a `.pse`, and `style_reset` then restores;
- `interactions` then styling, and styling then `interactions`, each cleared in both orders, leave the scene as it was;
- a carved surface draws (non-background pixels in a small ray-traced render);
- `style_esp source=apbs` on 1M17 (the measured 7-million-point map) loads the map, ray-traces a 600 px render, and the session still answers;
- representation masks, colours and enabled flags return after `style_clear` and `style_reset`;
- `style_render` writes the requested pixel size; `outline=auto` with the loop radius rule keeps loop pixels coloured at overview scale (5T35);
- `style_blur` writes a file, restores the view, and stops early when the budget is too small;
- `style_lattice` on 1UBQ: mates grouped, `segi` set, cutaway hides only mates in front, interface table names both objects.

Visual review: each stage ends by rendering a before/after gallery of its looks in the brainstorming companion. The look is the product, so the user's approval of that gallery is required before the next stage starts.

## Build order

One plan, five stages, each ending with tests passing and the user's gallery approval:

1. Core and complexes: the script skeleton, state model, `style_scene publication`, palettes, framing, fit, tidy, render, blur, reset and clear; `styling-core` and `styling-complexes` SKILL.md; `pyproject.toml`, `.gitignore`; then, after confirming with the user, the `~/.pymolrc` change.
2. Surfaces: `style_surface`, YRB, `style_esp` with APBS and maps; `styling-surfaces` SKILL.md.
3. Transition states: `style_ts`, `ts_bond`, `ts_relabel`; `styling-transition-states` SKILL.md.
4. Lattices: `style_lattice` and the interactions table change; `styling-lattices` SKILL.md.
5. Illustrative: the four presets (dropping any the gallery rejects); `styling-illustrative` SKILL.md; README, plugin description, version bump.

## Out of scope

- Gaussian, ORCA or other QM output parsing, and reading imaginary modes.
- CYLview's quadrant-shaded spheres.
- Multi-cell supercells and the transparent grey lattice overview.
- Restoring stick outlines under transparent cartoons. A second ray-traced pass of the sticks alone, composited over the transparent render, might do it; it is untested and left for later.
- Peptide building (`fab`), movies and scenes.
- CMYK conversion.

## Sources

- Hagemans D. et al. (2015) A script to highlight hydrophobicity and charge on protein surfaces. Front. Mol. Biosci. 2:56. https://www.frontiersin.org/articles/10.3389/fmolb.2015.00056/full
- Paul Tol's colour schemes. https://sronpersonalpages.nl/~pault/
- Okabe M., Ito K., Color Universal Design. Hex values via https://www.labcanvas.com/tools/palettes/okabe-ito
- PyMOL wiki: FocalBlur, Symexp, Supercell, Ramp_New, Surface_ramp_above_mode, APBS Electrostatics Plugin, Cell. https://pymolwiki.org
- PyMOL open-source settings (`layer1/SettingInfo.h`, `data/setting_help.csv`). https://github.com/schrodinger/pymol-open-source
- CYLview documentation. https://www.cylview.org/wiki.html
- Paton R., PyMOL style gist (origin of `pretty.py`). https://gist.github.com/bobbypaton/1cdc4784f3fc8374467bae5eb410edef
- BLOPIG: Making pretty pictures with PyMOL (2021) and v2 (2024). https://www.blopig.com/blog/2021/01/making-pretty-pictures-with-pymol/ and https://www.blopig.com/blog/2024/12/making-pretty-pictures-in-pymol-v2/
- ACS author guidelines (graphics, TOC graphic). https://publish.acs.org/publish/author_guidelines?coden=ascecg and https://pubsapp.acs.org/paragonplus/submission/toc_abstract_graphics_guidelines.pdf
- Nature figure specifications. https://research-figure-guide.nature.com/figures/preparing-figures-our-specifications/
- Cell figure guidelines. https://www.cell.com/information-for-authors/figure-guidelines
- Spartan Student user's guide (ESP colour order and 0.002 au surface). https://downloads.wavefun.com/SpartanStudentUsersGuide.pdf
