---
name: using-pymol
description: Use whenever PyMOL is involved - driving a PyMOL session through the pymol MCP tools (do, run, fetch, load, screenshot, render), writing PyMOL commands, .pml files or PyMOL Python scripts, or showing residues, side chains, ligands, binding sites, hydrogen bonds, polar contacts or other interactions.
---

# Using PyMOL

## Overview

The pymol MCP server decides which session to use and which tool to call; follow its instructions for that. This skill sets how structures are displayed. Every view of a protein or a protein-ligand complex gets bond orders, polar hydrogens shown and nonpolar hydrogens hidden, residues attached to the cartoon, and interactions drawn from the hydrogen that makes them.

A request from the user overrides any default here ("no hydrogens", "show the backbone", "lines, not sticks").

## The display recipe

Build any scene that shows residues, ligands or interactions in this order. The commands go through `do`, one per line. `resn MK1` stands for your ligand; `lig` and `site` are the selections made in step 3.

1. **Bond orders:** `set valence, on`. Set it explicitly, even though PyMOL 3 starts with it on: sessions, scripts and `.pymolrc` files can turn it off.
2. **Hydrogens:** when viewing a protein or a protein-ligand complex, show the polar hydrogens (on N, O and S) and hide the nonpolar ones (on C), on the protein and the ligand alike. If the structure has no hydrogens, set formal charges on the ionizable groups, then add hydrogens to N, O and S only (see Adding polar hydrogens). If it already has them, hide the nonpolar ones with `hide everything, hydro and nbr. elem C`, and keep `and not (hydro and nbr. elem C)` in every later `show` so they stay hidden. If the user said not to show hydrogens, skip this step and draw interactions between heavy atoms; if they asked for all hydrogens, show the nonpolar ones too.
3. **Selections, after the hydrogens:** `select lig, resn MK1`, then `select site, byres (polymer.protein within 4 of lig)`. A named selection holds the atoms that matched when it was made; one made before `h_add` lacks the new hydrogens, so they stay hidden and the backbone checks below find nothing. If `lig` or `site` already existed, run the `select` again.
4. **Side-chain helper:** `set cartoon_side_chain_helper, on`. With a cartoon shown, it hides the backbone N, C and O of residues drawn as sticks and attaches each side chain to the cartoon at CA.
5. **Whole residues:** show every atom of the `byres` selection as sticks: `show sticks, site and not (hydro and nbr. elem C)`, and `show sticks, lig and not (hydro and nbr. elem C)`. The helper decides which backbone atoms stay hidden.
6. **Backbone atoms in a highlighted interaction:** if a backbone atom takes part in an interaction you are drawing, turn the helper off for that atom, its hydrogen and the atoms that connect it to CA (see Backbone atoms in an interaction). Backbone atoms that are not in such an interaction stay hidden.
7. **Interactions from the hydrogens:** `set h_bond_from_proton, on`, then `distance hb, lig, site, mode=2` with no cutoff argument. Once hydrogens are present, PyMOL draws each polar contact from the donor hydrogen to the acceptor and applies its own angle-dependent H-bond criteria. To classify, grade or colour interactions beyond polar contacts, use the `highlighting-interactions` skill.
8. **Check before reporting:** use `count_atoms` to confirm that the polar hydrogens exist, and take a `screenshot` to confirm that the side chains meet the cartoon and the dashes start at hydrogens.

## Adding polar hydrogens

mmCIF and PDB files from the RCSB carry no formal charges on standard residues. A bare `h_add` therefore protonates every Asp and Glu carboxylate and leaves Lys as neutral NH2, which creates H-bonds that do not exist. Set the charges first, then add hydrogens to N, O and S only, so that no nonpolar hydrogens are created:

```
alter polymer.protein and ((resn ASP and name OD2) or (resn GLU and name OE2)), formal_charge=-1
alter polymer.protein and ((resn LYS and name NZ) or (resn ARG and name NH2)), formal_charge=1
h_add polymer.protein and elem N+O+S
h_add resn MK1 and elem N+O+S
hide everything, hydro and nbr. elem C
```

Name the ligand by residue name (or chain and residue number) here, not by a selection made earlier, and make `lig` and `site` afterwards.

- **The structure already has hydrogens** (a prepared, docked or simulated model): do not add more. Run only the `hide` line; the nonpolar hydrogens stay in the model but out of view.
- **Ligands:** `h_add` places hydrogens from the bond orders and formal charges the ligand already has. mmCIF from `fetch` brings bond orders. A ligand loaded from a PDB file or SMILES without them gets wrong hydrogens. Check it with `valence` on, and fix it before relying on its contacts.
- **His tautomers, metal sites, cofactors:** `h_add` picks one His tautomer and knows nothing about metal coordination. When an interaction depends on such a group, say which protonation state you displayed.
- `h_add` names hydrogens H01, H02 and so on, not `H`. Select a hydrogen by what it is bonded to: `hydro and nbr. (chain B and resi 29 and name N)`.

## Backbone atoms in an interaction

First find the backbone atoms that take part. After hydrogens are added, these two selections list the backbone acceptors and the backbone N-H hydrogens within H-bond range (2.6 Å from hydrogen to acceptor) of the ligand. They match the backbone endpoints that `distance ..., mode=2` draws:

```
iterate (site and name O) within 2.6 of (lig and hydro), print(chain, resn, resi, name)
iterate (hydro and nbr. (site and name N)) within 2.6 of (lig and acc.), print(chain, resn, resi, name)
```

Keep the parentheses. Without them `within` applies to only part of the expression; `hydro and nbr. (site and name N) within 2.6 of ...` tests the N, not its hydrogen, and silently returns nothing.

The helper is an atom-level setting, so it can be switched off for just the atoms the `iterate` lines printed. Name the chain they printed in each override; in a homodimer, a selection without a chain also unhides the same residue in the other chain, which makes no contact. Include the path back to CA so the atom stays connected to the residue:

```
# Backbone N-H donor of Asp29
set cartoon_side_chain_helper, 0, (chain B and resi 29 and name N+CA) or (hydro and nbr. (chain B and resi 29 and name N))
# Backbone C=O acceptor of Gly27
set cartoon_side_chain_helper, 0, chain B and resi 27 and name CA+C+O
```

## Quick reference

| Goal | Command |
|---|---|
| Bond orders | `set valence, on` |
| Polar hydrogens only | charges, then `h_add <sel> and elem N+O+S` |
| Hide nonpolar hydrogens on a model that has them | `hide everything, hydro and nbr. elem C` |
| Side chains attached to the cartoon | `set cartoon_side_chain_helper, on` plus `byres` selections |
| Show one backbone atom anyway | `set cartoon_side_chain_helper, 0, <atom, its H, path to CA>` |
| Polar contacts drawn from the hydrogen | `set h_bond_from_proton, on`; `distance hb, lig, site, mode=2` |
| One named H-bond | `distance hb1, <donor H>, <acceptor>, mode=0` |

## Common mistakes

| Mistake | Result | Fix |
|---|---|---|
| `show sticks, sidechain` | The `sidechain` selection excludes CA, so the side chains float off the cartoon | `show sticks, byres (...)` with the helper on |
| `show sticks, polymer within 4 of lig` | Residue fragments, cut at the 4 Å boundary | Wrap the selection in `byres` |
| Hiding `name C+N+O` by hand | Also hides backbone atoms that H-bond the ligand; Pro loses its ring N | Helper on, atom-level override for the atoms in an interaction |
| Helper override with no chain, e.g. `resi 27 and name CA+C+O` | In a homodimer, also unhides the same residue in the other chain, which makes no contact | Use the chain the `iterate` lines printed |
| `select lig, ...` before `h_add` | `lig` lacks the new hydrogens: the ligand's polar H stay hidden and backbone checks return nothing | Make or remake selections after `h_add` |
| `h_add` with no charges set | Neutral Asp, Glu and Lys, and spurious H-bonds | Set formal charges first |
| `distance ..., 3.5, mode=2` on a structure without hydrogens | Dashes between heavy atoms, with no angle test | Add polar hydrogens, then `mode=2` with no cutoff |
| Restricting donors to `elem N` | Misses the OH donors of Ser, Thr, Tyr and the ligand | Pass the whole selections; `mode=2` finds the donors |

## Arguments for skipping hydrogens

| Argument | Answer |
|---|---|
| "The structure has no hydrogens, so I won't add any" | That is why they are added. Crystal structures rarely have them. |
| "h_add is unreliable / protonation is ambiguous" | Set the charges as above, and state any His or ligand protonation you chose. Heavy-atom dashes hide the ambiguity; they do not resolve it. |
| "No time, it's quick" | The charge, `h_add` and `hide` lines take seconds. |
