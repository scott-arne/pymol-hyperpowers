# Interactions backlog: design

Date: 2026-12-16. Status: approved design, spec under review.

This spec clears `BACKLOG.md`. It amends `docs/hyperpowers/specs/2026-12-15-highlighting-interactions-design.md` (the interactions spec below), which stays the reference for everything this spec does not change. Every task that changes a rule the interactions spec states adds a dated correction there, `Correction (<date>, backlog): ...`, so that spec stays the one description of the classifier.

## Goal

Fix every item in `BACKLOG.md`: one test race in the plugin's registry tests, nine chemistry and display rules in the interactions classifier, three adapter behaviours (undoing the backbone helper changes, tables longer than the MCP output limit, atomic re-runs), the skill text that goes with them, and the listed code tidying and test gaps. The last task of the plan removes each entry from `BACKLOG.md` whose items are all done; an item that cannot be done stays, with a line saying why.

## Global Constraints

- The classifier script `skills/highlighting-interactions/scripts/pymol_interactions.py` stays a single stdlib-only file that runs on Python 3.10.
- `src/pymol_hyperpowers/` does not change. Stage 1 changes a test only.
- Python code passes `uv run ruff format --check`, `uv run ruff check` and `uv run mypy` on the files it touches.
- Docstrings are reStructuredText. No emojis anywhere.
- Live tests start their own headless PyMOL processes; no test or task touches a PyMOL session the user has open.
- Unit tests: `uv run pytest tests/unit -q`. Live tests: `uv run pytest -m live -q` (they need an unsandboxed shell).

## Stage 1: Registry test race

`tests/unit/test_plugin_registry.py::test_a_forked_child_does_not_keep_the_records_lock_after_the_session_releases_it` fails often under load. The parent forks, releases its record lock and probes it at once. The child closes its inherited copy of the lock in an `os.register_at_fork` handler, but the parent can probe before the child has been scheduled to run that handler, so the probe sees the child's copy still holding the lock.

The test's child script (`FORK_UNDER_310`) gets a second pipe. The child writes one byte to it as its first action, which is after the fork handler has run, since the handler runs before `os.fork()` returns in the child. The parent reads that byte before its first probe. The assertions stay `["True", "True"]`. The plugin is unchanged: a child that has not yet run its handler holds the lock for microseconds, which no real caller can observe.

## Stage 2: Classifier chemistry

Each rule below names where the interactions spec states the rule it changes. "Implicit count" is the hydrogen count of an N, O or S without placed hydrogens (interactions spec, Hydrogen handling).

### 2.1 O on a saturated N counts no hydrogens

A terminal O (one covalent heavy neighbour) bonded to an N whose bond-order sum to covalent heavy neighbours is at least 4 (an order-4 bond counting 1.5) has an implicit count of 0. This takes precedence over the charged resonance group count and the per-atom count. It covers nitro, nitrate, aromatic N-oxides, nitrones and amine oxides whatever formal charges the file carries; a nitro group with +1 on N and no −1 on an O gave both O one H. A hydroxylamine N–OH (N bond-order sum 3) keeps its O–H.

Tests: a nitro group with +1 on N and no charge on either O gives both O a count of 0; the same with N +1 and one O −1 gives 0 and 0; a pyridine N-oxide in Kekulé form and in order-4 form gives 0; an N,N-dimethylhydroxylamine O gives 1.

### 2.2 The order-4 trigger reads only the central–terminal bond

A central atom and its terminals form a charged resonance group when the net formal charge is nonzero or when a bond of order 4 joins the central atom to one of its terminals. The code reads an order-4 bond anywhere on a terminal; it reads only the bond to the central atom after this change.

Test: a neutral carboxylic acid whose terminal O carries an order-4 bond to a hydrogen (a malformed file) keeps its per-atom counts, O=C 0 and O–H 1.

### 2.3 Charged groups in residues without bond orders

In a residue with no bond above order 1, a charged resonance group's terminals count floor((T − B) / n), without the divisibility condition of the 2026-12-16 final re-review correction. In such a residue the double bond is missing, so the per-atom fallback over-counts: a carboxylate with −1 on one O read [0, 1] and an amidinium with +1 read [3, 2]. With the floor they read [0, 0] and [2, 2]. Phosphates remain approximate in such residues under either formula, and their rows already carry `bond orders missing`. In residues with bond orders the divisibility condition stays.

Tests: carboxylate with single bonds and −1 on one O gives [0, 0]; amidinium with single bonds and +1 on one N gives [2, 2]; the existing phosphate tests with bond orders still pass.

### 2.4 Metal typing of anionic O

In `donor_type` (interactions spec, Metal coordination; Task 8 correction), a non-water O without placed hydrogens types as `ASPGLU_O` when either:

- it has formal charge −1 and at most one covalent heavy neighbour, whatever that neighbour's element (phenolate, alkoxide, N-oxide, nitro O⁻, hydroxide modelled outside a water residue); or
- it is a terminal O on an N covered by rule 2.1.

When the central atom is not C, P or S, or the O has no heavy neighbour, the row carries the note `anionic O target used`. The existing C, P and S cases keep their behaviour and no note. A water residue stays `OH2` whatever its charge.

Tests: a hydroxide O⁻ outside a water residue types `ASPGLU_O` with the note, and a phenolate O⁻ keeps `ASPGLU_O` with no note, because its centre is a C; a pyridine N-oxide O without charges types `ASPGLU_O` with the note; an Asp carboxylate without charges still types `ASPGLU_O` with no note; a neutral alcohol O still types `OH2` with `OH2 target used`.

### 2.5 Chalcogen donors need a pyridine-type ring N

The chalcogen donor is an S in an aromatic ring that also contains a pyridine-type N: a ring N with exactly two ring neighbours, no other covalent heavy neighbour, and a hydrogen count of 0. A ring whose only N is pyrrole-type (it carries an H or a third heavy neighbour) no longer qualifies. Beno 2015 describes the σ-hole on S as enhanced by an electron-withdrawing ring, the thiazole and thiadiazole cases; a pyrrole-type N donates electron density into the ring instead.

Tests: a thiazole S still gives a chalcogen row; an S in a five-membered aromatic ring whose N carries an H gives none.

### 2.6 Terminal alkyne carbon without bond orders

In a residue with no bond above order 1, a carbon whose only covalent heavy neighbour is a C at most 1.25 Å away is sp: it is not a methyl, and its hydrogen count is 1. A C≡C bond is about 1.20 Å and a C–C single bond about 1.53 Å, so the cutoff cannot catch a real methyl. This affects `ch_pi` (a methyl is graded from heavy atoms) and every rule that uses the carbon hydrogen count.

Tests: in a residue without bond orders, an ethynyl terminal C 1.20 Å from its neighbour is not a methyl and counts 1 H; a methyl C 1.52 Å from its neighbour is still a methyl and counts 3.

### 2.7 The ring-carbon rule applies per residue

The interactions spec states the Task 10 ring-carbon bond-order rule per molecule; the code applies it per residue, matching how bond orders are judged (`_residue_has_bond_orders`). The interactions spec gets a correction saying per residue. No code change.

### 2.8 Alternate locations on ring and charged-group labels

A ring label (`B/PHE 82/ring6`) or charged-group label gains ` (alt X)` when at least one of its atoms has a non-empty alternate location and every atom that has one has the same letter X. Atoms with mixed letters give no suffix. This matches the atom labels of the final-review correction.

Test: a Phe with A and B ring conformers gives two `pi_pi` rows labelled `... /ring6 (alt A)` and `... /ring6 (alt B)`.

### 2.9 One row per pair when rows are drawn from the donor heavy atom

With `heavy=1` or `hydrogens=heavy`, a placed donor's rows are drawn from the donor heavy atom. Those rows join the one-row-per-pair merge (`_merge_directions`) with the virtual and rotatable rows, so an NH2 whose two placed H both reach one acceptor gives one row, the better graded, and on a tie the one from the H with the lower atom key. The note `either may donate` is added only when the merged candidates have different donor atoms. With `heavy=0` and placed H trusted, rows are drawn from the H and stay one per H.

Tests: with `heavy=1`, an NH2 whose two placed H both pass to one acceptor gives one row without `either may donate`; with `heavy=0` it gives two rows; a hydroxyl pair merged under heavy drawing still carries `either may donate`.

## Stage 3: Adapter

### 3.1 Atomic re-run

`draw` stages the new output, then publishes it in a commit phase that it can undo. The old output stays recoverable until the new output is in place.

**Prefix.** A run picks a prefix `_hp_<8 random hex digits>_` such that no existing object name starts with it, drawing a new prefix until that holds. It never draws into, renames onto or deletes an object it did not create in this run.

**Stage.**

1. Check the name as `validate_name` does now, and compute which backbone atoms the new rows need (pure Python, no PyMOL call).
2. Draw every distance object and the centroid object as `<prefix>new_<suffix>`, where `<suffix>` is the final name without its `<name>_` prefix. Colour them, hide their labels and disable the Poor ones here, on the staged objects.
3. If any PyMOL call in stage raises, delete exactly the staged objects this run created and re-raise. Nothing of the old output has changed.

**Commit.** Release foreign members of the old group to the top level, then:

1. Rename each owned old object to `<prefix>old_<suffix>` and the old group to `<prefix>old_group`, with `cmd.set_name`.
2. Rename each staged object to its final name and group them under `name`.
3. Delete the `<prefix>old_` objects and the old group.
4. Restore the previous run's backbone overrides for this name and apply the new ones (3.2).

If step 1 or 2 raises, the command undoes what it completed, in reverse order, and re-raises: when an object called `name` now exists and is a group (only this run can have created it, since the old group was renamed aside first), each of its members is ungrouped and the empty group deleted; then each renamed staged object is renamed back, each old object and the old group get their own names back, and the staged objects are deleted. The old output is back under its own names. If an undo call itself raises, the re-raised error lists every `<prefix>` object left in the session so the user can recover them. If step 3 or 4 raises, the new output is already published; the error is re-raised, and the override registry reflects exactly the `cmd.set` and `cmd.unset` calls that succeeded. Foreign members released before the commit stay at the top level in every case.

Assumption: a distance object keeps its geometry after the pseudoatom object it was measured to is renamed with `cmd.set_name`, validate via a live probe that draws a `pi_pi` row (a centroid endpoint), renames, and compares the distance object's coordinates before the task that writes 3.1.

Tests (unit, stub `cmd`): a failure injected into `distance`, `pseudoatom`, `set_color`, `disable` (stage), into the first and a later `set_name` of commit step 1 and of step 2, into `group` of step 2 both before and after it has created the group (a stub that groups, then raises) each leaves the old group and members under their own names with no `_hp_` object behind, and a following run succeeds; a failure in the step 3 `delete` or in an override `set` leaves the new output published and the registry consistent with the calls that ran; an existing object named like a candidate prefix makes the run pick another prefix. Live: a re-run on 1HSG with different classes ends with exactly the new objects and no `_hp_` object.

### 3.2 Recording and restoring backbone overrides

Every atom whose `cartoon_side_chain_helper` the command sets is recorded in one registry shared by all output names. Each entry maps an atom (object name, atom index) to its prior value and the set of output names that use it. The prior value is the atom's own setting before the first run that touched it, or "unset" when it had none. Correction (2026-12-16, backlog): entries are matched by atom identity, not by index alone. An entry is keyed by the atom's object name, segi, chain, resi, name and alt, because adding or removing atoms (`remove`, `h_add`, removing alternate locations or waters) renumbers the atoms after them, and an index-keyed entry then restored the atom that took the old index, left the moved atom at 0, and in a re-run made `cmd.set` skip a new atom at a reused index. Applying, a needed atom is looked up by its identity and set through the index of the structure the run read. Restoring, the atom is found again by its identity with one `iterate` over its object (a selection built from the identity was rejected, since PyMOL reads a quoted resi `"-4"` as a range and splits a quoted name at `+`); an identity that matches no atom, or more than one, is skipped and its entry dropped. Correction (2026-12-17, backlog 2): the registry is replaced by claims on the atoms themselves, and the identity matching above goes with it. A changed atom carries three atom properties: `p.hp_ix_prior`, its own value before the first claim, or `-1` when it had none; `p.hp_ix_holders`, the output names that hold it, separated by single spaces; and `p.hp_ix_mark`, `1` on every claimed atom, so the selection `p.hp_ix_mark = 1` finds them all. Every change to a claim is one `cmd.alter` on that atom that sets all three keys together. Applying writes the claim first and then calls `cmd.set` to 0, on every needed atom in every run, already claimed or not, so a claim left by a failed call never leaves a needed atom unset. Restoring removes this name from `holders`, and for the last holder calls `cmd.unset` (prior `-1`) or `cmd.set` to the prior, and removes the claim only after that call returns. Atom properties are saved in a .pse and copied by `cmd.create`, so `interactions_clear` restores after a session load and restores such copies too. A shifted index or two atoms sharing an identity no longer matter, and a re-created atom, a reloaded file, and the atoms after `reinitialize` or `delete all` start unclaimed.

- Applying a name's overrides, per atom: when the atom already has an entry, add the name to it (the atom is already 0; no PyMOL call). Otherwise read the atom's prior value, call `cmd.set` to 0, and only after that call returns create the entry with the prior value and the name.
- Restoring a name's overrides, per entry that holds the name: when other names remain, remove the name (no PyMOL call). When it is the last name, call `cmd.unset` on the atom for "unset" or `cmd.set` to the prior value otherwise, and only after that call returns drop the entry. An atom that no longer exists is skipped and its entry dropped.
- A PyMOL call that raises leaves that atom's entry exactly as it was before the call, and the error propagates; atoms already processed keep their committed changes. So the registry always matches the calls that succeeded.
- The registry lives in the PyMOL process, kept in `sys.modules` under the key `pymol_interactions_state`, so re-running the script file reuses it. It also records which output names have run in this process. Correction (2026-12-16, backlog): the record is tied to the loaded session by a generation token: the registry carries a random origin and a counter that every registry write advances, and mirrors both into PyMOL's session storage (`cmd._pymol.session`), which a .pse saves and which loading a .pse replaces. Before every read or write the registry compares its token with the one the storage carries, and on a mismatch or when the storage carries none it discards its entries and the names that ran, with no PyMOL call, because the atom indices of a loaded session can name other atoms. So the record is discarded when a session (.pse) is loaded, including a merge load (`partial=1`), which also replaces the storage, and `interactions_clear` then reports no record and leaves the helper values as they are; a .pse saved after the last write carries the current token and keeps the record. The record is not discarded by `reinitialize` or `delete all`, which keep the storage. Correction (2026-12-17, backlog 2): the registry, its `sys.modules` key and its generation token are gone (see the correction to the first paragraph of 3.2). The claims live on the atoms and the list of drawn objects in `cmd._pymol.session` (3.3), so a .pse saves both and a session load no longer discards the record.

Assumption: PyMOL can report, per atom, whether the atom has its own value for `cartoon_side_chain_helper` and what it is, validate via a probe in a headless PyMOL (set the value on one atom, then read it per atom through `iterate` with `s.`, `cmd.get_setting_tuple` or `cmd.get` with an atom selection, and compare with an atom that was never set) before the task that writes 3.2. This is a prerequisite: if no API can tell an atom's own value from an inherited one, the task stops and the design goes back to the user; no lossy fallback is implemented.

Tests (unit): two names sharing one atom: restoring the first leaves the atom at 0, restoring the second restores its prior value; an atom with its own prior value 1 gets 1 back, an atom with none is unset; a `cmd.set` that raises on the first and on a later atom while applying, and a `cmd.set` or `cmd.unset` that raises while restoring (for a shared atom and a last-name atom, with both prior forms), leave the failing atom's entry unchanged and the earlier atoms' changes committed. Live (1HSG): after a run, the B/Gly27 N path atoms read 0; after `interactions_clear` they read the global value again; an atom given its own value 1 before the run reads 1 again after `interactions_clear`.

### 3.3 The `interactions_clear` command

`interactions_clear(name="interactions", quiet=0)` is registered with `cmd.extend("interactions_clear", interactions_clear)` next to `interactions`.

1. Check `name` against the same pattern as `interactions`; an existing object called `name` that is not a group raises `CmdException` and nothing is deleted.
2. Restore the name's backbone overrides (3.2).
3. Release foreign members of the group to the top level, as a re-run does.
4. Delete the objects the command owns (members of the group with a reserved name and the type `draw` gives them), then the group. Objects with reserved names outside the group are never deleted. No wildcard reaches `cmd.delete`. Correction (2026-12-17, backlog 2): after each run that publishes, the session attribute `cmd._pymol.session.hp_interactions` maps the run's name to the sorted list of objects it drew, assigned whole after commit step 2 (3.1). When the name has a list entry, a member is owned only when it is on the list and has the type `draw` gives it; a name with no entry (a group drawn by an earlier build, or one whose list a merge load replaced) keeps the reserved-name and type rule above. A re-run and `interactions_clear` move every member that is not owned to the top level. A re-run that would draw an object under the name of a member that is not owned deletes its staged objects and raises `CmdException("object '<obj>' in group '<name>' was not created by this command; choose another name")`, leaving the old output as it was. `interactions_clear` removes the name's entry, and every `interactions` and `interactions_clear` call first drops the entries whose name is gone or is no longer a group. Remaining limit: a measurement object or group the user deletes and re-creates under the same name inside the group cannot be told from the command's own, since groups and measurement objects carry no properties.
5. Unless `quiet`, print one line: `interactions_clear: restored <k> backbone atoms; deleted <m> objects and group <name>`, or `interactions_clear: nothing to clear for <name>` when there was no group and no record. When the group exists but this process has no record of the name having run (PyMOL restarted or a session was loaded), the line ends with `; no record of backbone changes for <name>, so they were left as they are`. Correction (2026-12-17, backlog 2): the name has a record when the session list has an entry for it or a claimed atom names it in `holders` (3.2); the condition "this process has no record of the name having run" becomes "neither the list nor any atom claim names it". After a session load the line no longer reports a missing record.

Tests (unit): clear deletes owned members and the group, releases a foreign member, leaves an `interactions_old` object outside the group, restores recorded atoms, and prints the lines above in each case. Live: covered in 3.2.

### 3.4 Tables longer than the output limit

**Budget.** The command reads `PYMOL_HP_MAX_OUTPUT_CHARS` with the plugin's own rules (`max_output_chars()` in `src/pymol_hyperpowers/plugin.py`, which `do` uses in the same PyMOL process): unset, empty or not parseable as a float gives 8000; otherwise the value is `int(float(value))`, so `2000.5` gives 2000. A non-finite value (`inf`, `nan`), which the plugin cannot convert, gives 8000. The table budget is that limit minus 1,000 characters, floored at 0, which leaves room for the echoed command and warnings; a limit of 1000 or less, zero or negative spills every table.

**Parameter.** `out` (default empty string) is appended after `hydrogens`, so every existing positional call keeps its meaning: `interactions(sel1, sel2, classes, name, heavy, quiet, hydrogens, out)`. Surrounding whitespace is stripped; an empty value means no file was asked for. A relative path resolves against PyMOL's working directory and is reported absolute.

**Behaviour**, with `quiet=0`:

- A table longer than the budget is written to a file, and the command prints, in place of the table: `Table: <n> rows, <c> characters, more than this output allows; full table written to <absolute path>`, then the per-class count lines, the clash radii note when present, `Backbone overrides: <k> atoms (listed in the file)`, and the hydrogens footer.
- The file is `out` when given, otherwise `<tempfile.gettempdir()>/pymol-interactions-<name>-<YYYYmmdd-HHMMSS>.txt`, with `-2`, `-3`, ... appended to the stem when the name exists. It holds the table exactly as it would print, UTF-8.
- A table within the budget prints in full; `out`, when given, is written as well.
- When the file cannot be written, the command prints `could not write <path>: <reason>` followed by the full table. Correction (2026-12-17, backlog 2): `out` must be a `str` or `None` (the same as `""`), checked before anything is drawn; anything else raises `CmdException("out must be a file path")`. The resolved destination (`os.path.realpath`, so a symlink is followed) is written by kind: a path that does not exist, or a regular file this process owns with one link, is replaced atomically through a staging file and a rename; a hard-linked file, a file another user owns, or a file that is not regular (`/dev/null`, a FIFO, a device) is written in place, which keeps the link, owner and kind but can leave a truncated file if the write fails; a directory is refused with `Is a directory` and a regular file this process cannot write with `Permission denied`, writing nothing. When the staging file cannot be created in the directory and the destination exists, the write falls back to in place, `out="/"` is refused as a directory, and a `ValueError` from a path the OS cannot take (one containing a NUL character) is reported as `could not write`. A new `out` file is created with mode 0o666, so the kernel applies the umask, and an existing file keeps its mode; the automatic file stays 0600, because it sits in the shared temporary directory. Correction (2026-12-17, backlog 3): the in-place write opens the resolved target without following a symlink and without creating it, checks that it is the file that was classified (same device and inode), truncates only a regular file, and refuses with `destination changed before writing` otherwise; the in-place fallback of the atomic replace is bound the same way; a symlink present when the command starts is still followed.

With `quiet=1` the command prints nothing. It writes `out` when given and writes no automatic file. When `out` cannot be written, it raises `CmdException("could not write <path>: <reason>")` after drawing, so the failure is not silent; the drawn output stays.

Tests (unit): limit 2000 and a 3000-character table print the summary and the file holds every row; the default limit and a short table print the table and write no file; `out` writes the file for a short table; `quiet=1` with `out` prints nothing and writes the file; `quiet=1` without `out` writes no file even for a long table; an unwritable `out` prints the warning and the full table, and under `quiet=1` raises `CmdException`; limits `2000.5`, `0`, `-5`, `inf`, `nan` and `abc` give budgets 1000, 0, 0, 7000, 7000 and 7000; `out` given positionally as the eighth argument is honoured. Live: a chain A against chain B run on 1HSG with `classes=all` and the limit set low inside PyMOL spills, and the file's row count equals the rows the command returns.

### 3.5 Skill text

SKILL.md:

- Removal is `interactions_clear` (`interactions_clear name=<name>` when a name was set) in the workflow and the quick reference. It says what the command restores.
- A step after "Read the table": when the output says the table was written to a file, Read that file and report from it.
- `out` joins the parameter list.
- One sentence: clashes are not reported for pairs that already form an H-bond, salt bridge, halogen bond, metal contact, chalcogen bond, aromatic C–H···O/N, C–F···C=O or n→π* contact.

criteria.md: the rules of 2.1 to 2.6 where it states the rules they change.

The live tests clean up with `interactions_clear` in place of `cmd.delete("interactions*")`.

## Stage 4: Tidying and test gaps

### 4.1 Code tidying

- The charged-group minimum terminal count gets its own constant, `_MIN_GROUP_TERMINALS = 2`, in place of `_RING_DEGREE`; a test patches `_RING_DEGREE` to 3 and shows a two-terminal carboxylate still forms a group.
- Merge `_badness` and `_hax_badness` into one helper; share the best-over-O loop of `cf_carbonyl` and `n_pi_star`.
- Move `_METAL_UNGRADED_MAX` (3.0 Å) and `_N_PI_SHORT` (2.6 Å) into `CRITERIA`, keeping their values. Correction (2026-12-16, plan gate): they move into a separate `THRESHOLDS: dict[str, float]` beside `CRITERIA`, because `CRITERIA` holds bands only and `_METAL_SEARCH_RADIUS` iterates a section's values as bands.
- `worst()` raises `ValueError` naming the grade when it meets a grade outside good, medium and poor, in place of the bare `tuple.index` error.
- Remove `CH_CLASSES`, which nothing outside a test uses, and that test's use of it.
- `_override_selection` builds its selection from `path` and loses the unreachable CA branch.
- The code at the old `s._by_key.get(key)` call uses a public `Structure` accessor.
- `_residue_has_bond_orders` uses an explicit not-built sentinel instead of an empty cache.
- Rename `_ring_n_overrides` and `Structure.ring_n_overrides` to `_ring_h_overrides` and `ring_h_overrides`, since they hold ring-carbon counts too.
- `_reserved_names` and the re-run delete list name only objects `draw` can create.
- `validate_name` rejects `all`, `none`, `sele`, `enabled`, `visible`, `center` and `origin` (case-insensitive) with `CmdException`.
- `Interaction` gains an optional `donor: AtomKey | None = None`, set on `hbond` rows; `_hbond_donors` reads it instead of falling back to both ends for a rotatable row without a merge note.
- Membership queries: Assumption: PyMOL can list a group's members without serialising every object in the session, validate via a probe in a headless PyMOL (`cmd.get_names` with a selection argument, `cmd.get_object_list`, or the group's `get_session` entry alone) before the task that changes `_release_foreign_members`. If one works, `_release_foreign_members` uses it; if none does, it serialises only objects that are not molecules plus molecules whose names are reserved, and the item is closed. Correction (2026-12-16, plan gate): no fallback is written; if no API works, `_release_foreign_members` stays as it is and the item stays in `BACKLOG.md` with the probe results.
- Live test helpers read group membership through one helper that documents the `get_session` tuple layout it relies on; `test_all_classes_registered` imports the script by path instead of reaching it through `cmd.keyword`; `tests/data/interactions/water_bridge.pdb` moves the ligand C that sits 2.19 Å from the water O to at least 3.3 Å, with the test's expected rows unchanged.

### 4.2 Test gaps

Each becomes a test that fails if the named path is mutated:

- H-bond band edges through `detect_hbond`; the salt-bridge Poor detector case at min 4.4 / centroid 5.0.
- Detector band-edge tests that tell an inclusive lower bound from an exclusive one (an exact edge value, not 1e-13 above it).
- A side-0 θ1 carbon for halogen bonds; a non-ring N asserted not sp2; the `ring5` label.
- `ch_pi` in heavy mode with placed H on a non-methyl C; a CH2 best-H case; `aromatic_hbond` in heavy mode with placed H.
- Water bridges and clashes: the salt-bridge clash exclusion; the heavy drawn end of a placed-H leg; the θ gate on a virtual-H leg, including under `hydrogens=heavy`; the side-2 untrusted-H filter in clash; the `aromatic_hbond` donor-H expansion; the `_hbond_donors` virtual and `either may donate` branches; `_h_for_theta` at exactly 100°.
- `test_perception_context_amide_n` gets an amide half that fails when side handling breaks; `test_3eqc_ligand_site_has_no_metal_row` also asserts the Mg lies within 6 Å of the site; the unit-test `StubCmd` rejects attributes PyMOL's `cmd` does not have (an allowlist of the methods the script calls); the swap test builds sided atoms through `read_structure`.

## Decisions

1. **Large tables spill to a file automatically.** When the table would not fit in the `do` output budget, the command writes it to a file and prints a summary with the path; `out=` writes the file on demand. Rejected: an `out=` parameter alone (an agent that forgets loses rows silently); a paged reprint command (more calls, rows kept in memory per name). The cost is that the script reads the plugin's environment variable.
2. **`interactions_clear` and re-runs restore the backbone overrides.** A shared registry counts which output names use each atom, and an atom gets its prior value back when no name uses it. Rejected: restoring on re-run only (removal stays incomplete); documenting the leftover changes (they accumulate). The record lives in the PyMOL process and is lost on restart or session load, and the clear command says so. Correction (2026-12-17, backlog 2): the record now lives on the changed atoms and in PyMOL's session storage, so a .pse saves it and a session load no longer loses it.
3. **Re-runs stage under a fresh prefix and publish through an undoable rename commit.** The old output is renamed aside, not deleted, until the new output is in place. Rejected: catching a failure after deleting the old output (the old output is already gone); swapping without undo (a failure in the swap itself loses the old output).
4. **An O on an N with bond-order sum at least 4 counts no hydrogens.** Rejected: clamping the group charge (still left one O–H on a nitro with +1 only); a nitro-only pattern (misses nitrate and N-oxides).
5. **Only the central–terminal bond triggers a group by order 4.**
6. **Residues without bond orders keep the floor of the group count.** Rejected: the per-atom fallback there (over-counts carboxylates and amidinium).
7. **Anionic O of any centre uses the anionic metal target.** Rejected: keeping C, P and S only (N-oxide and phenolate fell to the water target).
8. **Chalcogen donors need a pyridine-type N in the ring.** Rejected: the literal "contains N" (admits pyrrole-type N, which donates electron density).
9. **A terminal C within 1.25 Å of its C neighbour is sp in residues without bond orders.** Vinyl CH2 is out of scope.
10. **The ring-carbon rule is per residue**, by spec correction.
11. **Ring and group labels carry a shared alternate location.**
12. **Rows drawn from the donor heavy atom merge one per pair, placed rows included.**
13. **The registry race is fixed in the test.** The plugin's at-fork handler is correct; only the test probed too early.
14. **The interactions spec gets a dated correction for every rule this spec changes.**

## Out of scope

- Vinyl and other sp2 terminal carbons in residues without bond orders.
- Persisting the backbone override record in `.pse` files. Correction (2026-12-17, backlog 2): done; the record is kept as atom claims, and the drawn objects as a list in the session (second backlog spec, 1.1 and 1.2).
- Any change to the plugin's output budget or `do`.
