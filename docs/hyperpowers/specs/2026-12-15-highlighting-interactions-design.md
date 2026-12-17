# Highlighting interactions skill design

Date: 2026-12-15
Status: approved (spec review passed; user approved 2026-12-15). Amended 2026-12-16: hydrogen handling (the `hydrogens` parameter, heavy-atom perception and grading), approved by the user during execution.

A second skill beside `skills/using-pymol`. It tells an agent how to find, grade and draw the non-covalent interactions between two selections in PyMOL, such as a ligand and its binding site or two protein chains. A classifier script ships with the skill and does the work. Each interaction is colored like Maestro's 3D Workspace and graded Good, Medium or Poor by its geometry (clashes are graded bad or ugly, and a metal contact with no target distance is listed as ungraded). Good and Medium are drawn, Poor ones are kept in disabled objects, and every grade is printed in a table.

The user supplied two guides, kept outside the repository. Where they disagreed, the value here comes from research and the source is named. This spec records those decisions; `criteria.md` in the skill carries the same tables for the agent to read.

The Python package does not change. The base spec forbids prescriptive science inside the package (`2026-11-20-pymol-hyperpowers-design.md`, Scope), so the skill and its script live under `skills/`, as `using-pymol` does, and ship through the repository's Claude Code plugin.

## Decisions

- **The skill ships a classifier script, not only prose.** Grading needs angles, ring centroids and charged-group centroids. An agent working them out by hand from `get_distance` and `get_angle` calls would be slow and make mistakes. Rejected:
  - a skill and reference with no code, where the agent computes everything itself;
  - PyMOL's native distance modes only (2, 5, 6, 7, 8), which have no halogen-bond, salt-bridge or metal mode and grade nothing.
- **The script is one file, `skills/highlighting-interactions/scripts/pymol_interactions.py`, loaded with PyMOL's `run`.** It uses only the standard library and the PyMOL API, and runs on Python 3.10. A pure geometry core works on plain atom records and can be tested without PyMOL. A thin adapter reads atoms from PyMOL and draws. Rejected:
  - a module inside the Python package, which would break the no-science rule;
  - a numpy dependency: PyMOL bundles numpy, but the tests run in the repository's virtualenv, which does not have it, and the script needs no vector maths beyond 3-vectors.
- **Grades: Good and Medium drawn alike, Poor hidden by default.** Poor interactions go into a separate `<class>_poor` distance object that is created disabled, so enabling it shows them. The printed table lists all three grades. Colour means interaction type. This was the user's choice; rejected: a different dash style per grade, and a different colour shade per grade.
- **Default classes are the core set:** hydrogen bonds (charge-assisted ones included), salt bridges, halogen bonds, π–π stacking, cation–π and metal coordination. The other classes run only when named. This was the user's choice; rejected:
  - the core set plus the weak polar contacts;
  - every class by default.
- **Colours follow Maestro's 3D Workspace.** Maestro has no metal-coordination interaction type in its Workspace, so metal contacts take the gray of its Ligand Interaction Diagram. Classes Maestro does not show get colours chosen here, labeled as such in `criteria.md`. Rejected: guide 1's green zero-order bond for metals, which no Schrödinger source supports.
- **Detection limits are the outer edges of the Poor bands, not Maestro's cutoffs.** Each class has its own grading bands, so a separate detection cutoff would only add a second number to keep in step with them. Where this differs from Maestro (π–cation: 6.0 Å here, 6.6 Å in Maestro), `criteria.md` says so.
- **Each criterion is graded separately; the interaction takes its worst criterion grade.** An interaction outside every band of any one criterion is not reported. This keeps one rule for every class and makes each band table read the same way. Rejected: weighted scores, which need weights that no source gives.
- Superseded (2026-12-16) by the **hydrogen-handling** decision at the end of this list. **The classifier needs polar hydrogens in the model and stops with an error when there are none.** Donor and acceptor perception counts the hydrogens on N and O. A Lys NZ with three H, an amide N with one and a pyridine N with none cannot be told apart reliably from heavy atoms alone in a ligand with no bond orders. The error names the `using-pymol` hydrogen steps. When the user asked for no hydrogens, `heavy=1` grades from the hydrogens but draws the dashes from the donor heavy atom, so the hydrogens can stay hidden. Rejected: a heavy-atom fallback that guesses donors, which silently grades the wrong pairs.
- **The script reads each selection extended by one bond (`(sel) extend 1`).** Correction (2026-12-16): sides are still assigned this way, but the model read also includes whole residues around the extended selections as perception context (Adapter step 4). Hydrogens bonded to a selection's atoms belong to that side, even when the selection was named before `h_add` and so lacks them (the stale-selection trap described in `using-pymol`).
- Superseded (2026-12-16) by the **C–H without `h_add`** decision at the end of this list. **Classes that need C–H hydrogens add them when they are missing.** These are the aromatic C–H···O/N and CH–π classes. The script runs `h_add` on the carbons of both selections, hides the new hydrogens and prints that it did so. `using-pymol` allows nonpolar hydrogens in the model as long as they are hidden. Rejected: computing virtual hydrogens, which is exact for aromatic C–H but ambiguous for CH2 and CH3.
- **The two selections must not share atoms.** The script stops with an error if they overlap. With disjoint sides each pair is counted once and no intra-residue pair can appear. Rejected: deduplicating overlapping selections.
- **The script turns the side-chain helper off for backbone atoms in drawn interactions.** `using-pymol` rule 4 shows a backbone atom only when it takes part in a highlighted interaction. The script knows which atoms those are, so for each drawn interaction it turns the helper off for that backbone atom, its hydrogen and the path to CA, and prints what it changed. Poor interactions do not trigger it. Rejected: leaving this to the agent, which needs two `iterate` checks that the script has already done.
- **Ranges the guides disagreed on are settled from primary sources.** Each table below says which guide it follows, or "neither". Two guide claims were wrong and are corrected:
  - guide 2's metal targets are Harding 2006 Table 1 means, whereas Harding's recommended targets are in Table 4;
  - its "target + 0.75 Å" ceiling comes from MESPEUS, not Harding.
- **Hydrogen handling (2026-12-16): a `hydrogens` parameter, `auto` by default, and heavy-atom grading where a hydrogen position is not fixed.** Live 1HSG showed why. `h_add` placed the MK1 hydroxyl H with H···Asp25 OD2 1.98 Å but H···A–X 89°, so the catalytic Asp25 H-bond was missed: a rotatable H sits wherever `h_add` put it, not where the H-bond needs it. The user also wants structures without hydrogens to work without adding arbitrary ones, and accepts heavy-atom detection and drawing as a mode of its own. So:
  - `auto` uses a placed H only where the heavy atoms fix its position (a planar N–H). It grades every rotatable donor (O–H, S–H, an sp3 N, water) from heavy atoms. A structure with no hydrogens is graded entirely from heavy atoms, with no error and no `h_add`.
  - `explicit` trusts every placed H, for prepared or simulated models.
  - `heavy` ignores hydrogens for both grading and drawing.
  - Hydrogen counts come from bond orders and formal charges where hydrogens are absent (Perception below). Where that is ambiguous (a His ring N, a ligand with no bond orders), the row says so in its note rather than the script guessing silently, which was the objection to the old fallback.

  Rejected:
  - grading a rotatable donor at its best rotamer, which reports an H-bond whose H position no model contains;
  - keeping the error and documenting the hydroxyl problem.
- **C–H without `h_add` (2026-12-16).** `aromatic_hbond` and `ch_pi` use a placed C–H where one exists and the mode trusts it; otherwise a virtual H wherever the heavy atoms fix the position, and a heavy-atom rule for methyl groups. Nothing is added to the user's model. Rejected: the earlier `h_add` step, which changes the model and places methyl H arbitrarily.
- **Flagging suspect hydrogen placements is future work.** Heavy-atom contacts can show that a placed H points away from an H-bond it could make; reporting that is out of scope here (see Out of scope).

## Skill files

```
skills/highlighting-interactions/
  SKILL.md                       # the workflow
  criteria.md                    # taxonomy, colours, cutoffs, bands, sources
  scripts/pymol_interactions.py  # the classifier
```

### SKILL.md

Frontmatter `name: highlighting-interactions`. The description gives triggering conditions only, for example: "Use when showing, highlighting, analysing or grading interactions between a ligand and a protein, or between proteins, in PyMOL: hydrogen bonds, salt bridges, halogen bonds, pi stacking, cation-pi, metal coordination, water bridges, clashes, or when asked for Maestro-style interaction colours."

Body:

1. **Prerequisite:** build the scene with `using-pymol`. Set formal charges, make the `byres` site selection and show sticks. Polar hydrogens are optional: with the default `hydrogens=auto` the script grades rotatable donors from heavy atoms anyway, and a model without hydrogens works. The salt-bridge and cation–π classes find charged groups from formal charges, and hydrogen counts on unprotonated atoms come from charges and bond orders, so charges matter here even where `using-pymol` treats them only as a protonation step. A ligand loaded from PDB format has no bond orders; load mmCIF where possible.
2. **Load the script:** `run <skill dir>/scripts/pymol_interactions.py` through `do`. It registers the `interactions` command.
3. **Call it:** `interactions lig, site` for a complex, or `interactions chain A, chain B` for an interface. Add classes by name: `interactions lig, site, classes=default+water_bridge`.
4. **Read the printed table and report from it.** Name each interaction with its grade and its key measurements.
5. **Show Poor contacts only when asked:** `enable interactions_hbond_poor`.
6. **Check:** take a screenshot, and confirm that H-bond dashes start at hydrogens except on rows the table notes as graded from heavy atoms or a virtual H (those start at the donor heavy atom), and that backbone atoms in drawn interactions are attached to their residue.

The body also carries:

- the colour legend;
- the class names;
- how to remove the objects (`delete interactions*`); correction (2026-12-16, final Codex gate): `delete interactions`, the group, which PyMOL deletes with its members; the wildcard also matched user objects whose names start with the prefix, such as `interactions_old`, against the rule that a run deletes only objects it made. The text also says that the backbone helper overrides stay after the delete;
- a Common mistakes table (charges not set; the overlapping selections error; enabling the Poor objects without being asked; reporting Maestro's cutoffs as this classifier's bands; reporting a row noted `tautomer unknown` or `bond orders missing` without that caveat);
- when to choose each `hydrogens` mode;
- a pointer to `criteria.md` for the bands and sources.

It says to read `criteria.md` when the user asks why an interaction was graded as it was, or asks for the criteria.

### criteria.md

The tables in Classes and criteria below, as agent-facing reference:

- the colour and Maestro columns;
- the band tables;
- for each disputed value, which guide it follows;
- the citation list;
- a short section on how Maestro, PLIP and the Desmond Simulation Interactions Diagram define the same interactions differently (values under Tool differences below), so the agent can explain disagreements with those tools.

## Script interface

Inside PyMOL, after `run`:

```
interactions sel1, sel2 [, classes [, name [, heavy [, quiet [, hydrogens]]]]]
```

```python
def interactions(sel1: str, sel2: str, classes: str = "default", name: str = "interactions",
                 heavy: int = 0, quiet: int = 0, hydrogens: str = "auto") -> list[dict]: ...
```

`hydrogens` comes last so that existing positional calls keep their meaning.

- `classes`: a `+`-separated list of class names, `default` or `all`; for example `default+water_bridge` or `hbond+halogen`. An unknown name raises an error that lists the valid ones. The separator is `+` because PyMOL's command parser splits arguments on commas.
- `name`: the prefix for every object made and the group that holds them. Calling again with the same `name` deletes that group's objects first. Correction (2026-12-16, backlog): a second command, `interactions_clear [name [, quiet]]` (`interactions_clear(name="interactions", quiet=0)`, registered with `cmd.extend("interactions_clear", interactions_clear)` next to `interactions`), removes an output. It checks `name` against the same pattern as `interactions`, and an existing object called `name` that is not a group raises `CmdException` with nothing deleted; it restores the name's backbone helper overrides (Adapter step 9), releases foreign members of the group to the top level, deletes the objects the command owns (members of the group with a reserved name and the type `draw` gives them) and then the group. Objects with reserved names outside the group are never deleted, and no wildcard reaches `cmd.delete`. Unless `quiet`, it prints one line: `interactions_clear: restored <k> backbone atoms; deleted <m> objects and group <name>`; `interactions_clear: restored <k> backbone atoms; no group <name>` when the group is gone but the record exists; or `interactions_clear: nothing to clear for <name>` when there is neither. When the group exists but this process has no record of the name having run (PyMOL restarted or a session was loaded), the line ends with `; no record of backbone changes for <name>, so they were left as they are`. Correction (2026-12-16, backlog): `interactions` also rejects, with `CmdException` and before any change, a `name` that PyMOL would not keep as given, because a renamed group or object escapes the rerun and `interactions_clear`: `cmd.get_legal_name` differs for the name (a selection keyword such as `b` becomes `b_`) or for an object name built from it (cut at 255 characters). Correction (2026-12-16, backlog): `interactions` also rejects, with `CmdException` and before any change, the names `all`, `none`, `sele`, `enabled`, `visible`, `center` and `origin` in any case, from a fixed list rather than `cmd.get_legal_name` alone, which keeps `sele`, the selection PyMOL replaces on every click. Correction (2026-12-17, backlog 2): after each run that publishes, the session attribute `cmd._pymol.session.hp_interactions` maps the name to the sorted list of objects the run drew, which a .pse saves. When the name has a list entry, a re-run and `interactions_clear` delete only the group members on the list that have the type `draw` gives them; a name with no entry (a group drawn by an earlier build, or one whose list a merge load replaced) keeps the reserved-name and type rule. Every other member is moved to the top level. A re-run that would draw an object under the name of a member it does not own deletes its staged objects and raises `CmdException("object '<obj>' in group '<name>' was not created by this command; choose another name")`, leaving the old output as it was. `interactions_clear` removes the name's entry, and each call first drops the entries whose name is gone or no longer a group. The clear counts the name as having a record when the list has an entry for it or a claimed atom names it (step 9), so the `no record of backbone changes` ending appears only when neither does, and no longer after a session load. Correction (2026-12-17, backlog 3): a run that draws nothing removes the name's list entry instead of recording an empty list. `interactions` checks the reserved words before the rule that an existing object that is not a group is refused, so `name=sele` reports the reserved message even when a selection `sele` exists; `interactions_clear` still does not check reserved words.
- `heavy`: draw hydrogen-bond and water-bridge dashes from the donor heavy atom instead of its hydrogen (for scenes where the user asked for no hydrogens). Grading is unchanged. Rows graded from heavy atoms or from a virtual H are always drawn from the donor heavy atom, since there is no placed H to draw to.
- `quiet`: suppress the printed table. The return value is unchanged.
- `hydrogens`: `auto`, `explicit` or `heavy` (Hydrogen handling below). Any other value raises an error that lists the three. `hydrogens=heavy` draws every dash from heavy atoms whatever `heavy` says.
- `out`: Correction (2026-12-16, backlog): an eighth parameter, `out` (default empty string), comes after `hydrogens`, so every existing positional call keeps its meaning: `interactions sel1, sel2 [, classes [, name [, heavy [, quiet [, hydrogens [, out]]]]]]`, `interactions(sel1, sel2, classes, name, heavy, quiet, hydrogens, out)`. It names a file to write the table to (Printed table). Surrounding whitespace is stripped, and an empty value means no file was asked for; a relative path resolves against PyMOL's working directory and is reported absolute. A table within the output budget prints in full and `out`, when given, is written as well. With `quiet=1` the command prints nothing, writes `out` when given and writes no automatic file; when `out` cannot be written it raises `CmdException("could not write <path>: <reason>")` after drawing, so the failure is not silent and the drawn output stays. Correction (2026-12-16, backlog): a leading `~` or `~user` in `out` expands to that home directory before the path is resolved, as PyMOL's own file commands do; an unknown `~user` stays as written. Correction (2026-12-17, backlog 2): `out` must be a `str` or `None` (the same as `""`), checked before anything is drawn, or the command raises `CmdException("out must be a file path")`. The destination is written by kind after symlinks are resolved: a new path or an ordinary regular file is replaced atomically through a staging file and a rename, except that when the directory refuses the staging file and the destination exists it is written in place; a hard-linked file, a file another user owns, or a file that is not regular (`/dev/null`, a FIFO) is written in place, keeping its links, owner and kind; an in-place write can leave the file truncated if it fails; a directory (`Is a directory`) and a regular file this process cannot write (`Permission denied`) are refused with `could not write <path>: <reason>`. A new `out` file follows the umask; the automatic file stays 0600. Correction (2026-12-17, backlog 3): the in-place write opens the resolved target without following a symlink and without creating it, checks that it is the file that was classified (same device and inode), truncates only a regular file, and refuses with `destination changed before writing` otherwise; the in-place fallback of the atomic replace is bound the same way; a symlink present when the command starts is still followed.
- Uses PyMOL's current state.
- Return: one dict per interaction with these keys:
  - `class` and `grade` (`"good"`, `"medium"`, `"poor"`; `"bad"` or `"ugly"` for clashes; `"ungraded"` for a metal contact with no target distance);
  - `atoms1` and `atoms2`, lists of atom labels such as `B/ASP 29/N` or a ring label `B/PHE 82/ring6`; Correction (2026-12-16, final review): an atom with an alternate location carries it after the name, `B/MET 70/SD (alt A)`, so the rows of two conformers can be told apart; and `clash` skips a pair whose two atoms carry different non-empty alternate locations, since those conformers do not coexist; Correction (2026-12-16, backlog): a ring label or charged-group label gains ` (alt X)` when at least one of its atoms has an alternate location and every atom that has one has the same letter X (`B/PHE 82/ring6 (alt A)`), so two ring conformers give two rows; atoms with mixed letters give no suffix;
  - `via`, the labels of an external water or metal the interaction passes through (water bridges, metal contacts with a metal outside both selections), or an empty list;
  - `measures`, a dict of named values in Å and degrees;
  - `note`, a string, possibly empty;
  - `drawn`, a bool;
  - `object`, the distance object it was added to, or `None` when `drawn` is false because the row is not drawn at all (`ungraded` metal contacts).

Errors are raised as `pymol.CmdException` with a one-line message, which `do` reports. The errors:

- a selection matched no atoms;
- the selections overlap;
- an unknown class;
- a `heavy` or `quiet` value other than 0 or 1, or a `hydrogens` value other than the three modes.

The earlier "no polar hydrogens" error is removed (decision: hydrogen handling).

### Objects

- One distance object per class and visible grade group, named `<name>_<class>` for Good and Medium and `<name>_<class>_poor` for Poor, which is created disabled. Clashes are the exception: `<name>_clash_bad` (orange) and `<name>_clash_ugly` (red), both enabled, so each has its own `dash_color`.
- Each object's `dash_color` is set from the palette. Colours are defined with `set_color` under the names `hp_<class>`.
- Distance labels are hidden, because the table carries the numbers. `show labels, <name>` brings them back.
- Ring and charged-group centroids are pseudoatoms in `<name>_centroids`, which is hidden. Dashes to a centroid end at its pseudoatom.
- Every object goes into the group `<name>`.
- An object is created only when it has at least one interaction.

Repeated `cmd.distance` calls with the same object name append to it. This was checked in PyMOL 3.2.0: three calls gave one object with three pairs, and `dash_color` set per object.

### Printed table

The table has one row per interaction, sorted by class (in the order of the class table below), then by grade in the order good, medium, poor, ugly, bad, ungraded, then by the row's first distance measure. The columns are:

- class;
- grade;
- the side-1 atom or group;
- the side-2 atom or group;
- the measurements, e.g. `H..A 1.92  D..A 2.88  D-H..A 164  H..A-X 121`;
- drawn (`yes`, or `poor` for interactions kept in a Poor object);
- note.

After the table come:

- one line per class: its counts per grade;
- the backbone helper overrides applied;
- the `hydrogens` mode, and how many rows were graded from heavy atoms and how many from a virtual H.

Correction (2026-12-16, backlog): a table longer than the output budget is written to a file instead of printed, because `do` cuts output longer than the plugin's limit and an agent reading the cut table lost rows silently. The budget is the limit the plugin reads from `PYMOL_HP_MAX_OUTPUT_CHARS` with its own rules (`max_output_chars()`: unset, empty or not parseable as a float gives 8000, otherwise `int(float(value))`), read at call time, with a non-finite value (`inf`, `nan`) giving 8000; the table budget is that limit minus 1,000 characters, floored at 0, which leaves room for the echoed command and warnings, so a limit of 1000 or less spills every table. In place of the table the command prints `Table: <n> rows, <c> characters, more than this output allows; full table written to <absolute path>`, then the per-class count lines, the clash radii note when present, `Backbone overrides: <k> atoms (listed in the file)`, and the hydrogens line. The file is `out` when given, otherwise `<tempfile.gettempdir()>/pymol-interactions-<name>-<YYYYmmdd-HHMMSS>.txt`, with `-2`, `-3`, ... appended to the stem when the name exists; it holds the table exactly as it would print, UTF-8. When the file cannot be written, the command prints `could not write <path>: <reason>` followed by the full table. With `quiet=1` nothing spills (Script interface, `out`).

## Script architecture

### Core (no PyMOL imports)

- **`Atom`:** a dataclass with:
  - `key` (object name and index);
  - `elem`, `name`, `resn`, `resi`, `chain`;
  - `coord`;
  - `formal_charge`;
  - `vdw`;
  - `side`: 1 or 2 for the two selections; 3 for external waters and metals (see Adapter), which only the `water_bridge` and `metal` detectors use as participants; 0 for atoms reached only through the one-bond extension, which every detector uses only as angle and plane partners, never as participants;
  - `is_water`;
  - `is_protein`;
  - `neighbors`, a list of `(key, bond order)` pairs.

  A `Structure` holds the atoms and looks atoms up by key.
- **Vector helpers:** subtract, dot, cross, norm, angle and centroid. The plane normal uses Newell's method, which gives a plane through the points' centroid and each atom's deviation from it.
- **Neighbour grid:** a spatial hash with 6.0 Å cells, the largest search distance of any class, so every class searches one grid. The goal is a ligand against its site in under 2 s, and one chain against another, about 300 residues each, in under 30 s, inside PyMOL. Assumption: these times hold on the user's laptop; validate in the live test by timing a 1HSG chain A against chain B run.
- **Perception:**
  - **Polar hydrogen:** H bonded to N, O or S.
  - **Hydrogen count** of an N, O or S: the number of hydrogens it carries, defined under Hydrogen handling below. Every rule here that counts hydrogens on N, O or S uses this count, with one exception. Correction (2026-12-16, Task 8): metal donor typing decides carboxylate (`ASPGLU_O`) and carbonyl (`CO`) from placed hydrogens only, because Asp and Glu usually carry no formal charge, so an implicit count would read a carboxylate O bound to a metal as an acid O–H. Its ring test for N uses the perception context.
  - **Donor:** N, O or S whose hydrogen count is at least 1.
  - **Acceptor:** every O. An N with formal charge 0 or below and at most two bonded atoms, hydrogens included (counted by its hydrogen count). An S with at most two heavy neighbours and a hydrogen count of 0 (thioether, thiolate). The S acceptors are used only by the halogen-bond class.
  - **sp2 acceptor**, for the out-of-plane check: a ring N in an aromatic ring, or an O with exactly one heavy neighbour that is sp2 by bond order. That is: its bond to that neighbour has order 2; or it has a hydrogen count of 0 and the neighbour has an order-2 bond to another terminal O or N (a carboxylate or carboxylic acid); or, only when the residue has no bond above order 1, its hydrogen count is 0 and the neighbour has three neighbours. A hydroxyl O whose bond has order 1 is not sp2. Correction (2026-12-16): this first read "an O whose single heavy neighbour has three neighbours", which made the MK1 hydroxyl O4 in 1HSG sp2 whenever its carbon carried no H.
  - **Aromatic ring:** a 5- or 6-membered cycle in the bond graph, whose ring atoms are C, N, O or S and lie within 0.15 Å of their Newell plane. In addition, every ring carbon must have a bond of order 2 or 4, unless the molecule has no bond of order above 1 at all; ligands loaded without bond orders still get their rings. A ring is reported with its atoms, centroid and normal.
  - **Charged groups:** an atom with a nonzero formal charge, plus its resonance partners. These are the other atoms of the same element bonded to the same central C, P or S, together with that central atom. A carboxylate is {C, O, O}, a guanidinium {CZ, NE, NH1, NH2} and Lys {NZ}. The group's sign is the sum of the formal charges, and its centroid is the mean of its atoms. Two charged atoms that share a central atom form one group.
  - **Metal:** element Na, K, Mg, Ca, Mn, Fe, Co, Ni, Cu or Zn.
- **Grading:** a band table maps a criterion to an ordered list of `(grade, low, high)` intervals. Grading a measure returns the first interval containing it, or nothing. An interaction's grade is the worst grade across its criteria. If any criterion returns nothing, the pair is not an interaction.
- **Detectors:** one function per class, `detect_<class>(structure, grid) -> list[Interaction]`. Each finds candidate pairs across the two sides and computes the measures. It then grades them, fills the note, and records the atoms to draw between. Rings and centroids are drawn as centroid points. The `hydrogens` mode is an attribute of the structure, `Structure.hydrogen_mode` (default `"auto"`), set by the adapter when it reads the model, so every detector that depends on the mode (`hbond`, `aromatic_hbond`, `ch_pi`, `water_bridge`, `clash`) reads it there and the detector signature does not change (amended 2026-12-16).

### Hydrogen handling (added 2026-12-16)

This subsection defines the hydrogen count used by Perception and which hydrogens each class grades with, for the three `hydrogens` modes. Under `heavy` the structure is read without hydrogens, so no detector sees them.

**Perception context.** Hydrogen counts, planar-N tests, virtual H, aromatic-ring membership of an acceptor or donor, the five-membered-ring rule and acceptor planes all use every atom the adapter read, whatever its side. Side numbers decide only which atoms take part in an interaction. So an atom-limited selection (one backbone N, say) is perceived exactly as it is when its whole residue is selected.

**Hydrogen count of an N, O or S.**

- Under `auto` and `explicit`, when the atom's residue has at least one placed hydrogen, the count is the number of placed hydrogens bonded to the atom. A residue with hydrogens was protonated by the user's preparation, so a polar atom in it with none has none.
- Otherwise the count is implicit. The target valence is 3 for N, 2 for O and 2 for S, adjusted by the formal charge (N⁺ 4, N⁻ 2, O⁻ 1, O⁺ 3, S⁻ 1). The count is that target minus the sum of the orders of its bonds to covalent heavy neighbours (bonds to metals excluded), with an order-4 (aromatic) bond counting 1.5, rounded down and floored at 0.
- **Five-membered aromatic rings** (rings found by the aromatic-ring rule) override the implicit count for each ring N that has two ring neighbours and no other heavy neighbour, because PyMOL's Kekulé orders pick a His tautomer arbitrarily and aromatic flags give none:
  - when the ring has a ring N with a third heavy neighbour (1-methylimidazole, an N-aryl pyrazole), each such N counts 0, or 1 if the ring's net formal charge is positive (added 2026-12-16, Task 8 review: that substituted N already supplies the ring's lone pair);
  - when the ring has an O or S with two ring neighbours (oxazole, thiazole), each such N counts 0. Correction (2026-12-17, backlog 2): each such N counts 1 if the ring's net formal charge is positive, and 0 otherwise, because an N-protonated thiazolium N carries the ring's charge and its H; counting 0 made it an acceptor and never a donor. An N-methylthiazolium N has a third heavy neighbour and is unchanged;
  - when it has exactly one such N (pyrrole, indole, Trp NE1), that N counts 1;
  - when it has two or more (imidazole, His, pyrazole, triazoles), each counts 1 if the ring's net formal charge is positive. Otherwise each is **tautomer unknown**: it is both a donor with count 1 and an acceptor, and every row that uses it as either carries the note `tautomer unknown`.
- **Six-membered aromatic rings whose ring bonds are all order 1** (a ring found without bond orders): each ring N with two ring neighbours and no other heavy neighbour counts 0, or 1 when its formal charge is +1 (pyridinium), since single-bond counting would give every pyridine N an H. With bond orders present the count above holds, which keeps a 2-pyridone N–H.
- **Charged resonance groups** (correction, 2026-12-16, final review): a central atom with two or more terminal neighbours of the same element, N or O (a terminal has one covalent heavy neighbour), forms a group with them when the group carries a nonzero net formal charge (the central atom's and the terminals' charges summed) or has a bond of order 4 between the central atom and a terminal. Each terminal without placed hydrogens then counts floor((T − B) / n): n is the number of terminals, T the sum of their neutral target valences plus the group's net charge, and B the sum of their bond orders to covalent heavy neighbours (order 4 counting 1.5). So each carboxylate O counts 0 and each amidinium or guanidinium terminal N counts 2, whichever atom carries the charge and whichever Kekulé form or aromatic order the file gives; the per-atom count read the charge from one atom only, so a charge on the other atom, or PyMOL's order-4 amidine (3PTB benzamidine), made an amidinium N a rotatable donor and acceptor and a carboxylate O a donor. A neutral group with only orders 1 and 2 keeps the per-atom count, so a carboxylic acid keeps its O–H. Correction (2026-12-16, final re-review): the group count applies only when T − B is a multiple of n; otherwise each terminal keeps its per-atom count. Rounding down took the remaining O–H from a phosphate or phosphonate monoanion (H2PO4⁻, a phosphate monoester at pH 7, T − B = 1 or 2 over n = 3 or 4) and from HPO4²⁻. Correction (2026-12-16, backlog): a terminal O bonded to an N whose bond-order sum to covalent heavy neighbours is at least 4 (order 4 counting 1.5) counts 0, ahead of the group count and the per-atom count; it covers nitro, nitrate, aromatic N-oxides, nitrones and amine oxides whatever the formal charges, and a hydroxylamine O (N sum 3) keeps its O–H. Correction (2026-12-16, backlog): the order-4 trigger reads only the bond between the central atom and a terminal, not an order-4 bond elsewhere on a terminal. Correction (2026-12-16, backlog): in a residue with no bond above order 1 the group terminals count floor((T − B) / n) without the divisibility condition, because the missing double bond makes the per-atom fallback over-count (a carboxylate reads 0 and 0, an amidinium 2 and 2); with bond orders the divisibility condition stays. Correction (2026-12-17, backlog 2): a terminal O also counts 0 when its N has exactly three covalent heavy neighbours, at least two of them terminal O (one covalent heavy neighbour each), because a nitro or nitrate group in a residue without bond orders has an N bond-order sum of 3 and its O read as hydroxyls. An N with one terminal O (an N,N-dialkylhydroxylamine) keeps its O–H, and an N with two heavy neighbours (nitrite, nitroso) is unchanged.
- **Missing bond orders:** in a residue of two or more heavy atoms, not water, with no bond above order 1, implicit counts come from single bonds, so a carbonyl O reads as a hydroxyl. Every row whose donor or acceptor in such a residue has an implicit count carries the note `bond orders missing`. A truly saturated ligand gets the note too; it is harmless there.

**Hydrogen count of a C:** the number of placed hydrogens when it has at least one (and the mode is not `heavy`), otherwise 4 minus the sum of its bond orders as above, floored at 0. Carbons are usually unprotonated after a polar-H preparation, so a residue having hydrogens does not make a bare carbon count 0. Correction (2026-12-16, Task 10 gate): in a five- or six-membered aromatic ring whose ring bonds are all order 1 (a ring found without bond orders), a ring carbon without placed hydrogens counts 3 minus its covalent heavy neighbours, floored at 0, since single-bond counting would give a benzene carbon two H and its fixed aromatic C–H would be lost. Correction (2026-12-16, backlog): that rule applies per residue, as the code does (a ring is judged by whether its residue has a bond above order 1, as for the other bond-order rules), not per molecule. Correction (2026-12-16, backlog): in a residue with no bond above order 1, a carbon whose only covalent heavy neighbour is a C at most 1.25 Å away is sp (a terminal alkyne carbon): it counts 1 H and is not a methyl, since a C≡C bond is about 1.20 Å and a C–C single bond about 1.53 Å.

**How a donor is graded.** Each N, O or S donor falls into exactly one of three kinds:

- **Placed:** it carries placed hydrogens that the mode trusts. `explicit` trusts every placed H. `auto` trusts placed H only on a planar N (below). `heavy` trusts none. Graded by the H-bond table from each placed H, as before.
- **Virtual:** a planar N whose hydrogen positions the heavy atoms fix, with no trusted placed H. Graded by the H-bond table from each virtual H, with the note `virtual H`. Correction (2026-12-16, Task 9): a virtual donor gives one row per acceptor, from its best-graded virtual H, because every virtual-H row is drawn from the same donor N and two rows would be the same dash.
  - A **planar N** is an N in an aromatic ring, an N with a bond of order 2 or 4, or an N bonded to an atom that has a bond of order 2 or 4 (amide, guanidinium, amidine, aniline).
  - The position is **fixed** when the N has two heavy neighbours and count 1: the H lies on the external bisector of the two N→neighbour unit vectors, in their plane. It is also fixed when the N has one heavy neighbour Y and count 2: both H lie in the plane of N, Y and another neighbour Z of Y, at 120° to N→Y, one each side. Any choice of Z gives the same pair.
  - N–H is 1.01 Å. A planar N with any other pattern (for example an imine N–H with one heavy neighbour) is rotatable.
- **Rotatable:** every other donor: O–H, S–H, an sp3 N (NH₃⁺, amine NH₂ and NH), water, and a planar N without a fixed pattern. Graded by the heavy-atom H-bond table (Classes and criteria), with the note `graded from heavy atoms`.

A placed H on a rotatable donor is ignored under `auto` for grading, drawing and clashes, because its position is wherever `h_add` put it.

**Which end is drawn.** Placed rows draw from the H, or from the donor heavy atom with `heavy=1` or `hydrogens=heavy`. Virtual and rotatable rows always draw from the donor heavy atom.

**C–H donors** (`aromatic_hbond`, `ch_pi`). The C–H is placed when the mode trusts placed C–H: `explicit` always, `auto` for every carbon except a methyl. Otherwise:

- A **virtual** C–H, 1.08 Å, for a carbon whose H positions its heavy neighbours fix:
  - sp2 (in an aromatic ring, or with a bond of order 2 or 4) with two heavy neighbours: on the external bisector;
  - sp2 with one heavy neighbour: the planar NH₂ construction above;
  - sp3 with three heavy neighbours: opposite the sum of the three unit vectors;
  - sp3 with two heavy neighbours u₁ and u₂: with b the unit vector along −(u₁ + u₂) and n the unit vector along u₁ × u₂, the two H are at 1.08·(cos 54.75°·b ± sin 54.75°·n), the tetrahedral pair.
  - Correction (2026-12-17, backlog 2): a terminal alkyne carbon with count 1: on the line from its neighbour through the carbon, 1.06 Å beyond the carbon. A terminal alkyne carbon has one covalent heavy neighbour, a C, bonded by order 3 when its residue has bond orders, or at most 1.25 Å away when it has none. Without this the alkyne C–H had no position and gave no `ch_pi` row.
- A **methyl** carbon (sp3, one heavy neighbour) is rotatable. Only `ch_pi` can use one; it is graded by the heavy-atom CH–π rule.

Rows that use a virtual C–H carry `virtual H`; rows from a methyl graded from heavy atoms carry `graded from heavy atoms`. Both are drawn from the C, since there is no placed H to draw to.

**Notes on one row.** A row can need several notes. They are joined with `"; "` in this order, each at most once: the grading basis (`virtual H` or `graded from heavy atoms`), `either may donate`, `tautomer unknown`, `bond orders missing`, then the class's own notes in the order its section gives them (for H-bonds: `charge-assisted` or `short charge-assisted (Steiner strong)`, or `shorter than typical; check for a clash`).

**Counts in the table footer.** A row counts as graded from heavy atoms when its note contains `graded from heavy atoms`, and as using a virtual H when it contains `virtual H`.

### Adapter (PyMOL)

1. Normalise the arguments: `heavy` and `quiet` arrive as strings when the command is typed (`"0"` is truthy), so each is converted with `int()` and must be 0 or 1; `classes` is split on `+` and validated; `hydrogens` is stripped, lowercased and must be one of the three modes.
2. Check the selections: they are non-empty and disjoint. (Polar hydrogens are no longer required.)
3. Removed 2026-12-16: the script no longer runs `h_add` (decision: C–H without `h_add`).
4. Read `cmd.get_model(f"byres (({sel1}) extend 1 or ({sel2}) extend 1) or <external>", state)`, where `<external>` is the water and metal selection below. Correction (2026-12-16): this read `({sel1}) extend 1 or ({sel2}) extend 1`, which cuts the bond graph that hydrogen perception needs: a selected backbone N's carbonyl O, the rest of an aromatic ring. Whole residues around the extended selections supply it, including the neighbouring residue across a peptide bond. Assign sides: atoms in `(sel1) extend 1` that are in `sel1` or are hydrogens bonded to a `sel1` atom are side 1, likewise side 2; external waters and metals are side 3; every other atom read is side 0. Under `hydrogens=heavy`, hydrogens are dropped here.
5. Set `Structure.hydrogen_mode` to the mode and run the detectors.
6. Delete the old group. Correction (2026-12-16, backlog): the old output is no longer deleted first, because a rerun that failed while drawing lost the old output and the new. The run picks a prefix `_hp_<8 random hex digits>_` that no existing object name starts with, and steps 7 and 8 stage the new output as `<prefix>new_<suffix>`, where `<suffix>` is the final name without its `<name>_` prefix; a failure while staging deletes exactly the staged objects and changes nothing of the old output. A commit then releases foreign members of the old group to the top level, renames each owned old object to `<prefix>old_<suffix>` and the old group to `<prefix>old_group` with `cmd.set_name`, renames each staged object to its final name and groups them under `name`, deletes the `<prefix>old_` objects and the old group, and only then runs step 9. A failure in the renames or the grouping is undone in reverse order: a group called `name` that this run created has each member ungrouped and is deleted, the staged objects get their staged names back, the old objects and the old group get their own names back, and the staged objects are deleted, so the old output is back under its own names. If an undo call itself fails, the error lists every `<prefix>` object left in the session. A failure while deleting the old output or in step 9 leaves the new output published and re-raises. Foreign members released before the commit stay at the top level in every case.
7. Make the pseudoatoms and add the distances. Correction (2026-12-16, backlog): under their staged names (step 6).
8. Set the colours, hide the labels and disable the Poor objects. Correction (2026-12-16, backlog): on the staged objects, before they are renamed and grouped (step 6).
9. Apply the backbone helper overrides for every drawn endpoint that is a backbone atom of a protein residue. Correction (2026-12-16, backlog): this runs after the new output is published and the old output deleted (step 6), so a failure here leaves the new output in place. Correction (2026-12-16, final Codex gate): drawn includes the `clash` grades `bad` and `ugly`; the code first applied overrides for `good` and `medium` rows only, which left a backbone clash endpoint detached. The atoms set are the endpoint and its path to CA: N → N, CA and the hydrogen on N; O → O, C and CA; C → C and CA; CA → CA. A hydrogen endpoint on a backbone N takes the N path. Correction (2026-12-16, backlog): every atom set is recorded in one registry shared by all output names, which maps the atom (object name, atom index) to its prior value, the atom's own setting before the first run that touched it or "unset" when it had none, and to the set of output names that use it. Step 9 first restores this name's previous overrides, then applies the new ones. Applying, an atom with an entry gains the name and gets no PyMOL call; otherwise its prior value is read, `cmd.set` sets it to 0 and only then is the entry created. Restoring, an entry that other names still hold loses the name; for the last name, `cmd.unset` (for "unset") or `cmd.set` to the prior value runs, and only then is the entry dropped; an atom that no longer exists is skipped and its entry dropped. A call that raises leaves that atom's entry as it was, so the registry always matches the calls that succeeded. The registry lives in the PyMOL process under `sys.modules["pymol_interactions_state"]`, so running the script file again keeps it, and it records which output names have run; it is lost on restart or session load. The atoms are taken from the structure the run read, so under `hydrogens=heavy` the hydrogen on a backbone N is no longer set, and the `Backbone helper overrides:` line lists exactly the atoms the rows need. Correction (2026-12-16, backlog): step 9 reconciles instead of restoring then applying, because a new-atom `cmd.set` that failed before a later shared atom was re-added left that atom held only by another name, and clearing that name then restored it under the published output. First every needed atom that already has an entry gains the name, with no PyMOL call; then the atoms this name held that the new rows no longer need are restored by the rules above; last the needed atoms without an entry are applied. An atom both runs need is never unset and set again, and keeps its recorded prior. Correction (2026-12-16, backlog): the record is tied to the loaded session by a generation token: the registry carries a random origin and a counter that every registry write advances, and mirrors both into PyMOL's session storage (`cmd._pymol.session`), which a .pse saves and which loading a .pse replaces. Before every read or write the registry compares its token with the one the storage carries, and on a mismatch or when the storage carries none it discards its entries and the names that ran, with no PyMOL call, because the atom indices of a loaded session can name other atoms. So the record is discarded when a session (.pse) is loaded, including a merge load (`partial=1`), which also replaces the storage, and `interactions_clear` then reports no record and leaves the helper values as they are; a .pse saved after the last write carries the current token and keeps the record. The record is not discarded by `reinitialize` or `delete all`, which keep the storage. Correction (2026-12-16, backlog): entries are matched by atom identity, not by index alone. An entry is keyed by the atom's object name, segi, chain, resi, name and alt, because adding or removing atoms (`remove`, `h_add`, removing alternate locations or waters) renumbers the atoms after them, and an index-keyed entry then restored the atom that took the old index, left the moved atom at 0, and in a re-run made `cmd.set` skip a new atom at a reused index. Applying, a needed atom is looked up by its identity and set through the index of the structure the run read. Restoring, the atom is found again by its identity with one `iterate` over its object (a selection built from the identity was rejected, since PyMOL reads a quoted resi `"-4"` as a range and splits a quoted name at `+`); an identity that matches no atom, or more than one, is skipped and its entry dropped. Correction (2026-12-17, backlog 2): the registry, its generation token and the identity matching are replaced by claims on the atoms. A changed atom carries `p.hp_ix_prior` (its own value before the first claim, or `-1` when it had none), `p.hp_ix_holders` (the names that hold it, separated by spaces) and `p.hp_ix_mark` (`1`, found by the selection `p.hp_ix_mark = 1`), all three written by one `cmd.alter` per change. Applying writes the claim before `cmd.set` sets the atom to 0, and every needed atom is set to 0 on every run; restoring drops this name from `holders` and, for the last holder, removes the claim only after `cmd.unset` or `cmd.set` to the prior returns. The claims are saved in a .pse and copied by `cmd.create`, so `interactions_clear` restores after a session load and restores such copies too; a re-created atom, a reloaded file and the atoms after `reinitialize` or `delete all` start unclaimed.
10. Print the table and return the rows.

The external atoms are waters and metals outside both selections, read as side-3 atoms: `((solvent and elem O) within 4.1 of (sel1)) and ((solvent and elem O) within 4.1 of (sel2))` for `water_bridge`, and `(metals within 3.5 of (sel1)) and (metals within 3.5 of (sel2))` for `metal`, so an external metal counts only when both selections coordinate it. Correction (2026-12-16): the selection first read `metals within 3.5 of (sel1 or sel2)`, which reported a Mg held only by protein side chains (3EQC, Asn195 and Asp208) as a ligand–site contact, against the Metal coordination rule's "a Zn held by the protein and bound by the ligand". A binding-site selection built from `polymer.protein` leaves out the waters and the metal ions, which are the atoms these two classes need. The adapter registers the command with `cmd.extend("interactions", interactions)` when it runs inside PyMOL.

## Classes and criteria

All distances are in Å and all angles in degrees. One boundary rule governs every table: a band "a–b" is the half-open interval [a, b); "≤x" means [0, x) and "<x" the same; "≥x" and ">x" mean [x, ∞) for distances and [x, 180] for angles; an angle band ending at 180 includes 180. So a value exactly on a shared edge always belongs to the band that starts there (H···A of exactly 2.5 Å is Poor, not Medium). The script stores every band in this form, and the band-edge tests check it. "deriv." marks a band derived here from a source's reported distribution (its peak plus a margin) rather than stated by the source.

### Class table

| Class (`classes` name) | Default | Colour (RGB) | Colour source | Drawn between |
|---|---|---|---|---|
| Hydrogen bond (`hbond`) | yes | yellow (255, 255, 0) | Maestro 3D | donor H and acceptor (the donor heavy atom for virtual and rotatable donors) |
| Salt bridge (`salt_bridge`) | yes | magenta-pink (249, 86, 239) | Maestro 3D | the closest heteroatom pair of the two groups |
| Halogen bond (`halogen`) | yes | purple (170, 0, 255) | Maestro 3D | X and acceptor |
| π–π stacking (`pi_pi`) | yes | sky blue (6, 197, 255) | Maestro 3D | ring centroids |
| Cation–π (`cation_pi`) | yes | dark green (70, 140, 0) | Maestro 3D | cation-group atom nearest the group centroid, and ring centroid |
| Metal coordination (`metal`) | yes | gray (128, 128, 128) | Maestro LID | metal and donor atom |
| Aromatic C–H···O/N (`aromatic_hbond`) | no | pale cyan (152, 254, 255) | Maestro 3D | H and acceptor |
| CH–π (`ch_pi`) | no | teal (0, 160, 160) | chosen here | H and ring centroid |
| C–F···C=O (`cf_carbonyl`) | no | lime (160, 220, 0) | chosen here | F and carbonyl C |
| Chalcogen (`chalcogen`) | no | olive (160, 160, 0) | chosen here | S and acceptor |
| Amide–π (`amide_pi`) | no | slate (90, 110, 200) | chosen here | amide centroid and ring centroid |
| Sulfur–π (`sulfur_pi`) | no | dark gold (200, 160, 0) | chosen here | S and ring centroid |
| Anion–π (`anion_pi`) | no | brown (150, 75, 0) | chosen here | anion-group atom nearest its centroid, and ring centroid |
| n→π* (`n_pi_star`) | no | light pink (255, 170, 200) | chosen here | O and carbonyl C |
| Water bridge (`water_bridge`) | no | blue (0, 0, 255) | Desmond SID | each leg: H or heavy atom, and water O |
| Clash (`clash`) | no | bad orange (255, 136, 0), ugly red (255, 0, 0) | Maestro 3D | the two atoms |

The Maestro RGB values were sampled from Schrödinger screenshots and are accurate to about ±5. Sources:

- the Maestro 11 reference guide, §3.4;
- the Schrödinger 2019-4 visualization tutorial, Fig. 4-5.

Neither guide's metal colour had a source.

### Hydrogen bond (follows guide 1 on D···A, guide 2 on the angle floor)

| Criterion | Good | Medium | Poor |
|---|---|---|---|
| H···A | 1.7–2.1 | 1.6–1.7, 2.1–2.5 | <1.6, 2.5–2.8 |
| D···A | 2.6–3.0 | 2.5–2.6, 3.0–3.3 | <2.5, 3.3–3.6 |
| D–H···A | ≥150 | 130–150 | 120–130 |
| H···A–X | 110–150 | 90–110, 150–180 | — |
| H out of the acceptor plane (sp2 acceptors only) | ≤25 | 25–40 | 40–90 |

- **H···A–X:** X is each heavy neighbour of the acceptor, and the worst angle counts. Below 90° there is no H-bond; this follows Maestro's minimum acceptor angle.
- **Out-of-plane angle:** the angle between the A→H vector and the acceptor's plane. For an sp2 O, that plane passes through its single heavy neighbour and that neighbour's other neighbours. For a ring N, it is the Newell plane of the aromatic ring it belongs to (the smaller ring when it is in two). It applies to sp2 acceptors only.
- **Charge-assisted:** when the donor is in a cationic group and the acceptor in an anionic one, the note says `charge-assisted`. A D···A below 2.5 Å in such a pair grades Medium rather than Poor, with the note `short charge-assisted (Steiner strong)`, because Steiner's strong class covers D···A 2.2–2.5 Å. In any other pair, H···A below 1.6 Å carries the note `shorter than typical; check for a clash`.
- **Sources:**
  - Bissantz 2010: D···A medians are 2.75 Å (C=O···HO) and about 2.9 Å (C=O···HN), ±0.1 Å; D–H···A is generally above 150°; out-of-plane deviation is below 25–30°.
  - Baker & Hubbard 1984 set 120° as the floor.
  - Steiner 2002 Table 2 is a strength scale; it is used only for the charge-assisted note.
  - Maestro detects at H···A ≤ 2.8 Å, D–H···A ≥ 120° and H···A–X ≥ 90°.
- **Virtual H rows** (planar N donors without a trusted placed H) use this table unchanged.

### Hydrogen bond graded from heavy atoms (`hbond`, rotatable donors; added 2026-12-16, neither guide)

Used for every rotatable donor (Hydrogen handling). The class name and colour are those of `hbond`; the rows go into the same objects. Each rotatable donor and acceptor pair gives at most one row, whatever number of hydrogens the donor carries.

| Criterion | Good | Medium | Poor |
|---|---|---|---|
| D···A | 2.6–3.0 | 2.5–2.6, 3.0–3.3 | <2.5, 3.3–3.6 |
| X–D···A | 89.5–129.5 | 75.5–89.5, 129.5–143.5 | 68.5–75.5, 143.5–150.5 (deriv.) |
| D···A–X | 110–150 | 90–110, 150–180 | — |
| D out of the acceptor plane (sp2 acceptors only) | ≤25 | 25–40 | 40–90 |

- **D···A** keeps the H-bond table's bands, including the charge-assisted rule (below 2.5 Å in a cation–anion pair grades Medium, with the same note).
- **X–D···A:** X is each covalent heavy neighbour of the donor; the worst angle counts. A donor with no heavy neighbour (water) has no such angle and skips this criterion. Derivation: a rotatable H lies on a cone at about 109.5° to X–D, so the smallest angle any rotamer makes between D→H and D→A is |X–D···A − 109.5°|. With D–H 0.97 Å and H···A 1.9 Å, the angle at D that corresponds to D–H···A of 150°, 130° and 120° is 20.0°, 33.6° and 40.6°, which gives the ±20°, ±34° and ±41° bands around 109.5°. An sp3 N with two heavy neighbours has a nearly fixed H, but treating it like the others keeps one rule.
- **D···A–X** and the **out-of-plane angle** are the H-bond table's criteria with D in place of H, and the same bands. D sits about 1 Å further back along the same line as H in a straight H-bond, so the two angles differ by a few degrees for Good geometry; this is an approximation, stated in `criteria.md`.
- **Both directions:** when two rotatable donors are each also an acceptor (two hydroxyls, a hydroxyl and a water), both directions are graded. If both pass, one row is kept: the better grade, and on a tie the one whose donor has the lower atom key (object name, then index). Correction (2026-12-16, Task 9 review): the tie first went to the side-1 donor, which picks the other physical donor when the selections are swapped and breaks the mirrored-rows rule. It carries the note `either may donate`. Correction (2026-12-16, final review): the rule covers every pair whose two directions are both drawn from the donor heavy atom, so a virtual donor with a rotatable or another virtual donor (a neutral His ring N and a hydroxyl, two His across an interface) also gives one row; the kept row's grading basis is that of its own direction. Two rows for one pair were drawn as the same dash and could disagree on grade. Correction (2026-12-16, backlog): with `heavy=1` or `hydrogens=heavy`, a placed donor's rows are drawn from the donor heavy atom too and join this merge, so an NH2 whose two placed H both reach one acceptor gives one row (the better grade, on a tie the lower donor key and then the lower H key); `either may donate` is added only when the merged candidates have different donor atoms. With `heavy=0` and placed H trusted, rows are drawn from the H and stay one per H. Each `hbond` row records its donor heavy atom (`Interaction.donor`), which the clash exclusion reads.
- **Measures:** `d_a`, `xda` (the worst X–D···A), `dax` (the worst D···A–X) and `oop`. The table prints them as `D..A`, `X-D..A`, `D..A-X` and `oop`.
- **Sources:**
  - McDonald & Thornton 1994 (HBPLUS): heavy-atom criteria D···A ≤ 3.9 Å with D–A–AA and other angles ≥ 90°, used when hydrogens are absent or rotatable.
  - Mills & Dean 1996, as used in ChimeraX's H-bond finder: hydroxyl donors judged from heavy atoms, with D···A of about 3.0–3.2 Å depending on the pair.
  - Baker & Hubbard 1984: the 120° D–H···A floor behind the Poor band.
  - Arpeggio (Jubb 2017) reports angle-free "polar" contacts for the same reason; this table keeps an angle because a rotatable H still has to reach the acceptor from its cone.

### Salt bridge (heavy-atom distance from guide 1; the Kumar & Nussinov centroid check from guide 2)

Pairs are a cationic group on one side and an anionic group on the other.

- *min* is the shortest distance between a heteroatom of one group and a heteroatom of the other.
- *cen* is the distance between the two group centroids.

| Grade | Criterion |
|---|---|
| Good | min ≤ 3.2 and cen ≤ 4.0 |
| Medium | min 3.2–4.0; or min ≤ 3.2 and cen > 4.0 (Kumar & Nussinov's N–O bridge) |
| Poor | min > 4.0 and cen ≤ 5.5 |

Centroid atoms, as listed by Kumar & Nussinov:

- Asp: CG, OD1, OD2.
- Glu: CD, OE1, OE2.
- Arg: NE, CZ, NH1, NH2.
- Lys: NZ.

The charged-group perception above yields these groups from the formal charges set in `using-pymol`.

A pair that is both H-bonded and a salt bridge is reported, and drawn, in both classes. Maestro shows salt bridges and H-bonds as separate toggles. Excluding H-bonded pairs is the Desmond SID rule for "ionic", not Maestro's; guide 2 mixed up the two.

Sources:

- Barlow & Thornton 1983: ion pairs at ≤ 4 Å.
- Kumar & Nussinov 2002, Biophys J: salt bridges, N–O bridges and longer-range pairs. About 92% of salt bridges are stabilising, against about 33% of longer-range pairs.
- PLIP sets its limit at 5.5 Å; Maestro detects at 5.0 Å.

### Halogen bond (neither guide; closest to guide 1)

X is Cl, Br or I; F is excluded. The acceptor is an N, O or S acceptor. R_XB is the X···A distance divided by the sum of the two atoms' Bondi radii: Cl 1.75, Br 1.85, I 1.98, N 1.55, O 1.52, S 1.80.

| Criterion | Good | Medium | Poor |
|---|---|---|---|
| R_XB | 0.80–0.95 | 0.95–1.00 | <0.80; >1.00 with X···A ≤ 4.0 |
| θ1, C–X···A | 160–180 | 145–160 | 140–145 |
| θ2, X···A–B | 100–140 | 90–100, 140–155 | <90, >155 |

- θ2 is measured at each heavy neighbour B of the acceptor, and the worst angle counts. Below 140° for θ1 there is no halogen bond.
- A θ2 near 90° means the halogen is bonding to the C=O π system. This is a real interaction, so it grades Poor rather than being dropped, although Maestro's 90° minimum would drop it.
- **Sources:**
  - Auffinger 2004: mean X···O distances are Cl 3.06, Br 3.15 and I 3.24 Å, about R_XB 0.93; the shortest contacts are near 0.80; θ1 is bimodal, with peaks at 160–170° and 145–150°; θ2 has a mean of about 113°.
  - Scholfield 2013: θ1 falls off below 140°.
  - Wilcken 2013: about half the energy is lost at 25–30° off linear.
  - The 4.0 Å cap is PLIP's.
  - The θ2 bands are deriv. (120 ± 20°).
  - Maestro detects at X···A ≤ 3.5 Å, C–X···A ≥ 140° and an acceptor angle of 90–170°. These come from Schrödinger's analysis-module source, where `HALOGEN_BOND_MIN_D_ANGLE = 140.0`. That value matches guide 1's 140°, not guide 2's 120°.

### π–π stacking (mostly guide 2)

The interplane angle is the angle between the two ring normals, folded into 0–90°.

- Pairs at 0–30° are graded as parallel-displaced or sandwich stacks.
- Pairs at 50–90° are graded as T-shaped.
- Pairs at 30–50° are not reported.

*Offset* is the distance from one ring's centroid to the other centroid's projection onto that ring's plane. The smaller of the two directions counts.

| Geometry | Criterion | Good | Medium | Poor |
|---|---|---|---|---|
| Parallel | centroid distance | 3.6–4.0 | 4.0–4.4 | 4.4–5.5 |
| Parallel | offset | 1.2–2.0 | <1.2, 2.0–2.5 | 2.5–3.5 (deriv.) |
| Parallel | interplane angle | ≤20 | 20–30 | — |
| T-shaped | centroid distance | 4.6–5.2 | 5.2–5.5 | 5.5–6.0 |
| T-shaped | interplane angle | 70–90 | 60–70 | 50–60 |
| T-shaped | offset | ≤2.0 (PLIP) | ≤2.0 | ≤2.0 |

- An offset below 1.2 Å is a face-centred sandwich and grades Medium; the note says `sandwich`.
- A centroid distance below 3.6 Å in a parallel pair, or below 4.6 Å in a T-shaped pair, carries the note `short`. It grades Poor.
- **Sources:**
  - Sinnokrot & Sherrill 2004: the parallel-displaced minimum is 3.6 Å vertical and 1.6 Å horizontal, a centroid distance of about 3.9 Å. The sandwich is weaker, about −1.7 against −2.7 kcal/mol. The T-shape minimum is at 5.0 Å.
  - Janiak 2000: slip geometry.
  - McGaughey 1998: proteins prefer parallel-displaced stacking.
  - PLIP allows 30° for parallel stacks and 90 ± 30° for T-shapes, with an offset of at most 2.0 Å.
  - No primary source separates 15° from 20°, so 20° is used.
  - Guide 1's Good lower bound of 3.4 Å cannot coexist with its own offset of at least 1.0 Å.
  - Maestro detects face-to-face pairs at ≤ 4.4 Å and ≤ 30°, and edge-to-face pairs at ≤ 5.5 Å and ≥ 60°.

### Cation–π (follows guide 1)

The cation is a cationic group, located at its centroid. The angle is between the ring normal and the vector from the ring centroid to the cation; 0° means directly over the ring.

| Criterion | Good | Medium | Poor |
|---|---|---|---|
| cation···centroid | 3.4–4.2 | 4.2–5.0 | 5.0–6.0 |
| angle | ≤25 | 25–40 | 40–60 (cap deriv.) |

- A distance below 3.4 Å grades Poor with the note `short`.
- **Sources:**
  - Gallivan & Dougherty 1999: 88% of accepted pairs lie within 5 Å and 99% within 6 Å.
  - Marshall 2009 (J Phys Chem A): off-axis positions stay attractive.
  - Maestro detects at ≤ 6.6 Å and ≤ 30°, according to a secondary source quoting KB 1556; the Maestro 9.9 command reference gives a distance of 3.8 Å.

### Metal coordination (guide 2's tiers with corrected targets)

A pair is a metal and a donor atom on sides 1 and 2, or a side-3 metal and a donor on side 1 or 2, so a Zn held by the protein and bound by the ligand shows both its ligand and its protein contacts. Δ is the metal–donor distance minus the Harding 2006 Table 4 target for that metal and donor type.

| Grade | Δ (Mg, Ca, Mn, Fe, Co, Ni, Cu, Zn) | Δ (Na, K) |
|---|---|---|
| Good | −0.15 to 0.15 | −0.25 to 0.25 |
| Medium | 0.15–0.40, or −0.25 to −0.15 | 0.25–0.50, or −0.35 to −0.25 |
| Poor | 0.40–0.75, or < −0.25 | 0.50–0.75, or < −0.35 |

Targets in Å, Harding 2006 Table 4:

| Metal | OH2 | Asp/Glu O | C=O | His N | Cys S |
|---|---|---|---|---|---|
| Na | 2.41 | 2.41 | 2.38 | — | — |
| Mg | 2.07 | 2.07 | 2.26 | — | — |
| K | 2.81 | 2.82 | 2.74 | — | — |
| Ca | 2.39 | 2.36 | 2.36 | — | — |
| Mn | 2.19 | 2.15 | 2.19 | 2.21 | 2.35 |
| Fe | 2.09 | 2.04 | 2.04 | 2.16 | 2.30 |
| Co | 2.09 | 2.05 | 2.08 | 2.14 | 2.25 |
| Cu | 2.13 | 1.99 | 2.04 | 2.02 | 2.15 |
| Zn | 2.09 | 1.99 | 2.07 | 2.03 | 2.31 |
| Ni | — | — | — | 2.10 (low confidence) | — |

- **Donor type:**
  - water O (`is_water`) → OH2;
  - an O in an anionic group, or a carboxylate O → Asp/Glu O. Correction (2026-12-16, backlog): a non-water O without placed hydrogens also types Asp/Glu O when it has formal charge −1 and at most one covalent heavy neighbour, whatever that neighbour's element (phenolate, alkoxide, N-oxide, nitro O⁻, a hydroxide modelled outside a water residue), or when it is a terminal O on an N of bond-order sum 4 or more (an N-oxide without charges). Correction (2026-12-17, backlog 2): or when it is a terminal O on an N with exactly three covalent heavy neighbours, at least two of them terminal O (a nitro or nitrate O without bond orders), so the two forms of a nitro group type alike, with the note `anionic O target used`. When the centre is not C, P or S, or the O has no heavy neighbour, the row carries the note `anionic O target used`; the C, P and S cases keep no note, and a water residue stays OH2 whatever its charge;
  - an O double-bonded to C, or a backbone O → C=O;
  - any other O (hydroxyl, ether) → OH2, as the nearest analogue, with the note `OH2 target used`;
  - an N in an aromatic ring → His N;
  - any other N → His N, with the note `His N target used`;
  - S → Cys S.
- **Missing targets:** a metal and donor pair with no target (for example Mg and N) is not graded. The table lists it as `ungraded` with its distance when the distance is under 3.0 Å, and it is not drawn.
- **Ni:** the Ni target comes from Bazayeva 2024, where Ni–His Nε2 peaks near 2.1 Å.
- **Bidentate carboxylates** vary widely, so they carry the note `bidentate` when both O are within the Poor limit.
- **Other sources:**
  - Harding gives standard deviations of about 0.05 Å for its best-determined targets and 0.15–0.20 Å for Na and K, which is why Na and K get wider bins.
  - The 0.75 Å ceiling is MESPEUS's inclusion rule (Lin 2024).
  - The negative-Δ limits are deriv.

### Aromatic C–H···O/N (`aromatic_hbond`, guide 2)

The donor is a C–H whose carbon is in an aromatic ring; the acceptor is as for H-bonds. The H is the placed one or a virtual one (Hydrogen handling); an aromatic C–H position is fixed by the ring, so the virtual H is exact.

| Criterion | Good | Medium | Poor |
|---|---|---|---|
| H···A | ≤2.5 | 2.5–2.7 | 2.7–2.8 |
| C–H···A | ≥140 | 120–140 | 90–120 |
| C···A | ≤3.7 | ≤3.7 | ≤3.7 |

Sources:

- Horowitz & Trievel 2012: van der Waals cutoffs of 2.7 Å and 3.7 Å.
- Derewenda 1995: mean C···O is 3.5 Å.
- Maestro has a separate aromatic H-bond type, with separate criteria for O and sp2 N acceptors. Its default numbers were not found.

### CH–π (`ch_pi`, neither guide; guide 1's 4.7 Å exceeds Brandl's limit)

| Criterion | Good | Medium | Poor |
|---|---|---|---|
| C···centroid | ≤4.0 | 4.0–4.3 | 4.3–4.5 |
| C–H···centroid | ≥150 | 135–150 | 120–135 |
| H projected onto the ring plane, distance from the centroid | ≤1.2 | ≤1.2 | ≤1.2 |

The C–H comes from any carbon on the other side from the ring, aromatic or not. The H is placed or virtual (Hydrogen handling).

A methyl carbon without a trusted placed H is graded from heavy atoms instead (added 2026-12-16):

| Criterion | Good | Medium | Poor |
|---|---|---|---|
| C···centroid | ≤4.0 | 4.0–4.3 | 4.3–4.5 |
| C projected onto the ring plane, distance from the centroid | ≤2.1 | ≤2.1 | ≤2.1 (deriv.) |

The 2.1 Å is Brandl's 1.2 Å for the H plus the largest in-plane offset of a 1.09 Å C–H at the 120° C–H···centroid floor (1.09 · sin 60° ≈ 0.94 Å). Brandl's criteria themselves need the H; this heavy-atom form is derived here. These rows carry `graded from heavy atoms` and are drawn from the C.

Sources:

- Brandl 2001: C···centroid ≤ 4.5 Å, angle above 120° and projection ≤ 1.2 Å.
- Ringer 2007: an alkyl CH–π optimum at 3.7 Å.
- The inner bands are deriv.

### C–F···C=O (`cf_carbonyl`, guide 2, Good floor lowered)

| Criterion | Good | Medium | Poor |
|---|---|---|---|
| F···C | 2.8–3.2 | 3.2–3.5 | 3.5–3.7 |
| F···C=O | 80–100 | 70–80, 100–110 | 60–70, 110–120 |

- F···C below 2.7 Å is not reported.
- **Sources:**
  - Pollock 2015: an FMAP shell of 2.8–3.2 Å covers about 80% of PDB fluorines; contacts below 2.7 Å or within 60° of the C=O axis are rejected.
  - Paulini 2005: the contact is orthogonal to the C=O.
  - The angle bands are deriv.

### Chalcogen (`chalcogen`, guide 2, deriv.)

The donor is an S in an aromatic ring that also contains N (thiazole, thiadiazole). Correction (2026-12-16, backlog): the ring must hold a pyridine-type N, a ring N with exactly two ring neighbours, no other covalent heavy neighbour and a hydrogen count of 0; a ring whose only N is pyrrole-type (it carries an H or a third heavy neighbour) no longer qualifies, because Beno 2015 describes the σ-hole as enhanced by an electron-withdrawing ring and a pyrrole-type N donates electron density into it. The acceptor is an O or N acceptor. The angle is C–S···A, and the larger of the two C neighbours counts.

| Criterion | Good | Medium | Poor |
|---|---|---|---|
| S···A | ≤3.2 | 3.2–3.32 | 3.32–3.6 |
| C–S···A | ≥150 | 135–150 | 120–135 |

Sources:

- Beno 2015: the σ-hole lies on the extension of the C–S bond.
- Biswal 2022: a 3.32 Å PDB cutoff, but most PDB S···O contacts lack a σ-hole. That is why only electron-poor S qualifies.

### Amide–π (`amide_pi`, neither guide)

The amide is any C(=O)–N group: the backbone, Asn, Gln, or a ligand amide. It is located at the centroid of its O, C and N atoms, and its plane passes through O, C, N and the carbon's other neighbour.

| Criterion | Good | Medium | Poor |
|---|---|---|---|
| amide centroid to ring plane (perpendicular) | 3.2–3.7 | 3.7–4.0 | 4.0–4.5 (deriv.) |
| interplane angle | ≤20 | 20–30 | — |
| offset in the ring plane | ≤1.5 | 1.5–2.0 | 2.0–3.0 (deriv.) |

Sources:

- Bissantz 2010: typically 3.2–3.7 Å.
- de Freitas & Schapira 2017: face-to-face pairs at ≤ 30°.
- Harder 2013: offset stacking.

### Sulfur–π (`sulfur_pi`, neither guide; guide 1 had the geometry inverted)

The donor is the S of Cys, or any S with one heavy neighbour; the class covers thiols and thiolates. Met-like thioethers belong to CH–π (Bissantz). The angle is the S position measured from the ring normal.

| Criterion | Good | Medium | Poor |
|---|---|---|---|
| S···centroid | 3.5–4.0 | 4.0–5.0 | 5.0–6.0 |
| angle from the normal | ≤20 | 20–40 | any, up to 90 |

Ringer 2007 reports a PDB peak at 3.5–4.0 Å and 0–10°, and a weaker edge cluster at 5.0–5.5 Å and 85–90°.

### Anion–π (`anion_pi`, neither guide; low confidence)

Only electron-poor rings qualify: a ring with a pyridine-type N (in the ring, two ring neighbours and no H), or a ring carrying at least two F substituents (deriv.). The anion is an anionic group, located at its centroid.

| Criterion | Good | Medium | Poor |
|---|---|---|---|
| anion···centroid | ≤4.0 | 4.0–4.5 | 4.5–5.0 |
| angle from the normal | ≤30 | ≤30 | ≤30 |

All bands are deriv. from the protein medians in Lucas 2016 (4.2–4.4 Å).

### n→π* (`n_pi_star`, neither guide)

The donor is a carbonyl O, and the acceptor is the carbonyl C of a C=O on the other side.

| Criterion | Good | Medium | Poor |
|---|---|---|---|
| O···C | ≤3.2 | 3.2–3.4 | 3.4–3.5 |
| O···C=O | 99–119 | 89–99, 119–129 | 79–89, 129–139 (deriv.) |

- O···C below 2.6 Å carries the note `short (Bartlett outlier range)`.
- Good is Bartlett 2010's criterion; the outer bands are deriv.

### Water bridge (`water_bridge`, guide 2)

A bridge is one water O with one polar leg to each side. A leg runs from an N or O donor or acceptor on that side to the water O. Each leg is graded by its distance; a leg whose atom is a donor with a hydrogen must also have D–H···Ow ≥ 100° (PLIP's θ). Since 2026-12-16 that check uses a placed H the mode trusts or a virtual H (Hydrogen handling); a rotatable donor has no H to check, and its leg is graded by distance alone. Correction (2026-12-16, Task 12 review): this read "a rotatable donor, and every donor under `hydrogens=heavy`", but under `heavy` a planar N with a fixed position still has its virtual H, as in H-bonds; only placed H are dropped. Legs drawn from a virtual or rotatable donor start at the donor heavy atom. A bridge with a leg that used a virtual H carries the note `virtual H` once; a leg graded by distance alone adds no note, because acceptor legs have always been graded that way. The bridge takes the grade of its worse leg.

| Criterion | Good | Medium | Poor |
|---|---|---|---|
| leg distance (heavy atom···Ow) | 2.6–3.0 | 2.5–2.6, 3.0–3.3 | 3.3–4.1 |

Sources:

- PLIP: 2.5–4.1 Å, ω 71–140° and θ ≥ 100°. ω needs water hydrogens, which crystal structures lack, so it is not used.
- Desmond SID: 2.8 Å, with 110° and 90°.

### Clash (`clash`)

This class covers any atom pair across the sides, hydrogens included. It excludes pairs within three bonds, and pairs that are in an H-bond or a salt bridge. Correction (2026-12-16, Task 15 GREEN run): it also excludes the two atoms of every atom-to-atom row of `halogen`, `metal`, `chalcogen`, `aromatic_hbond`, `cf_carbonyl` and `n_pi_star`, found whatever classes were asked for, because those contacts sit inside 0.89 of the vdW sum by design: a Good halogen bond in 3EQC (I···O 3.11 Å) was also reported as a `bad` clash. An excluded donor's hydrogens are excluded with it, as for H-bonds. Under `auto` it leaves out placed hydrogens on rotatable donors, and under `heavy` there are no hydrogens (Hydrogen handling).

- *ratio* is the distance divided by the sum of the two atoms' PyMOL vdW radii.
- The pair is `ugly` when the ratio is ≤ 0.75 and `bad` when it is ≤ 0.89. Both are drawn, in red and orange.

These are Maestro's bad and ugly ratios; Maestro's good-contact ratio, 1.30, is not used.

The radii are PyMOL's, not Maestro's, and the table header says so. Maestro also excludes H-bonded pairs by default. Correction (2026-12-16, finish): the note prints under the rows, after the class counts, as the footer order in Table output gives; "header" was loose wording.

### Tool differences (for criteria.md)

| | Maestro 3D | PLIP | Desmond SID |
|---|---|---|---|
| H-bond | H···A ≤ 2.8, D–H···A ≥ 120, H···A–X ≥ 90 (Glide: 2.5 / 90 / 60) | D···A ≤ 4.1, angle ≥ 100 | H···A ≤ 2.5, ≥ 120, ≥ 90 |
| Salt bridge / ionic | ≤ 5.0, drawn alongside H-bonds | ≤ 5.5 between charge centres | ≤ 3.7, excluding H-bonded pairs |
| π–cation | ≤ 6.6, ≤ 30 | ≤ 6.0 | ≤ 4.5 |
| Water bridge | — | 2.5–4.1 | 2.8, 110 / 90 |
| Metal | no Workspace type; LID gray | ≤ 3.0 | ≤ 3.4 to non-carbon heavy atoms |

These limits are given only to explain why another tool's list differs from this classifier's. The classifier does not use them.

The Maestro sources are:

- Maestro 9.9 user manual and command reference;
- Schrödinger Python API source for `analysis`, `hbond` and `salt_bridge`;
- Schrödinger sample SID reports from 2013 and 2021.

The current learn.schrodinger.com help and KB articles 1556 and 1516 need a login and were not read.

Assumption: Maestro's defaults have not changed since those sources. Validate this by checking Maestro's Preferences when a Maestro installation is available. The skill reports Maestro values as Maestro's documented defaults, not as current settings.

### Citations

The full list, with DOIs, goes into `criteria.md`:

- Steiner 2002 Angew Chem Int Ed 41:48
- Jeffrey 1997 (OUP)
- Bissantz, Kuhn & Stahl 2010 J Med Chem 53:5061, 10.1021/jm100112j
- Baker & Hubbard 1984 Prog Biophys Mol Biol 44:97
- Auffinger 2004 PNAS 101:16789, 10.1073/pnas.0407607101
- Scholfield 2013 Protein Sci 22:139, 10.1002/pro.2201
- Wilcken 2013 J Med Chem 56:1363, 10.1021/jm3012068
- Imai 2008 Protein Sci 17:1129
- Gallivan & Dougherty 1999 PNAS 96:9459, 10.1073/pnas.96.17.9459
- Marshall 2009 J Phys Chem A 113:13628
- Sinnokrot & Sherrill 2004 J Phys Chem A 108:10200
- Janiak 2000 Dalton Trans 3885
- McGaughey 1998 JBC 273:15458
- Barlow & Thornton 1983 J Mol Biol 168:867
- Kumar & Nussinov 2002 Biophys J 83:1595
- Harding 2006 Acta Cryst D 62:678, 10.1107/S0907444906014594
- Lin 2024 NAR 52:D483 (MESPEUS)
- Bazayeva 2024 Acta Cryst D 80:362
- Brandl 2001 J Mol Biol 307:357
- Ringer 2007 Protein Sci 16:2216
- Horowitz & Trievel 2012 JBC 287:41576
- Derewenda 1995 J Mol Biol 252:248
- Pollock 2015 J Med Chem 58:7465
- Paulini 2005 Angew 44:1788
- Beno 2015 J Med Chem 58:4383
- Biswal 2022 ChemBioChem
- Harder 2013 ChemMedChem 8:397
- de Freitas & Schapira 2017 MedChemComm
- Lucas 2016 Chem Sci 7:1038
- Bartlett 2010 Nat Chem Biol 6:615
- Salentin 2015 NAR 43:W443 (PLIP)
- McDonald & Thornton 1994 J Mol Biol 238:777 (HBPLUS)
- Mills & Dean 1996 J Comput Aided Mol Des 10:607
- Jubb 2017 J Mol Biol 429:365 (Arpeggio)

Assumption: the DOIs are correct. They came from search results; the least certain are Horowitz & Trievel and de Freitas & Schapira. Validate by resolving each DOI before `criteria.md` is committed, and drop any DOI that does not resolve rather than guess it.

## Repository changes outside the skill

- `pyproject.toml`:
  - set the script's ruff target to py310, under `per-file-target-version`;
  - add per-file ignores for `T201` (it prints the table), `PLC0415` (lazy PyMOL imports) and `INP001` (not a package);
  - add the script to mypy's `files`.
- `README.md`:
  - add a short "The highlighting-interactions skill" paragraph beside the using-pymol one, with the `ln -s` line for Codex and Antigravity;
  - in Development, change the ruff commands to cover `skills`.
- `skills/using-pymol/SKILL.md`: add one line to step 7 pointing to `highlighting-interactions` for grading interactions beyond polar contacts. This edit goes through the same baseline-then-change test as any skill edit.
- `.claude-plugin/plugin.json`: extend the description to mention interaction grading.

## Build order

The work is one plan in three stages, each ending with its tests passing:

1. **Core and default classes:** the core, the six default detectors, the adapter, the unit tests for them, the Python 3.10 check and the live tests (1HSG, the second entry, the adapter contract). Hydrogen handling (2026-12-16) is added at the end of this stage, after its live tests: the hydrogen count and the `hydrogens` parameter first, then virtual-H and heavy-atom grading with their live tests. The Stage 2 classes are built on it.
2. **Opt-in classes:** the ten opt-in detectors, their unit tests and their adapter-contract cases.
3. **Skill and repository:** `SKILL.md` and `criteria.md` (with the DOIs resolved), the README, pyproject and plugin-manifest changes, the `using-pymol` pointer, and the skill tests below.

## Testing

- **Unit tests (`tests/unit/test_interactions_*.py`), no PyMOL:**
  - Import the script by path with `importlib`.
  - **Band edges:** test the boundaries of each band table (a low end is included, a high end excluded) and the worst-criterion rule.
  - **Perception:**
    - aromatic rings in benzene, pyridine, indole (both rings), a puckered proline-like ring (rejected) and a ligand with no bond orders;
    - charged groups: carboxylate, guanidinium, Lys and phosphate;
    - donors and acceptors: an amide N is not an acceptor, a pyridine N is, and a hydroxyl O is both;
    - an H-bond to a pyridine N graded on the ring's plane, in plane (Good) and 30° out of it (Medium).
  - **Hydrogen handling (2026-12-16):**
    - implicit counts: Lys NZ (+1) 3, backbone amide N 1, Pro N 0, Arg NH1 and NH2 2 each under either Kekulé assignment, carboxylate O (−1) 0, carbonyl O 0, hydroxyl O 1, pyridine N 0 with Kekulé orders and with aromatic order 4, Trp NE1 1 under both, a neutral His ring giving `tautomer unknown` on both ring N, a His ring with a +1 N giving 1 on both;
    - a residue with placed hydrogens takes its N, O and S counts from them, and a bare carbon in it still gets its implicit count;
    - a ligand with no bond order above 1 gives `bond orders missing` on its rows;
    - virtual H positions: a backbone N–H on the external bisector at 1.01 Å, an Arg NH₂ pair at 120° in the guanidinium plane, an aromatic C–H on the bisector at 1.08 Å, and an sp3 CH₂ pair at the tetrahedral angles;
    - the heavy-atom table's band edges (X–D···A at 89.5, 129.5, 143.5 and 150.5; a water donor with no X–D···A), the charge-assisted rule on it, and the both-directions rule (two hydroxyls give one row with `either may donate`);
    - under `auto`, a hydroxyl with a misplaced H (the 1HSG MK1 geometry: H···A–X 89°) is still found from heavy atoms; under `explicit` it is not;
    - the methyl CH–π heavy rule at the 2.1 Å projection edge;
    - note composition: a row that is rotatable, `either may donate`, `bond orders missing` and charge-assisted carries those notes in the stated order, joined with `"; "`;
    - `clash` under `auto` leaves out a placed hydroxyl H that `explicit` reports;
    - perception context: an amide N whose carbonyl O is side 0 is still planar.
  - **Detectors:** each graded class gets synthetic geometries for Good, Medium and Poor, plus one miss just outside the bands; `clash` gets bad, ugly and a miss; `metal` also gets an ungraded pair (Mg and N). They are built from ideal coordinates, for example a formamide dimer, a chlorobenzene–carbonyl pair at set angles, a benzene dimer at set offsets, a Zn site and a guanidinium–carboxylate pair.
  - **Errors:** an empty `sel1`, an empty `sel2`, overlapping selections, an unknown class, `heavy` or `quiet` other than 0 or 1, and a `hydrogens` value other than the three modes each raise their error. A model with no hydrogens raises nothing (amended 2026-12-16). These run against a small fake standing in for the adapter's model reader.
- **Python 3.10:** run the script under the interpreter from `support.py310.python310()`. It compiles, imports with no PyMOL present, and classifies one synthetic H-bond. This is the same pattern as the plugin tests.
- **Live tests (`tests/live/test_live_interactions.py`, `-m live`):** start headless PyMOL and run the script on structures saved in `tests/data`.
  - **1HSG:** check the H-bonds the using-pymol work verified:
    - MK1 H to A/Asp25 OD2;
    - B/Arg8 H to MK1 N5;
    - MK1 H to B/Gly27 O;
    - B/Asp29 H to MK1 O4.

    Also check the helper overrides on B/Gly27 and B/Asp29, that the Poor objects are disabled, and the chain A against chain B timing.

    Hydrogen handling (2026-12-16) adds three 1HSG checks. Assumption: these rows appear as stated; validate in the live-test task for hydrogen handling, and report any that do not to the human partner rather than loosening them.
    - With polar hydrogens and `hydrogens=auto`, an MK1 hydroxyl O to an A/Asp25 or B/Asp25 carboxylate O row graded from heavy atoms at Good or Medium (the H-bond the placed H missed).
    - With no hydrogens in the model and the default mode, no error, and the B/Asp29 N to MK1 O4 row graded with a virtual H.
    - `hydrogens=heavy` on the protonated model draws no dash from a hydrogen.
  - **A second entry** with a halogen bond, a salt bridge and an aromatic stack. Assumption: a PDB entry under about 300 residues has a ligand with all three. Validate this in the plan's live-test task by fetching candidates and running the classifier; if none has all three, use two entries.
  - The structures are fetched once, outside the sandbox, and committed: 1HSG whole (the chain-against-chain timing needs both chains), the second entry trimmed to the ligand plus residues within 8 Å. Charges and hydrogens are added by the test itself.
  - **Adapter contract, on small synthetic PDB files in `tests/data`** (hand-built coordinates, so each case is exact). Typed command text through PyMOL's parser:
    - `interactions lig, site` returns rows with the documented keys;
    - repeating the call with the same `name` leaves one set of objects;
    - `heavy=0` and `heavy=1`, typed, draw from the H and from the donor heavy atom respectively, and `quiet=1` prints no table;
    - `classes=default+water_bridge` adds the water-bridge object, and an unknown class raises the error;
    - Poor objects exist and are disabled, Good/Medium objects are enabled, labels are hidden, and centroid pseudoatoms are in a hidden `<name>_centroids`;
    - a water outside both selections bridges them, and a Zn outside both selections is graded against both sides;
    - an Mg–N contact returns `ungraded`, `drawn` false and `object` None;
    - `clash` creates `_clash_bad` and `_clash_ugly` with their two colours;
    - requesting `ch_pi` on a model without C–H hydrogens finds the methyl contact from heavy atoms, with `graded from heavy atoms` in its note, and leaves the model's atom count unchanged (amended 2026-12-16; it first said the script adds and hides hydrogens);
    - an atom-limited selection (a backbone N and its H only) gives the same `hbond` row, with the same grade and note, as selecting the whole residue, under `auto` and under `heavy`;
    - `hydrogens=heavy` and `hydrogens=explicit`, typed, are accepted, and `hydrogens=none` raises the error naming the three modes;
    - helper overrides are applied for a backbone N–H donor, a backbone O acceptor, and a backbone carbonyl C endpoint (an `n_pi_star` contact), each with its path to CA.
- **Skill tests (the hyperpowers:writing-skills cycle, the same procedure used for `using-pymol`):** each scenario runs as a fresh subagent on a headless or GUI PyMOL session; the transcript and the final screenshot are kept in the SDD workspace as evidence.
  - **RED:** three subagents without the skill are asked to highlight and assess the interactions in a complex. Record what they draw, which colours, whether they grade, and whether the dashes start at hydrogens.
  - **GREEN:** the same scenarios with the skill. Pass: the agent loads the script, calls `interactions`, reports grades from the table, leaves Poor objects disabled, and its H-bond dashes start at hydrogens except on rows noted as graded from heavy atoms or a virtual H.
  - **REFACTOR:** close any gaps found, and run one pressure case (the user wants it quick; charges are not set). Pass: the agent sets charges before calling.
  - **The `using-pymol` pointer:** the one-line edit gets one RED run (an agent asked to grade interactions with only `using-pymol` loaded) and one GREEN run (it finds and uses the new skill).
- **Checks before commit:**
  - `uv run ruff format --check src tests skills`, `uv run ruff check src tests skills`, `uv run mypy`, `uv run pytest`;
  - the live tests once at the end;
  - the leak scan on every commit.

## Out of scope

- Hydrophobic contacts: not among the classes the user chose.
- Halogen–π contacts: covered by guide 2 only and not among the classes the user chose. If wanted later, Bissantz 2010 and Imai 2008 give X···centroid bands of about 3.2–3.6 / 3.6–4.0 / 4.0–4.5 Å.
- Multi-state or trajectory analysis (interaction frequencies, as in Desmond SID).
- 2D diagrams.
- Writing the table to a file. The agent can save the returned rows.
- Flagging placed hydrogens that heavy-atom contacts suggest are wrong (for example a hydroxyl H pointing away from an acceptor its heavy atom H-bonds). Recorded as future work by the user on 2026-12-16; the heavy-atom grading added here is the input it would use.
- Choosing His tautomers or flipping Asn, Gln and His side chains, as Reduce or PDB2PQR do. Rows that depend on such a choice carry `tautomer unknown` instead.
- Any change to the MCP server, the PyMOL plugin (`src/pymol_hyperpowers/plugin.py`) or the wire protocol. The Claude Code plugin manifest's description does change (see Repository changes outside the skill).
