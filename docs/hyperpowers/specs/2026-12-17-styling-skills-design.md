# Styling skills design

Date: 2026-12-17
Status: design approved section by section by the user on 2026-12-17; spec review pending.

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
- **Every colour is defined by RGB under an `hp_` name.** The user's `pretty.py` redefines PyMOL's built-in names (`blue` becomes pale sky), which washed out an ESP ramp built from `[red, white, blue]` during testing. Ramps take RGB lists, never colour names.
- **Retire `setPretty` from the user's startup.** `~/.pymolrc` loads `pretty.py` and runs `setPretty`, so every session starts in CMYK colour space, with surfaces 50% transparent and five built-in colour names changed. The core preset replaces it. The two lines are removed at the end of stage 1, after confirming with the user once more. Rejected: keeping it and having every preset defend against it, which leaves ordinary PyMOL work outside the skills with the altered names.
- **RGB output, no CMYK step.** ACS asks for RGB and warns that CMYK files may shift colour; Nature and Cell ask for RGB. `pretty.py`'s `cmd.space("cmyk")` only previews print colours. Rejected: a CMYK default.
- **The script uses only the standard library and the PyMOL API, except `style_blur`.** The repository's test environment has neither numpy nor PIL, and the pure logic (framing score, projected fit, colour distances, label offsets) needs nothing beyond 3-vectors. `style_blur` imports numpy and PIL inside the function; both ship with PyMOL. This follows the interactions script's decision.
- **Transparent cartoons are an option with a stated cost.** In `ray_trace_mode 1`, a transparent cartoon removes the outlines from the opaque sticks in front of it as well; `transparency_mode` 1 and 3, `ray_transparency_oblique`, `ray_transparency_contrast` and `ray_transparency_spec_cut` did not restore them. The user wants 0.35 when the pocket is busy or blocked or the figure is about pocket interactions, so `transparency=auto` applies it under those conditions and the skill tells the agent to mention the cost. The record's claim that transparency makes the opaque ligand "pop" is not repeated.
- **Outline thickness follows the scale.** Outlines have a fixed width in pixels: at overview zoom `ray_trace_gain 0.12` turned thin loops nearly black, and 0.04 fixed it, while at close-up zoom 0.008 and 0.12 looked the same. `style_render` computes the gain from Å per pixel. The record's fixed range (0.005–0.01) is dropped.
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

- **Global baseline:** setting name to original value, written the first time any styling command changes that setting and never overwritten after. The colour space and the background colour are recorded the same way. `style_reset` restores every entry, then empties the baseline.
- **Object records:** object name to the original values of the object-level settings a command changed (for example `stick_radius`, `cartoon_transparency`, `transparency`, `surface_carve_selection`, `two_sided_lighting` where set per object), plus atom-level changes: original colours, `vdw` values and secondary-structure assignments, stored as atom properties `p.hp_st_*` so they survive a `.pse` and follow `create` copies, as the interactions record does. `style_clear <obj>` restores that object and drops its record.
- **Owned objects:** the objects a command created (surface copies, ramps, maps, distance objects for TS bonds, symmetry mates, VDW shells), listed per command under a group the command owns. Deletion follows the interactions rule: a group member is deleted only if it is on the list; any other member is moved to the top level. `style_clear <obj>` deletes the objects created for that object; `style_reset` deletes all owned objects.
- **Per-call rollback:** a command records each original value before it writes. If it fails partway, it restores what that call changed before re-raising.
- **Removed bonds:** `ts_bond` records any bond it removed (atom identifiers and order) so `style_clear` restores it.

Styling never touches interaction objects, their colours or the backbone `cartoon_side_chain_helper` overrides that `interactions` records. `interactions_clear` and `style_reset` each undo only their own changes, in either order.

## Core commands (`styling-core`)

All commands are registered with `cmd.extend`. Selections are parenthesized internally. Each command checks that its selections match atoms and raises an error naming an empty one.

### `style_scene preset=publication, ortho=0, fov=`

Sets the global look. Presets:

| Preset | Settings |
|---|---|
| `publication` (default) | `space rgb`; `bg_color white`; `ray_opaque_background 1`; `ray_trace_mode 1`; `ambient 0.45`; `direct 0.5`; `specular 0.2`; `shininess 30`; `ray_shadows 0`; `depth_cue 1`; `fog_start 0.45`; `antialias 2`; `cartoon_discrete_colors 1`; `cartoon_fancy_helices 1`; `transparency 0`; `valence 1`; `ray_trace_disco_factor 0.05`; `ray_trace_depth_factor 0.1` |
| `goodsell`, `toon`, `rubber`, `xray` | see Illustrative |

`ortho=1` sets `orthoscopic 1` for aligned comparisons. `fov=<degrees>` sets `field_of_view` for the wide-perspective effect (BLOPIG 2021 used 70); the default leaves PyMOL's 20.

### Palettes: `style_chains <obj>, palette=Light` and `style_ligand <sel>, accent=, radius=0.22`

`style_chains` colours each chain of `<obj>` with the next palette colour, in the order below, and colours carbons, the cartoon and the surface alike. More chains than colours cycle the palette and print a warning naming the repeated chains.

| Palette | Colours, in order |
|---|---|
| Light (Paul Tol "light") | `#77AADD` `#EEDD88` `#FFAABB` `#44BB99` `#EE8866` `#99DDFF` `#BBCC33` `#AAAA00` |
| Muted (Paul Tol "muted") | `#88CCEE` `#DDCC77` `#CC6677` `#117733` `#332288` `#AA4499` `#44AA99` `#999933` `#882255` |
| Tint (Okabe-Ito blended 50% with white) | sky blue `#56B4E9`, orange `#E69F00`, reddish purple `#CC79A7`, bluish green `#009E73`, blue `#0072B2`, vermillion `#D55E00`, yellow `#F0E442`, each blended |
| Bright (Ferla, from `pretty.py`) | pale turquoise `#AFEEEE`, mustard `#FFDB58`, light coral `#F08080`, light purple `#CF9FFF`, light blue `#87CEFA`, feijoa `#A5D785`, light orange `#FFA07A`, robin's egg `#00CCCC` |

`style_ligand` colours the carbons of `<sel>` with an accent and sets its stick radius to `radius`. Accents, in order: bluish green `#009E73`, orange `#E69F00`, blue `#0072B2`, vermillion `#D55E00`, reddish purple `#CC79A7`, sky blue `#56B4E9`, dark grey `#404040`. With no `accent=`, it takes the first accent whose CIELAB distance (ΔE76) from every colour the styling commands have put on screen (chain palette, surface scheme, pocket grey) is at least 25. Several ligands styled in turn take successive accents. Okabe-Ito accents are distinguishable under the common colour-vision deficiencies, so ligands meant to be told apart never get a red/green pair.

Assumption: ΔE76 ≥ 25 separates the accent from YRB yellow and the Light palette, validate via the unit test of the accent choice and the stage 1 and 2 galleries.

### `style_frame <focus>, mode=site, context=, buffer=, width=900, height=640`

The framing search, verified on 1HSG, 1M17 and the 1UBQ crystal interface:

1. `orient` on the focus.
2. Try each rotation about the screen x axis from 0 to 345° in 15° steps, combined with y tilts of −30, −15, 0, 15 and 30°.
3. For each, project the focus atoms and the context atoms to the screen. A focus atom is covered when a context atom lies within 1.5 Å of it on screen and nearer the camera. Score = projected focus area (screen bounding box) × (1 − covered fraction)². A pure least-occlusion score picked an end-on view in testing; the area term prevents that.
4. Apply the best rotation.
5. `mode=site`: fit the focus plus `buffer` (default 4 Å) and set the front clip plane 3 Å in front of the focus and the back plane 12 Å behind it. `mode=overview`: keep the direction and fit the whole object containing the focus by its projected extent (`style_fit`).

`context` defaults to the backbone atoms (N, CA, C, O) of polymers within 12 Å of the focus that are not in the focus's own pocket. The command prints the covered fraction of the chosen view, which `style_complex` uses for `transparency=auto`.

### `style_fit <sel>, width, height, margin=0.06`

Fits the projected screen extent of `<sel>` to the image aspect: recentres the origin on the projected box, sets the camera distance from `field_of_view` and the aspect so that the wider dimension fills the frame less the margin, and sets the clip planes 5 Å beyond the selection's depth. PyMOL's `zoom` fits a bounding sphere and left large empty borders around the elongated 5T35 complex.

### `style_tidy_ss <sel>, min_len=4`

Sets `ss` to `L` for helices and strands shorter than `min_len` residues in `<sel>`, then `rebuild` (BLOPIG 2021). The original assignments are recorded on the atoms; `style_clear` restores them.

### `style_render <out>, size=, width=, height=, dpi=300, transparent=0, outline=auto`

Ray-traces to a PNG file and never loads it into the session.

- `size` names a target. `acs1`: 3.33 in wide. `acs2`: 7 in wide. `acs_toc`: 3.25 × 1.75 in. `nature1`: 89 mm wide. `nature2`: 183 mm wide. `cell_ga`: 1200 × 1200 px. Otherwise `width` and `height` in px, or with an `in` or `mm` suffix. Physical sizes are converted at `dpi`. Missing height keeps the window aspect.
- `transparent=1` sets `ray_opaque_background 0` for the render only.
- For the render only, `cartoon_sampling` goes to 14 and `surface_quality` to 1, then both return to their previous values.
- `outline=auto` sets `ray_trace_gain` from the image scale s (Å per pixel at the focal depth): gain = clamp(0.005 / s, 0.03, 0.15). Testing gave 0.12 as right at about 0.03 Å/px and 0.04 at about 0.17 Å/px. `outline=<number>` sets the gain directly.

Assumption: the constant 0.005 and the clamp keep loops coloured at overview scale and outlines visible at close range, validate via a live test that renders 5T35 at overview and 1HSG at close range and the stage 1 gallery.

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

- Protein cartoon `gray85`, or with `chains=1`, `style_chains` with `palette`.
- Pocket carbons `gray70`, stick radius 0.15. Ligand: `style_ligand` (stick radius 0.22). Hydrogens white.
- The command never hides backbone atoms and never changes which hydrogens are shown, so the `using-pymol` display and the backbone overrides from `interactions` stay as they are.
- Waters: a water is shown when its O lies within 3.3 Å of an N or O of the ligand and of an N or O of `site` (the upper edge of the interactions skill's Medium band for a water-bridge leg). Shown waters are spheres at `sphere_scale 0.25` in `hp_water` (`#E0301E`); other waters are hidden. This geometry rule alone decides; the command does not read `interactions` output.
- `frame=1` runs `style_frame <lig>, mode=site`.
- `transparency=auto` sets `cartoon_transparency 0.35` when the framed view leaves more than 30% of the ligand covered or `site` has more than 12 residues, and prints that it did and why. `0` or a number sets it directly.

Assumption: 30% covered and 12 residues are the right triggers, validate via the stage 1 gallery on 1HSG (buried) and 1M17 (open cleft).

### `style_grid <objs>, chains=0`

For aligned complexes: turns on `grid_mode`, sets the camera orthographic, and applies the same colours and view to each object, so a series compares like with like.

### Skill rules

- One ligand accent per ligand; no red/green pair for ligands meant to be told apart.
- Transparency costs the stick outlines; say so when using it.
- For bridging waters, run `interactions ... classes=default+water_bridge` to grade them; styling only shows them.

## Surfaces (`styling-surfaces`)

### `style_surface <obj>, scheme=yrb, carve=, cutoff=7, ao=10, transparency=0, cavities=0`

- Builds the surface on `<obj>_surf`, a copy of the polymer heavy atoms of `<obj>`, so the curvature is that of the whole protein. The copy is an owned object and is created with only the surface shown.
- `carve=<sel>`: creates the named selection `<obj>_carve` from `<sel>` and sets `surface_carve_selection` and `surface_carve_cutoff` on the copy. An inline expression in `surface_carve_selection` made the surface vanish with no error in testing, so the command always makes the named selection itself.
- Sets `two_sided_lighting 1` (the back faces of a carved surface render black without it).
- `ao=<scale>` sets `ambient_occlusion_mode 1` and `ambient_occlusion_scale`; `ao=0` turns it off. On a carved surface a scale of 25 (PyMOL's default) turned the cut edges black, because occlusion counts the atoms that were carved away; 10 was subtle.
- `transparency=0.2–0.4` sets surface transparency (BLOPIG 2024); the outline cost applies as for cartoons.
- `cavities=1` sets `surface_cavity_mode 1` (pockets and tunnels only).
- Schemes: `yrb`, `plain` (`hp_surface_grey`, `#E6E6E6`), `chains` (the chain palette).
- After colouring, the ligand accent is re-chosen against the surface colours (`style_ligand` rule).

YRB is implemented from Hagemans et al. (2015), not copied: their script has no licence and runs `remove hydro`, which deletes the user's hydrogens. Rules, applied to the heavy-atom copy:

| Atoms | Colour |
|---|---|
| carbon not bonded to N or O | yellow `hp_yrb_y` (0.950, 0.78, 0.0) |
| Asp OD1/OD2, Glu OE1/OE2 | red `hp_yrb_r` (1.0, 0.4, 0.4) |
| Lys NZ, Arg NE/NH1/NH2 | blue `hp_yrb_b` (0.2, 0.5, 0.8) |
| everything else | `hp_yrb_w` (0.95, 0.95, 0.95) |

His is uncoloured (always treated as neutral), as in the paper.

### `style_esp <obj>, source=apbs, map=, range=5, ramp=rwb, density=, iso=0.002`

- `source=apbs`: saves the polymer heavy atoms of `<obj>` to a temporary directory, runs the `pdb2pqr30` (`--ff=AMBER --apbs-input --keep-chain`) and `apbs` executables found in PyMOL's installation (next to the running Python, then on `PATH`), loads the `.dx` map as an owned object, and colours `<obj>_surf` by it. A missing executable, a non-zero exit, or a run longer than 300 s raises an error ending with the last 20 lines of the tool's output, and leaves no objects behind. Measured: about 20 s for EGFR (1M17, about 300 residues).
- `source=map, map=<name>`: uses a map already loaded, for example a QM electrostatic-potential cube. With `density=<map>`, the command draws the `iso` (default 0.002 au) isosurface of the density map and colours it by the potential map, the usual small-molecule ESP figure.
- `range` is symmetric about zero and in the map's units (kT/e for APBS, au for a QM cube). The command prints the range so it can go into the figure caption. The skill tells the agent to reuse one range across a series.
- Ramps, built from RGB lists:
  - `rwb`: −range `#B2182B`, 0 white, +range `#2166AB`.
  - `rainbow` (Spartan and Anslyn-Dougherty order, green at zero): red (0.85, 0, 0) at −range, yellow (1.0, 0.85, 0) at −range/2, green (0.1, 0.75, 0.2) at 0, cyan (0, 0.7, 0.9) at +range/2, blue (0, 0.15, 0.85) at +range.
- Sets `surface_ramp_above_mode 1` on the surface, so the colour is read one solvent radius out, where a ligand atom can be.

Assumption: the APBS map size (7 million grid points for 1M17) does not destabilise PyMOL, validate via the live test that loads an APBS map, renders, and checks that the session still answers. A PyMOL GUI session crashed later in the session that had this map loaded, during a lattice render; the cause is unknown and it did not recur headless. If the test shows a problem, `style_esp` coarsens the grid in the generated APBS input.

## Transition states (`styling-transition-states`)

Input: an XYZ or SDF file loaded with `load`. PyMOL guesses bonds from distances, so a forming bond at about 2.2 Å stays unbonded and a stretched breaking bond may still be bonded; `ts_bond` handles both.

### `style_ts <obj>, hydrogens=all, keep=, bonds=uniform, vdw_shell=0`

- Sets Bondi van der Waals radii (the table in `pretty.py`) on the atoms of `<obj>` and runs `rebuild`; the original radii are recorded. `pretty.py` applies the radii once when it loads, before any molecule exists, so they never reached later structures.
- Shows sticks and spheres. `sphere_scale` 0.17, 0.11 for H. `stick_radius` 0.10. With `bonds=uniform` (default), `stick_color` `gray55`; with `bonds=element`, half-bonds coloured by element.
- Colours: C `gray70`, H white, O `#E0301E`, N `#3050F8`, S `#FFD130`, P `#FF8000`, F `#90E050`, Cl `#1FF01F`, Br `#A62929`, I `#940094`, other elements from PyMOL's element colours defined as `hp_` RGB copies.
- `valence 0` on the object; the skill tells the agent to run `style_scene` with `ortho=1`.
- `hydrogens=key, keep=<sel>` hides hydrogens on carbon except those in `keep` (the transferring H, stereocentre H, H in a key steric contact); `all` shows every hydrogen.
- `vdw_shell=1` creates `<obj>_vdw`, a copy shown as full Bondi spheres at `sphere_transparency 0.7`, replacing `pretty.py`'s `Add_VDW`.

### `ts_bond <a1>, <a2>, kind=forming, colour=0, label=1`

- Each argument must select one atom.
- If PyMOL bonded the pair, the bond is removed and recorded.
- Creates a distance object `<obj>_ts_<n>` in the owned group: `dash_radius 0.06`, `dash_length 0.18`, `dash_gap 0.16`, colour `gray25`. With `colour=1`, forming bonds are Okabe-Ito blue `#0072B2` and breaking bonds vermillion `#D55E00`. `pretty.py`'s `dash_gap 0.01` drew forming bonds as solid lines.
- With `label=1`: two decimals (`label_distance_digits 2`), `label_font_id 7`, `label_size 22`, black with a white outline, and `label_position` offset about 1.5 Å perpendicular to the bond on screen, on the side away from the molecule's projected centre.

### `ts_relabel <obj>`

Recomputes the label offsets for the current view. The offset direction depends on the view, so the skill tells the agent to run it after turning the molecule.

### Skill rules

- Name the forming and breaking pairs explicitly; do not rely on PyMOL's bonding.
- CYLview's HoukMol preset shades spheres in quadrants; PyMOL cannot draw that, so do not promise it.
- Focal blur fits TS figures with depth; offer it, do not apply it.

## Lattices (`styling-lattices`)

### `style_lattice <obj>, mode=cutaway_surface, cutoff=4, cell=1, mate=`

1. Runs `symexp` with prefix `<obj>_m` and the cutoff, and groups the mates in `<obj>_mates`, an owned group. Each mate gets `segi` set to the operator and cell code from its object name (`symexp` names a mate prefix + two-digit operator + three cell offsets, for example `03000000` or `0300-1-1`), so selections can name an operator.

   Assumption: PyMOL's `segi` holds the full code (up to 8 characters), validate via the live lattice test; if it truncates, `segi` gets the two-digit operator plus a per-object index.
2. Colours the ASU `hp_asu` (`#0072B2`) and each mate by its operator from a muted set: operator 00 `gray80`, then (0.733, 0.800, 0.933), (0.933, 0.867, 0.733), (0.800, 0.900, 0.800), cycling for space groups with more operators.
3. Modes:
   - `cutaway_surface`: ASU and mates as surfaces; mates whose centre lies more than 5 Å nearer the camera than the ASU's centre are disabled; `ray_trace_disco_factor 0.3` (removed speckle on the surfaces in testing); fog on.
   - `cutaway_cartoon`: the same cutaway with cartoons.
   - `interface`: only the ASU and one mate (`mate=<object>`, or the mate with the most atoms within `cutoff` of the ASU); contact residues (`byres` within 4.5 Å) as sticks, ASU contact carbons `#7FB6DE`, mate contact carbons `#E69F00`; framed with `style_frame` on the contact residues. The skill suggests running `interactions` between the two contact selections next.
4. `cell=1` shows the unit cell with `cell_color` `gray40`.
5. Visibility goes through the group: the command enables `<obj>_mates`, then enables or disables each member by name. A member of a disabled group is not drawn even when enabled, and `disable` takes object names, not selection expressions; both traps came up in testing.

The cutaway depends on the view, so the skill tells the agent to re-run `style_lattice` after turning the scene.

Not included: the transparent grey overview, which the user found hard to read, and multi-cell supercells (`symexp` reaches only ±1 cell).

## Illustrative (`styling-illustrative`)

The presets are part of `style_scene`; this skill holds the rules for when to use them (graphical abstracts, TOC graphics, large assemblies) and how to combine them with chain palettes on spheres or surfaces.

| Preset | Settings | Status |
|---|---|---|
| `goodsell` | `ray_trace_mode 1`, `ambient 1.0`, `direct 0`, `specular 0`, `reflect 0`, `ray_shadows 0`, `depth_cue 0`, `ray_trace_disco_factor 1`, `ray_trace_depth_factor 1`, `ray_trace_gain 0.1` | tested on 4HHB: exact palette colours |
| `toon` | `ray_trace_mode 3`, `ray_trace_color black`, flat lighting as `goodsell` | tested: quantizes colour (pale blue became cyan); the skill says so |
| `rubber` | `ambient 0.8`, `direct 0.2`, `specular 0` | untested |
| `xray` | `reflect 1`, `light_count 1` (BLOPIG 2024) | untested |

Assumption: `rubber` and `xray` give usable looks, validate via the stage 5 gallery; a preset that does not is dropped.

## Changes outside the styling skills

- `skills/highlighting-interactions/scripts/pymol_interactions.py`: when the two selections' atoms come from different objects, every atom and group label in the table and in the returned dicts' `atoms1`/`atoms2` is prefixed with the object name (`1ubq:A/LYS 6/NZ`). Labels are unchanged when both sides are in one object. The SKILL.md table description and the unit tests are updated.
- `pyproject.toml`: add `skills/styling-core/scripts/pymol_styling.py` to the ruff `py310` per-file target, the per-file ignores the interactions script has (`T201`, `PLC0415`, `INP001`), and the mypy `files` list. The numpy and PIL imports inside `style_blur` carry `# type: ignore[import-not-found]`, since the test environment has neither.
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
- YRB classification on a small residue set (Arg CB yellow, Arg NH1 blue, backbone O white, His uncoloured);
- ramp construction (symmetric, RGB lists, rainbow green at zero);
- lattice: `segi` encoding, operator tint assignment, cutaway classification from camera-space centres;
- `style_tidy_ss` length rule and restore;
- interactions table: object prefix only when the sides span two objects.

Live tests (`tests/live/test_live_styling.py`, against a real PyMOL as the existing live tests do):

- every global setting returns after `style_reset`, including colour space and background;
- the record survives saving and loading a `.pse`, and `style_reset` then restores;
- `interactions` then styling, and styling then `interactions`, each cleared in both orders, leave the scene as it was;
- a carved surface draws (non-background pixels in a small ray-traced render);
- `style_esp source=apbs` on a small protein loads a map, renders, and the session still answers;
- `style_render` writes the requested pixel size; `outline=auto` keeps loop pixels coloured at overview scale (5T35);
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
