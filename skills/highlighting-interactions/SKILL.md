---
name: highlighting-interactions
description: Use when showing, highlighting, analysing or grading interactions between a ligand and a protein, or between proteins, in PyMOL - hydrogen bonds, salt bridges, halogen bonds, pi stacking, cation-pi, metal coordination, water bridges, clashes - or when asked for Maestro-style interaction colours.
---

# Highlighting interactions

## Overview

A classifier script ships with this skill. `interactions` finds the non-covalent interactions between two selections, grades each one Good, Medium or Poor against literature geometry, draws it in a colour that names its class, and prints a table. Report from that table. Do not measure distances and angles by hand, and do not invent thresholds: the script already applies the criteria, and measuring by hand has gone wrong (a halogen bond's C-X...A angle read at the wrong atom made a good bond look poor).

"Like Maestro" means the interaction colours in the legend below. A black background and Maestro-like carbon colours may go on top, but on their own they are not Maestro-style.

A request from the user overrides any default here.

## Prerequisite: the scene and the charges

Build the scene with `using-pymol` first: formal charges, the `byres` site selection, sticks. Differences that matter here:

- **Charges matter more than in `using-pymol`.** Salt bridges and cation-pi find charged groups from formal charges, and hydrogen counts on atoms with no placed hydrogen come from charges and bond orders. The `using-pymol` preparation charges only the protein (Asp, Glu, Lys, Arg), so **a ligand's charges are not set**. Without them a ligand's salt bridge and cation-pi are not found, with no error (3TCT and 2ROX gave no salt bridge until the ligand carboxylate and amine were charged). Before calling, set them on the ligand with `alter`:
  - list the ligand's atoms: `iterate resn MK1, print(name, elem, formal_charge)`, then look for groups charged at physiological pH. Charge a terminal atom, never the central C, S or P: a charged central atom alone makes no group, so no salt bridge is found. Any terminal atom of the group works; the script shares the group's charge and hydrogens across its terminals, so the choice of atom and the Kekule form do not matter:
    - carboxylate: -1 on one O. Sulfonate: -1 on one O. Phosphate monoanion: -1 on one O; dianion: -1 on each of two O (-2 in total; the two join one group through the P);
    - amidine or guanidine: +1 on one terminal N (an N whose only heavy neighbour is the central C, so not Arg NE);
    - amine (primary, secondary, tertiary or quaternary) or a protonated ring N: +1 on that N;
  - set the charge on the atom that carries it: `alter resn MK1 and name O1, formal_charge=-1`; `alter resn MK1 and name N3, formal_charge=1`;
  - ligands from mmCIF with all charges 0 are the usual case, so check even when the ligand looks complete. Do not charge an atom you cannot justify from the chemistry, and tell the user which charges you set.
- **Hydrogens are optional.** With the default `hydrogens=auto` a structure with no hydrogens works. If you add them, follow `using-pymol`.
- **Prefer mmCIF for the ligand.** A ligand loaded from PDB format without CONECT double bonds has no bond orders: its rings are still found, but `cf_carbonyl` and `n_pi_star` need an order-2 C=O and give no rows, and rows may carry `bond orders missing`.
- Make the `lig` and `site` selections after any `h_add`, as `using-pymol` says.

## Workflow

Commands go through `do`, one per line.

1. **Load the script** (the path is relative to this skill's directory): `run <skill dir>/scripts/pymol_interactions.py`. It registers the `interactions` and `interactions_clear` commands. Do not improvise Python against `cmd` to find or measure interactions.
2. **Call it:** `interactions lig, site` for a complex, `interactions chain A, chain B` for an interface. The two selections must not overlap. The script parenthesizes the selections, so `resn MK1 or resn HOH` is safe.
   - Add opt-in classes by name: `interactions lig, site, classes=default+water_bridge`, or `classes=all`.
   - Parameters: `classes` (default `default`), `name` (prefix of every object and the group that holds them, default `interactions`; calling again with the same `name` replaces them), `heavy` (0 or 1), `quiet` (0 or 1), `hydrogens` (`auto`, `explicit` or `heavy`), `out` (a file to write the table to as well, for example `out=site_table.txt`; a relative path is resolved against PyMOL's working directory).
   - A new `out` file gets the umask's permissions. An existing file is replaced in one step, so a failed write leaves it intact (or written in place when its directory refuses a new file); a hard-linked file, a file another user owns, and a special file such as `/dev/null` or a FIFO are written in place instead, keeping their links, owner and kind. A symlink is followed. A directory or a file you cannot write is refused: the output says `could not write <path>: <reason>` and prints the full table (with `quiet=1` the command raises instead).
3. **Read the table and report from it.** Name each interaction with its grade and its key measurements, and say what the Poor rows are even though they are not drawn. A row's note is part of the result: pass it on.
4. **When the output says the table was written to a file, Read that file and report from it.** A table too long for the output is not printed: in its place comes `Table: <n> rows, <c> characters, more than this output allows; full table written to <path>`, then the per-class counts and the footer. The counts alone are not a report; the rows and their notes are in the file. The file is `out` when you set it, otherwise a new file in the temporary directory.
5. **Poor contacts only when asked:** `enable interactions_hbond_poor` (the name is `<name>_<class>_poor`). Poor objects are created disabled; leave them that way otherwise.
6. **Check:** take a `screenshot`. Confirm that H-bond dashes start at hydrogens, except on rows noted `virtual H` or `graded from heavy atoms` (those start at the donor heavy atom), and that backbone atoms in drawn interactions are attached to their residue (the script turns the side-chain helper off for them and lists what it changed).

**Remove with `interactions_clear`** (`interactions_clear name=<name>` if you set a `name`). It deletes the objects the command made and the group, and restores the `cartoon_side_chain_helper` values the command changed on backbone atoms. Do not use `delete interactions`: it removes the objects but leaves the backbone atoms the command showed still drawn over the cartoon. Calling `interactions` again with the same `name` also restores the atoms the new run no longer needs. An atom that two names both changed stays changed until both are cleared. The record of the backbone changes is kept on the changed atoms, so a .pse saves it and `interactions_clear` restores the values after the session is loaded. A copy made with `create` carries the record, so clearing the name restores the copy as well. An atom removed and re-created (`remove hydro` then `h_add`) has no record, and the clear leaves it as it is. The clear line ends with `no record of backbone changes for <name>` only when nothing in the session records the name, as with output drawn by an earlier version of the script.

**What a re-run and the clear delete.** The session lists the objects each run drew. A re-run with the same `name`, and `interactions_clear`, delete only the group members on that list; any other object in the group is moved to the top level, never deleted. When a member you made has the name of an object the new run would draw (`<name>_hbond`, say), the run refuses with `object '<obj>' in group '<name>' was not created by this command; choose another name` and leaves the old output as it was. Once such an object has been moved to the top level (`interactions_halogen` after a run that drew no halogen bonds, say), later runs with that `name` refuse with `already exists and is not part of group` until you rename or delete it. Two limits:

- If you delete one of the command's measurement objects and make your own with the same name in the group, or delete the command's group and make a new group with the same name, the command cannot tell yours from its own, because groups and measurement objects carry no properties. Your object is deleted with the output.
- A merge load (`load other.pse, partial=1`) replaces the session's list. The groups then fall back to the rule for output drawn by an earlier version of the script: a member is deleted when it has a name the command uses and the type it draws.

## Reading the table

One row per interaction: class, grade, the side-1 atom or group, the side-2 atom or group, the measurements, drawn (`yes`, or `poor` when kept in a Poor object), note. Rows are sorted by class, then good, medium, poor. After the rows come one count line per class, the backbone helper overrides, and a footer:

`hydrogens: <mode>; <n> rows graded from heavy atoms; <m> rows with a virtual H`

Use the footer to say how much of the result rests on heavy-atom grading. The call also returns one dict per row (`class`, `grade`, `atoms1`, `atoms2`, `via`, `measures`, `note`, `drawn`, `object`); read those instead of parsing distance objects. Ring and charged-group centroids are pseudoatoms in `<name>_centroids` (hidden); dashes to a ring end there. Distance labels are hidden, since the table has the numbers. Labels start with the object name (`<object>:A/LYS 6/NZ`) when the two selections together cover more than one object, for example symmetry mates; within one object they carry no prefix.

Grades are `good`, `medium`, `poor`. Clashes are `bad` or `ugly` and are both drawn. Clashes are not reported for pairs that already form an H-bond, salt bridge, halogen bond, metal contact, chalcogen bond, aromatic C-H···O/N, C-F···C=O or n→π* contact, whichever classes you asked for. A metal contact with no target distance is `ungraded`: listed with its distance, not drawn.

### Notes you must report with the row

| Note | Meaning | What to say |
|---|---|---|
| `tautomer unknown` | A His-like ring N with no assignable tautomer; counted as donor and acceptor | The grade assumes either tautomer; the protonation state is not known |
| `bond orders missing` | The ligand has no bond above order 1, so implicit hydrogen counts came from single bonds | The ligand's donors and acceptors are a guess; load it with bond orders (mmCIF) |
| `virtual H` | A planar N-H whose hydrogen was placed from the heavy atoms | Graded as an H-bond; the dash starts at the donor N |
| `graded from heavy atoms` | A rotatable donor (O-H, S-H, sp3 N, water) graded without its hydrogen | Graded from D...A and X-D...A; the dash starts at the donor heavy atom |

Other notes (`charge-assisted`, `either may donate`, `short`, `sandwich`, `bidentate`, `OH2 target used`) are described in `criteria.md`.

## The `hydrogens` modes

| Mode | Use when | Behaviour |
|---|---|---|
| `auto` (default) | Almost always, with or without hydrogens | Trusts a placed H only on a planar N. Grades every rotatable donor from heavy atoms. A structure with no hydrogens is graded entirely from heavy atoms; nothing is added to the model |
| `explicit` | A prepared, docked or simulated model whose hydrogens were placed on purpose (optimised rotamers) | Trusts every placed H |
| `heavy` | The user wants no hydrogen involvement at all | Ignores hydrogens for grading and drawing; every dash starts at a heavy atom |

Why not `explicit` by default: `h_add` puts a hydroxyl H wherever it likes, and a rotatable H in the wrong place misses a real H-bond (in 1HSG, the catalytic Asp25 contact). `heavy=1` is different from `hydrogens=heavy`: it only moves the drawn end of placed-H rows to the heavy atom and leaves the grading unchanged, for scenes where the user asked for no hydrogens.

## Classes and colours

Default classes: `hbond`, `salt_bridge`, `halogen`, `pi_pi`, `cation_pi`, `metal`. Opt-in (name them in `classes`): `aromatic_hbond`, `ch_pi`, `cf_carbonyl`, `chalcogen`, `amide_pi`, `sulfur_pi`, `anion_pi`, `n_pi_star`, `water_bridge`, `clash`. `default` and `all` are also accepted; join names with `+`, not commas.

| Class | Colour | Class | Colour |
|---|---|---|---|
| `hbond` | yellow | `aromatic_hbond` | pale cyan |
| `salt_bridge` | magenta-pink | `ch_pi` | teal |
| `halogen` | purple | `cf_carbonyl` | lime |
| `pi_pi` | sky blue | `chalcogen` | olive |
| `cation_pi` | dark green | `amide_pi` | slate |
| `metal` | gray | `sulfur_pi` | dark gold |
| `water_bridge` | blue | `anion_pi` | brown |
| `clash` | orange (bad), red (ugly) | `n_pi_star` | light pink |

The first six colours, plus `aromatic_hbond` and the clash colours, follow Maestro's 3D Workspace; metal follows its Ligand Interaction Diagram gray; the rest are chosen here. The colour names a class, never a grade: Good and Medium look alike. Add a legend to the answer when more than one class is drawn.

## Quick reference

| Goal | Command |
|---|---|
| Load | `run <skill dir>/scripts/pymol_interactions.py` |
| Complex | `interactions lig, site` |
| Interface | `interactions chain A, chain B` |
| More classes | `interactions lig, site, classes=default+water_bridge+clash` |
| No hydrogens drawn | `interactions lig, site, heavy=1` |
| Show Poor contacts | `enable interactions_hbond_poor` |
| Show distances as labels | `show labels, interactions` |
| Table to a file as well | `interactions lig, site, out=site_table.txt` |
| Remove, restoring the backbone helper | `interactions_clear` (`interactions_clear name=<name>` for a named run) |

## Common mistakes

| Mistake | Result | Fix |
|---|---|---|
| Ligand charges not set | No ligand salt bridge or cation-pi, silently | `alter` the ligand's carboxylate, amine and so on before calling, even when the user wants it quick |
| Measuring angles by hand | Wrong atom: the halogen-bond angle taken at the acceptor instead of the halogen, a Good bond called Poor | Report the grade the table gives |
| Colouring every class yellow, or reading "Maestro-style" as only a background | Classes cannot be told apart | Use the legend; the script sets the colours |
| Quoting your own rules of thumb for grades | Ungrounded thresholds | The bands are in `criteria.md`; cite them |
| Selections that share atoms | Error: the selections overlap | Make them disjoint, for example `site` as `byres (polymer.protein within 4 of lig)` and `lig` as the ligand only |
| Enabling the Poor objects unasked | The picture is cluttered with contacts the user did not ask for | Leave them disabled; mention them from the table |
| Reporting Maestro's cutoffs as this classifier's bands | Wrong numbers (Maestro detects cation-pi to 6.6 Å, this one to 6.0 Å) | Use `criteria.md`; its Tool differences section is for explaining disagreements |
| Reporting a `tautomer unknown` or `bond orders missing` row without the caveat | A guess presented as a finding | State the caveat with the row |
| `hydrogens=explicit` on a structure you protonated with `h_add` | Rotatable H placed arbitrarily misses real H-bonds | Keep `auto` |
| A ligand with no bond orders (PDB format) | No `cf_carbonyl` or `n_pi_star` rows; `bond orders missing` notes | Load mmCIF, or say the classes could not run |
| Typing `classes=default, water_bridge` | PyMOL splits arguments on commas | Join with `+` |
| Removing the output with `delete interactions` | Backbone atoms the command showed stay drawn over the cartoon | `interactions_clear` |
| Reporting only the counts after `full table written to <path>` | The rows, grades and notes are missing from the answer | Read the file and report from it |
| Improvising `cmd.get_raw_distances` or parsing distance objects | Non-existent API, failed calls | Use the table and the returned list |

## When to read criteria.md

Read `criteria.md` when the user asks why an interaction was graded as it was, asks for the criteria, bands or sources, or asks why Maestro, PLIP or Desmond lists a different set. It has the class table with RGB values, every band table, the sources, the tool-differences table and the citations.
