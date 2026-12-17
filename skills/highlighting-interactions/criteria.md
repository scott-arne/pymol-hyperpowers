# Interaction criteria

Reference for `highlighting-interactions`: the classes, their colours, the grading bands and the sources behind them. Read it to explain why an interaction got its grade, to answer a request for the criteria, or to explain why another tool (Maestro, PLIP, the Desmond Simulation Interactions Diagram) lists different contacts. It has no workflow; `SKILL.md` has the steps.

All distances are in Å and all angles in degrees. One boundary rule governs every table: a band "a–b" is the half-open interval [a, b); "≤x" means [0, x) and "<x" the same; "≥x" and ">x" mean [x, ∞) for distances and [x, 180] for angles; an angle band ending at 180 includes 180. So a value exactly on a shared edge always belongs to the band that starts there (H···A of exactly 2.5 Å is Poor, not Medium). The script stores every band in this form, and the band-edge tests check it. "deriv." marks a band derived here from a source's reported distribution (its peak plus a margin) rather than stated by the source.

Each class-section heading says which of the two guides the user supplied it follows ("neither guide" means the values come from the cited sources alone). Where the guides disagreed, the value here comes from the primary sources listed under the class.

## Class table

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

## Hydrogen bond (follows guide 1 on D···A, guide 2 on the angle floor)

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

## Hydrogen bond graded from heavy atoms (`hbond`, rotatable donors, neither guide)

Used for every rotatable donor (see Hydrogen handling below). The class name and colour are those of `hbond`; the rows go into the same objects. Each rotatable donor and acceptor pair gives at most one row, whatever number of hydrogens the donor carries.

| Criterion | Good | Medium | Poor |
|---|---|---|---|
| D···A | 2.6–3.0 | 2.5–2.6, 3.0–3.3 | <2.5, 3.3–3.6 |
| X–D···A | 89.5–129.5 | 75.5–89.5, 129.5–143.5 | 68.5–75.5, 143.5–150.5 (deriv.) |
| D···A–X | 110–150 | 90–110, 150–180 | — |
| D out of the acceptor plane (sp2 acceptors only) | ≤25 | 25–40 | 40–90 |

- **D···A** keeps the H-bond table's bands, including the charge-assisted rule (below 2.5 Å in a cation–anion pair grades Medium, with the same note).
- **X–D···A:** X is each covalent heavy neighbour of the donor; the worst angle counts. A donor with no heavy neighbour (water) has no such angle and skips this criterion. Derivation: a rotatable H lies on a cone at about 109.5° to X–D, so the smallest angle any rotamer makes between D→H and D→A is |X–D···A − 109.5°|. With D–H 0.97 Å and H···A 1.9 Å, the angle at D that corresponds to D–H···A of 150°, 130° and 120° is 20.0°, 33.6° and 40.6°, which gives the ±20°, ±34° and ±41° bands around 109.5°. An sp3 N with two heavy neighbours has a nearly fixed H, but treating it like the others keeps one rule.
- **D···A–X** and the **out-of-plane angle** are the H-bond table's criteria with D in place of H, and the same bands. D sits about 1 Å further back along the same line as H in a straight H-bond, so the two angles differ by a few degrees for Good geometry; this is an approximation.
- **Both directions:** when two rotatable donors are each also an acceptor (two hydroxyls, a hydroxyl and a water), both directions are graded. If both pass, one row is kept: the better grade, and on a tie the one whose donor has the lower atom key (object name, then index). The row carries the note `either may donate`.
- **Measures:** `d_a`, `xda` (the worst X–D···A), `dax` (the worst D···A–X) and `oop`. The table prints them as `D..A`, `X-D..A`, `D..A-X` and `oop`.
- **Sources:**
  - McDonald & Thornton 1994 (HBPLUS): heavy-atom criteria D···A ≤ 3.9 Å with D–A–AA and other angles ≥ 90°, used when hydrogens are absent or rotatable.
  - Mills & Dean 1996, as used in ChimeraX's H-bond finder: hydroxyl donors judged from heavy atoms, with D···A of about 3.0–3.2 Å depending on the pair.
  - Baker & Hubbard 1984: the 120° D–H···A floor behind the Poor band.
  - Arpeggio (Jubb 2017) reports angle-free "polar" contacts for the same reason; this table keeps an angle because a rotatable H still has to reach the acceptor from its cone.

## Salt bridge (heavy-atom distance from guide 1; the Kumar & Nussinov centroid check from guide 2)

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

The script finds these groups from the formal charges set before the call (`using-pymol` for the protein; the ligand's must be set by hand).

A pair that is both H-bonded and a salt bridge is reported, and drawn, in both classes. Maestro shows salt bridges and H-bonds as separate toggles. Excluding H-bonded pairs is the Desmond SID rule for "ionic", not Maestro's; guide 2 mixed up the two.

Sources:

- Barlow & Thornton 1983: ion pairs at ≤ 4 Å.
- Kumar & Nussinov 2002, Biophys J: salt bridges, N–O bridges and longer-range pairs. About 92% of salt bridges are stabilising, against about 33% of longer-range pairs.
- PLIP sets its limit at 5.5 Å; Maestro detects at 5.0 Å.

## Halogen bond (neither guide; closest to guide 1)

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

## π–π stacking (mostly guide 2)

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

## Cation–π (follows guide 1)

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

## Metal coordination (guide 2's tiers with corrected targets)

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
  - an O in an anionic group, or a carboxylate O → Asp/Glu O; also an O with formal charge −1 and at most one heavy neighbour, or a terminal O on an N of bond-order sum 4 or more, or on an N with three heavy neighbours of which two or more are terminal O (phenolate, N-oxide, nitro or nitrate O with or without bond orders, lone hydroxide), with the note `anionic O target used` when the centre is not C, P or S;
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

## Aromatic C–H···O/N (`aromatic_hbond`, guide 2)

The donor is a C–H whose carbon is in an aromatic ring; the acceptor is as for H-bonds. The H is the placed one or a virtual one (see Hydrogen handling below); an aromatic C–H position is fixed by the ring, so the virtual H is exact.

| Criterion | Good | Medium | Poor |
|---|---|---|---|
| H···A | ≤2.5 | 2.5–2.7 | 2.7–2.8 |
| C–H···A | ≥140 | 120–140 | 90–120 |
| C···A | ≤3.7 | ≤3.7 | ≤3.7 |

Sources:

- Horowitz & Trievel 2012: van der Waals cutoffs of 2.7 Å and 3.7 Å.
- Derewenda 1995: mean C···O is 3.5 Å.
- Maestro has a separate aromatic H-bond type, with separate criteria for O and sp2 N acceptors. Its default numbers were not found.

## CH–π (`ch_pi`, neither guide; guide 1's 4.7 Å exceeds Brandl's limit)

| Criterion | Good | Medium | Poor |
|---|---|---|---|
| C···centroid | ≤4.0 | 4.0–4.3 | 4.3–4.5 |
| C–H···centroid | ≥150 | 135–150 | 120–135 |
| H projected onto the ring plane, distance from the centroid | ≤1.2 | ≤1.2 | ≤1.2 |

The C–H comes from any carbon on the other side from the ring, aromatic or not. The H is placed or virtual (see Hydrogen handling below).

A methyl carbon without a trusted placed H is graded from heavy atoms instead. In a residue without bond orders, a carbon whose only heavy neighbour is a C at most 1.25 Å away is a terminal alkyne carbon (sp, 1 H), not a methyl:

| Criterion | Good | Medium | Poor |
|---|---|---|---|
| C···centroid | ≤4.0 | 4.0–4.3 | 4.3–4.5 |
| C projected onto the ring plane, distance from the centroid | ≤2.1 | ≤2.1 | ≤2.1 (deriv.) |

The 2.1 Å is Brandl's 1.2 Å for the H plus the largest in-plane offset of a 1.09 Å C–H at the 120° C–H···centroid floor (1.09 · sin 60° ≈ 0.94 Å). Brandl's criteria themselves need the H; this heavy-atom form is derived here. These rows carry `graded from heavy atoms` and are drawn from the C.

Sources:

- Brandl 2001: C···centroid ≤ 4.5 Å, angle above 120° and projection ≤ 1.2 Å.
- Ringer 2007: an alkyl CH–π optimum at 3.7 Å.
- The inner bands are deriv.

## C–F···C=O (`cf_carbonyl`, guide 2, Good floor lowered)

| Criterion | Good | Medium | Poor |
|---|---|---|---|
| F···C | 2.8–3.2 | 3.2–3.5 | 3.5–3.7 |
| F···C=O | 80–100 | 70–80, 100–110 | 60–70, 110–120 |

- F···C below 2.7 Å is not reported.
- **Sources:**
  - Pollock 2015: an FMAP shell of 2.8–3.2 Å covers about 80% of PDB fluorines; contacts below 2.7 Å or within 60° of the C=O axis are rejected.
  - Paulini 2005: the contact is orthogonal to the C=O.
  - The angle bands are deriv.

## Chalcogen (`chalcogen`, guide 2, deriv.)

The donor is an S in an aromatic ring that also contains a pyridine-type N (thiazole, thiadiazole): a ring N with two ring neighbours, no other heavy neighbour and no H. A ring whose only N is pyrrole-type does not qualify. The acceptor is an O or N acceptor. The angle is C–S···A, and the larger of the two C neighbours counts.

| Criterion | Good | Medium | Poor |
|---|---|---|---|
| S···A | ≤3.2 | 3.2–3.32 | 3.32–3.6 |
| C–S···A | ≥150 | 135–150 | 120–135 |

Sources:

- Beno 2015: the σ-hole lies on the extension of the C–S bond.
- Biswal 2022: a 3.32 Å PDB cutoff, but most PDB S···O contacts lack a σ-hole. That is why only electron-poor S qualifies.

## Amide–π (`amide_pi`, neither guide)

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

## Sulfur–π (`sulfur_pi`, neither guide; guide 1 had the geometry inverted)

The donor is the S of Cys, or any S with one heavy neighbour; the class covers thiols and thiolates. Met-like thioethers belong to CH–π (Bissantz). The angle is the S position measured from the ring normal.

| Criterion | Good | Medium | Poor |
|---|---|---|---|
| S···centroid | 3.5–4.0 | 4.0–5.0 | 5.0–6.0 |
| angle from the normal | ≤20 | 20–40 | any, up to 90 |

Ringer 2007 reports a PDB peak at 3.5–4.0 Å and 0–10°, and a weaker edge cluster at 5.0–5.5 Å and 85–90°.

## Anion–π (`anion_pi`, neither guide; low confidence)

Only electron-poor rings qualify: a ring with a pyridine-type N (in the ring, two ring neighbours and no H), or a ring carrying at least two F substituents (deriv.). The anion is an anionic group, located at its centroid.

| Criterion | Good | Medium | Poor |
|---|---|---|---|
| anion···centroid | ≤4.0 | 4.0–4.5 | 4.5–5.0 |
| angle from the normal | ≤30 | ≤30 | ≤30 |

All bands are deriv. from the protein medians in Lucas 2016 (4.2–4.4 Å).

## n→π* (`n_pi_star`, neither guide)

The donor is a carbonyl O, and the acceptor is the carbonyl C of a C=O on the other side.

| Criterion | Good | Medium | Poor |
|---|---|---|---|
| O···C | ≤3.2 | 3.2–3.4 | 3.4–3.5 |
| O···C=O | 99–119 | 89–99, 119–129 | 79–89, 129–139 (deriv.) |

- O···C below 2.6 Å carries the note `short (Bartlett outlier range)`.
- Good is Bartlett 2010's criterion; the outer bands are deriv.

## Water bridge (`water_bridge`, guide 2)

A bridge is one water O with one polar leg to each side. A leg runs from an N or O donor or acceptor on that side to the water O. Each leg is graded by its distance; a leg whose atom is a donor with a hydrogen must also have D–H···Ow ≥ 100° (PLIP's θ). That check uses a placed H the mode trusts or a virtual H (see Hydrogen handling below); a rotatable donor has no H to check, and its leg is graded by distance alone. Under `hydrogens=heavy` a planar N with a fixed position still has its virtual H, as in H-bonds; only placed H are dropped. Legs drawn from a virtual or rotatable donor start at the donor heavy atom. A bridge with a leg that used a virtual H carries the note `virtual H` once; a leg graded by distance alone adds no note, because acceptor legs have always been graded that way. The bridge takes the grade of its worse leg.

| Criterion | Good | Medium | Poor |
|---|---|---|---|
| leg distance (heavy atom···Ow) | 2.6–3.0 | 2.5–2.6, 3.0–3.3 | 3.3–4.1 |

Sources:

- PLIP: 2.5–4.1 Å, ω 71–140° and θ ≥ 100°. ω needs water hydrogens, which crystal structures lack, so it is not used.
- Desmond SID: 2.8 Å, with 110° and 90°.

## Clash (`clash`)

This class covers any atom pair across the sides, hydrogens included. It excludes pairs within three bonds, pairs that are in an H-bond or a salt bridge, and the two atoms of every atom-to-atom row of `halogen`, `metal`, `chalcogen`, `aromatic_hbond`, `cf_carbonyl` and `n_pi_star` (found whatever classes were asked for, with an excluded donor's hydrogens), because those contacts sit inside 0.89 of the vdW sum by design. Under `auto` it leaves out placed hydrogens on rotatable donors, and under `heavy` there are no hydrogens (see Hydrogen handling below).

- *ratio* is the distance divided by the sum of the two atoms' PyMOL vdW radii.
- The pair is `ugly` when the ratio is ≤ 0.75 and `bad` when it is ≤ 0.89. Both are drawn, in red and orange.

These are Maestro's bad and ugly ratios; Maestro's good-contact ratio, 1.30, is not used.

The radii are PyMOL's, not Maestro's, and a note under the table says so. Maestro also excludes H-bonded pairs by default.

## Tool differences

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

Maestro's defaults are assumed unchanged since those sources and have not been checked against a current Maestro installation. Report Maestro values as Maestro's documented defaults, not as current settings.

## Hydrogen handling

The band tables above assume a hydrogen position. The three `hydrogens` modes decide where it comes from (the choice between them is in `SKILL.md`).

- **Placed:** a hydrogen in the model that the mode trusts. `explicit` trusts every placed H. `auto` trusts placed H only on a planar N. `heavy` trusts none.
- **Virtual:** a planar N whose hydrogen positions the heavy atoms fix (N in an aromatic ring, or bonded to an atom with a bond of order 2 or 4): the H lies on the external bisector of its two neighbours at 1.01 Å. Graded by the H-bond table, with the note `virtual H`. Aromatic and sp3 C-H have virtual positions at 1.08 Å for `aromatic_hbond` and `ch_pi`. A terminal alkyne C-H has its virtual H on the line from the neighbouring C through the alkyne C, 1.06 Å beyond it, for `ch_pi`; the alkyne C is one whose only heavy neighbour is a C bonded by order 3, or, without bond orders, at most 1.25 Å away.
- **Rotatable:** every other donor (O-H, S-H, an sp3 N, water). Its H could be anywhere on a cone, so it is graded from heavy atoms by the heavy-atom H-bond table, with the note `graded from heavy atoms`. A placed H on such a donor is ignored under `auto`.
- Rows graded from a virtual H or from heavy atoms are drawn from the donor heavy atom, since no placed H exists to draw to.
- Hydrogen counts on N, O and S come from placed hydrogens when the residue has any, otherwise from bond orders and formal charges (target valence 3 for N, 2 for O and S, adjusted by the formal charge). A neutral imidazole ring cannot be assigned a tautomer: both ring N count as donor and acceptor and the row carries `tautomer unknown`. A ligand with no bond above order 1 has implicit counts from single bonds and its rows carry `bond orders missing`. A terminal O on an N whose bond-order sum is 4 or more (nitro, N-oxide, amine oxide) counts 0 hydrogens, and so does a terminal O on an N with three heavy neighbours of which two or more are terminal O (nitro or nitrate without bond orders). A hydroxylamine O keeps its H. In a five-membered ring with a ring O or S (oxazole, thiazole), a ring N with two heavy neighbours counts 1 hydrogen when the ring's formal charges sum above 0 (N-protonated thiazolium) and 0 otherwise. In a charged resonance group (carboxylate, amidinium) the terminals share the remaining hydrogens evenly, so a carboxylate O counts 0 and an amidinium N counts 2; without bond orders that share is rounded down.

## Citations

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
