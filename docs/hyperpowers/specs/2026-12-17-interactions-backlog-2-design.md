# Interactions backlog, second round: design

Date: 2026-12-17. Status: approved design, spec under review.

This spec clears `BACKLOG.md` as it stands at commit 45b8422. It amends two specs, which stay the reference for everything this spec does not change:

- `docs/hyperpowers/specs/2026-12-15-highlighting-interactions-design.md` (the interactions spec);
- `docs/hyperpowers/specs/2026-12-16-interactions-backlog-design.md` (the first backlog spec).

Every task that changes a rule either spec states adds a dated correction there, `Correction (2026-12-17, backlog 2): ...`, so each spec still describes the classifier as built.

## Goal

Fix every item in `BACKLOG.md`. The items fall into four groups:

- the override registry and output ownership: five registry limits, plus deleting a user's object that carries a reserved name;
- the `out` file and adapter tidying: seven items;
- three hydrogen-count and hydrogen-placement rules;
- eight test gaps, including one live failure that has not been reproduced.

The last task removes each `BACKLOG.md` entry whose items are all done and deletes the file once it is empty. A limit that remains by design moves into the skill text, not the backlog.

## Global Constraints

- The classifier script `skills/highlighting-interactions/scripts/pymol_interactions.py` stays a single stdlib-only file that runs on Python 3.10.
- `src/pymol_hyperpowers/` does not change.
- Python code passes `uv run ruff format --check`, `uv run ruff check` and `uv run mypy` on the files it touches.
- Docstrings are reStructuredText. No emojis anywhere.
- Live tests start their own headless PyMOL processes. No test and no task touches a PyMOL session the user has open, and no task calls the pymol MCP tools.
- Unit tests: `uv run pytest tests/unit -q`. Live tests: `uv run pytest -m live -q` (they need an unsandboxed shell).
- The facts below were probed in a headless PyMOL 3.2.0 on 2026-12-17, and the design rests on them:
  - an atom property set with `cmd.alter(sel, "p.<key> = <value>")` reads back through `iterate` as `p.<key>`, reads `None` when unset, and is removed by assigning `None`;
  - `cmd.create` copies atom properties, and they survive `cmd.save` to `.pse`, `cmd.reinitialize()` and `cmd.load`;
  - the selections `p.<key> = <value>` and `p.<key> in <value>` match on a property, and a bare `p.<key>` is a syntax error;
  - attributes set on `cmd._pymol.session` are saved in a `.pse`, restored on load, and kept through `reinitialize`;
  - `cmd.set_property` works on molecule objects but not on measurement objects or groups, and `cmd.set_title` does nothing on a measurement object.

## Stage 1: What the command records

### 1.1 Backbone overrides are claims on the atoms

The in-process registry goes, along with everything that served it: `_STATE_MODULE`, `_override_registry`, `_session_registry`, the origin and generation token, `_GENERATION_ATTR`, `OverrideEntry`, `AtomIdentity` and `_object_indices`. A changed atom now carries its own record in three atom properties:

| Property | Value |
|---|---|
| `p.hp_ix_prior` | The atom's own `cartoon_side_chain_helper` value before the first claim (an int), or `-1` when the atom had none and inherited it |
| `p.hp_ix_holders` | The output names that hold the atom, separated by single spaces, each name once |
| `p.hp_ix_mark` | `1` on every claimed atom, so the selection `p.hp_ix_mark = 1` finds them all |

The key names are module constants. The helper setting is boolean, so `-1` cannot be a real prior.

**Reading a claim.** An atom is claimed when `p.hp_ix_mark == 1`. Its prior is `p.hp_ix_prior` when that is an int, and `-1` otherwise. Its holders are `p.hp_ix_holders.split()` when that is a str, and empty otherwise. A claimed atom with no holders is released, and its prior restored, by the next restore of any name. Properties on an atom that is not marked are ignored and are overwritten when the atom is next claimed.

**Writing a claim.** Every change to an atom's claim is one `cmd.alter` call on that one atom, setting all three keys together (setting them to `None` to remove the claim). A failure in that call therefore leaves the claim either as it was or as intended, never half-written.

- **Applying a name's overrides** (to the atoms the run read, through their current object and index):
  - An unmarked atom has its prior read with `atom_setting`. Then one `cmd.alter` writes the claim (prior, holders = the name, mark = 1), and after that call returns, `cmd.set` sets the atom to 0.
  - An atom that is already marked gets one `cmd.alter` adding the name to `holders` (when it is not there yet). Then `cmd.set` sets it to 0 as well. Setting an atom that is already 0 changes nothing, and it means a claim left over from an earlier failure can never leave a needed atom unset.
  - Every atom whose value the command may have changed therefore carries a claim. If `cmd.set` raises, the claim restores the value the atom already had, which leaves it unchanged.
- **Restoring a name's overrides:**
  - One `iterate` over `p.hp_ix_mark = 1` reads `model`, `index`, `holders` and `prior` for the marked atoms only.
  - An atom held by other names too gets one `cmd.alter` removing this name from `holders`.
  - For the last holder, the command calls `cmd.unset` when the prior is `-1` and `cmd.set` to the prior otherwise. Only after that call returns does one `cmd.alter` remove the claim.
  - If the removing `cmd.alter` raises, the atom keeps its claim with its prior value already restored. The next run that needs the atom sets it to 0 again (see above), and the next restore puts the prior back again. Both are correct.
  - Any call that raises leaves that atom's claim as it was before the call. Atoms already processed keep their changes, and the error propagates.
  - `keep` (in `reconcile_overrides`) becomes a collection of `(object, index)` pairs from the atoms the run read.
- `reconcile_overrides` and `apply_backbone_overrides` keep their order of operations and their failure behaviour (first backlog spec 3.1 commit step 4 and 3.2).

What follows from storing the record on the atom:

- A shifted index, or two atoms sharing an identity, no longer matters.
- A re-created atom, a reloaded file, and the atoms after `reinitialize` or `delete all` all start unclaimed.
- A `.pse` save and load keeps the claims, so `interactions_clear` restores after a session load.
- A copy made with `cmd.create` carries the claims and the copied value 0. Clearing a name therefore restores the copy too, and the skill text says so.

Tests (unit, stub `cmd` extended with an atom-property store that honours `p.` in `alter`, `iterate` and the `p.hp_ix_mark = 1` selection):

- two names share an atom: restoring the first leaves it at 0, restoring the second restores the prior;
- a prior of 1 is set back to 1, and a prior of `-1` is unset;
- a `cmd.set` that raises while applying leaves a claim whose restore writes back the original value;
- a `cmd.set` or `cmd.unset` that raises while restoring leaves that atom's claim unchanged, with earlier atoms committed;
- an atom removed and re-created with the same identity is unclaimed and gets a new claim with its own prior;
- two atoms with the same identity in one object are each claimed and restored on their own;
- a `cmd.alter` that raises while writing a new claim leaves the atom unmarked, and `cmd.set` is not called for it;
- a `cmd.alter` that raises while adding a holder leaves `holders` unchanged;
- a `cmd.alter` that raises while removing a claim after its restore leaves the claim in place: a following run calls `cmd.set` 0 on that atom, and a following restore sets the prior again;
- an atom marked with a non-int prior and non-str holders is released by the next restore and gets `cmd.unset`.

Tests (live, 1HSG):

- after a run, save a `.pse`, call `cmd.reinitialize()`, load the `.pse` and call `interactions_clear`: the B/Gly27 N path atoms read the global value again;
- `remove hydro` then `h_add` between a run and `interactions_clear`: a re-created H has no claim, and the clear leaves it as it is;
- `restore_overrides` on an object of at least 10^5 atoms with 10 claimed atoms finishes within 2 s. Build it from 60 copies of 1HSG, each given its own segi, combined into one object with `cmd.create`.

### 1.2 Drawn objects are listed in the session

After each run that publishes, the session attribute `cmd._pymol.session.hp_interactions` maps the run's name to the sorted list of object names that run drew: `{name: [str, ...]}`. It holds plain data only, because PyMOL pickles the session.

**Reading the list.** A missing attribute, or a value that is not a dict, reads as `{}`. An entry whose key is not a str, or whose value is not a list of str, is dropped. Reading never raises.

**Writing the list.** The command builds the new dict in Python and assigns the whole attribute once. That happens after commit step 2 (first backlog spec 3.1) has put the new objects under their final names, and before step 3. A run that fails before then leaves the previous list. The assignment makes no PyMOL call. If it raises anyway, it counts as a failure after publication, like steps 3 and 4: the new output stays published, the old list stays as it was, and the error propagates.

Deciding which group members are the command's own, for a re-run and for `interactions_clear`:

- **The name has a list entry:** a member is owned when it is on the list and it passes the existing type check (`_is_own_output`).
- **The name has no entry:** a member is owned when it has a reserved name and passes the type check. This is the rule before this spec. It covers groups drawn by an earlier build and groups whose list a merge load replaced.
- Every member that is not owned is moved to the top level, as now. One exception: a member that is not owned, has a reserved name, and has the name of an object this run would draw. Moving it out would leave two objects competing for that name. So once the staging step has finished, the run deletes its staged objects and raises `CmdException("object '<obj>' in group '<name>' was not created by this command; choose another name")`. That is the message `validate_name` already gives for a reserved member of the wrong type. The old output stays as it was.
- `interactions_clear` removes the name's entry after it deletes the group.
- Each `interactions` and `interactions_clear` call first drops the list entries whose group no longer exists.

**Correction (2026-12-17, backlog 3):** a run that draws nothing removes the name's list entry instead of recording an empty list. `interactions` also checks the reserved words before the existing-object-not-a-group rule, so `name=sele` reports the reserved message even when a selection `sele` exists; `interactions_clear` still does not check reserved words.

The skill text records two remaining limits:

- If you delete one of the command's measurement objects and make your own with the same name in the group, the command cannot tell them apart, because measurement objects carry no properties.
- A merge load (`partial=1`) of another `.pse` replaces the list. The groups then fall back to the older rule.

Tests (unit):

- a user measurement named `<name>_halogen` (a reserved name) moved into a group whose run drew no halogen bonds is moved out by both a re-run and `interactions_clear`, and is not deleted;
- with no list entry, the same `<name>_halogen` user measurement is deleted (the older rule);
- a re-run that would draw `<name>_hbond` while a user measurement of that name, not on the list, sits in the group raises the message above, leaving the old output and the user object as they were;
- a missing attribute, a non-dict value and a malformed entry each read as no entry, without raising;
- a session object whose attribute assignment raises leaves the new output published and the error propagating;
- the list after a run equals the drawn objects;
- `interactions_clear` removes the entry;
- an entry whose group is gone is dropped at the next call;
- a failure in stage or commit step 1 or 2 leaves the previous list.

Test (live, 1HSG): after a run, a `.pse` save and load, a user measurement named `interactions_halogen` is grouped into `interactions`, then `interactions_clear` runs. The user measurement remains at the top level, and the drawn objects are gone.

### 1.3 The clear command's report

`interactions_clear` counts as having a record for a name when the list has an entry for it or a claimed atom names it in `holders`. The lines in first backlog spec 3.3 step 5 are otherwise unchanged. Their condition "this process has no record of the name having run (PyMOL restarted or a session was loaded)" becomes "neither the list nor any atom claim names it". After a session load, the line no longer reports a missing record.

## Stage 2: Output file and adapter tidying

### 2.1 `out` is checked before anything is drawn

In `interactions`, `out` must be a `str` or `None`, and the signature becomes `out: str | None = ""`. `None` means the same as `""`, the default: no file is requested. Anything else raises `CmdException("out must be a file path")` before `draw` or any other PyMOL call that changes the session. Tests (unit): `out=5` raises, and the stub `cmd` records no `distance`, `pseudoatom` or `set_name` call; `out=None` behaves as `out=""`.

### 2.2 How the table reaches an existing destination

A new function `_destination_mode(target: Path) -> tuple[str, str]` returns `(mode, reason)` for the resolved `out` path (after `os.path.realpath`). The mode is `"replace"`, `"in_place"` or `"refuse"`, and the reason is the refusal reason, or `""` for the other modes:

| Destination | Mode |
|---|---|
| does not exist | `replace` |
| a directory | `refuse` with reason `Is a directory` |
| exists and is not a regular file (device, FIFO, socket) | `in_place` |
| a regular file this process cannot write (`os.access(target, os.W_OK)` false) | `refuse` with reason `Permission denied` |
| a regular file with `st_nlink > 1`, or with `st_uid != os.getuid()` | `in_place` |
| any other regular file | `replace` |

- **`replace`** is the existing atomic write in `_replace_file`. When creating the staging file fails with `PermissionError` and the destination exists (a directory you cannot write), the write falls back to `in_place`.
- **`in_place`** opens the destination with `open(target, "w")` and writes the table. A failure partway through can leave a truncated file. That is the cost of keeping links, owners and special files intact, and it applies only in the `in_place` cases. Correction (2026-12-17, backlog 3): the in-place write opens the resolved target without following a symlink and without creating it, checks that it is the file that was classified (same device and inode), truncates only a regular file, and refuses with `destination changed before writing` otherwise; the in-place fallback of the atomic replace is bound the same way; a symlink present when the command starts is still followed.
- **`refuse`** writes nothing and returns `could not write <path>: <reason>`.
- A `ValueError` from building the staging name (as `out="/"` raised) is caught and reported the same way.

Tests:

- `_destination_mode` on fake `os.stat` results for each row, the other-owner row included;
- `out="/"` and `out=<a directory>` print `could not write ...: Is a directory`;
- `out="/dev/null"` reports no failure;
- a FIFO with a reader thread receives the table and is still a FIFO;
- a 0444 file prints `could not write ...: Permission denied` and its bytes are unchanged (skipped when running as root);
- writing through one of two hard links leaves both names on one inode with the new table;
- a writable file in a 0555 directory receives the table.

### 2.3 New `out` files follow the umask

When the destination does not exist, the staging file is created with `os.open(..., O_CREAT | O_EXCL | O_WRONLY, 0o666)`, so the kernel applies the process umask, and there is no `os.umask` call. An existing destination's mode is still copied onto the staging file before the rename. The automatic spill file keeps exclusive creation with mode 0600, because it sits in the shared temporary directory.

Tests: with the test process's umask set to 0o022, a new `out` file has mode 0o644; with 0o077, it has 0o600. Restore the umask in a `finally`. The spill file is 0600 under both.

### 2.4 `atom_setting` names a missing atom

When the probe object gets no atom, `atom_setting` raises `CmdException(f"no atom with index {index} in {obj}")` instead of `IndexError`, and deletes the probe in its `finally` as now. Test (unit): a stub whose `create` makes an empty object raises that message.

### 2.5 One name check

A private `_check_name(cmd, name)` holds the name pattern check and the existing-non-group check. `validate_name` and `interactions_clear` both call it. The message text does not change. Test (unit): the same bad name, and the same non-group object, give identical messages from `interactions` and `interactions_clear`.

### 2.6 A failed re-run always restores the colours

`_roll_back` restores the shared `hp_*` colours in a `finally`, after the object steps, whether or not an object step raised. If the colour restore raises, its error is added to the message: `; restoring colours failed (<error>)`. When the object steps all succeeded, the colour failure is the error raised, still listing leftover `<prefix>` objects.

Tests (unit): a `set_name` undo step that raises still leaves the colours restored, and the message lists the leftover objects. A `set_color` that raises during restore, after successful object steps, gives a message naming the colour failure.

## Stage 3: Chemistry

### 3.1 A cationic chalcogen five-ring N counts one hydrogen

In `_ring_h_overrides`, the chalcogen branch of a five-membered ring returns `(1 if positive else 0, False)`. `positive` is the existing test: the ring's formal charges sum above 0. An N-protonated thiazolium N then counts one H and is a donor. A neutral thiazole N stays at 0. This changes the interactions spec's ring rule; add the correction there, and a sentence on it to the hydrogen-count paragraph of `criteria.md` (Hydrogen handling).

Tests: a thiazole with ring N formal charge +1 gives that N a count of 1 and `is_donor` true. The same ring with charge 0 gives 0. An N-methylthiazolium, whose N has three heavy neighbours, is unchanged.

### 3.2 Nitro and nitrate O without bond orders

`_on_saturated_n` is also true when the terminal O's N has exactly three covalent heavy neighbours, at least two of which are terminal O (one covalent heavy neighbour each). That covers nitro and nitrate groups in residues without bond orders, where the N's bond-order sum is 3. The existing sum-4 rule stays. An N with one terminal O (N,N-dialkylhydroxylamine) keeps its O-H. An N with two heavy neighbours (nitrite, nitroso) is unchanged.

`_on_saturated_n` also feeds metal typing (`donor_type`, its `anionic` test), so these O atoms now get the `ASPGLU_O` metal type with the note `anionic O target used`. That is the type a nitro O in a residue with bond orders already gets, so the two forms of the same group now agree.

Add the correction to the interactions spec, and to both places in `criteria.md` that state only the sum-4 trigger: the hydrogen-count paragraph under Hydrogen handling and the Asp/Glu O bullet of the metal donor types.

Tests:

- nitrobenzene with all single bonds gives both O a count of 0, and neither is a donor;
- nitrate with all single bonds gives 0 for each O;
- N,N-dimethylhydroxylamine O gives 1;
- methyl nitrite O with one heavy neighbour is unchanged;
- a nitro O with all single bonds next to a Zn gets metal type `ASPGLU_O` with note `anionic O target used`, the same as the bond-order form.

### 3.3 Terminal alkyne C-H gets a virtual hydrogen

`_is_sp_terminal_carbon` covers both kinds of residue. A carbon with one covalent heavy neighbour, which is a C, is a terminal sp carbon when:

- its residue has bond orders, and the bond to that neighbour has order 3; or
- its residue has none, and the bond is at most `_SP_BOND_MAX` long (as now).

The hydrogen count of the bond-order case is already 1 from the valence, so counts do not change. Update the function's docstring.

`virtual_hydrogens` returns one position for a carbon where `_is_sp_terminal_carbon(s, a)` holds and the hydrogen count is 1. The position is on the line from the neighbour through the carbon, 1.06 Å beyond the carbon, using a new constant `_SP_CH_LENGTH = 1.06`. `donor_kind` then reports `virtual`, and the C-H can give `ch_pi` rows. Add the correction to the interactions spec's virtual hydrogen list.

Tests:

- in a terminal alkyne without bond orders (C-C 1.20 Å), and in one with an order-3 bond, the virtual H is 1.06 Å from C and the neighbour-C-H angle is within 0.1° of 180°;
- `donor_kind` is `virtual` in both;
- a benzene ring 3.5 Å along the C-H axis gives one `ch_pi` row;
- a nitrile C, which has no H, gives `[]`;
- an ethyl CH2 bonded to a C by an order-1 bond in a residue with bond orders is not sp.

Add the correction to the interactions spec's virtual hydrogen list and to the **Virtual** bullet under Hydrogen handling in `criteria.md`.

## Stage 4: Test gaps

### 4.1 Adapter and live test gaps

- `test_stage_failure_keeps_old_output` gains a `{"distance": 2}` case, which fails on the second `distance` call, so the staged-delete path runs with one staged object.
- `test_distance_keeps_geometry_after_pseudoatom_rename` also moves the renamed pseudoatom with `cmd.translate([1, 0, 0], <object>, camera=0)`. It then asserts that the distance object's coordinates moved by the same vector at that end. Assumption: with PyMOL's default `dynamic_measures` on, a distance object follows a moved endpoint after `cmd.translate`. Validate it with a probe at the start of that task. If it fails, the task stops and reports to the controller.
  - Correction (2026-12-17): the probe failed. In headless PyMOL 3.2.0 a distance object does not follow a moved endpoint (`translate`, `alter_state` or `load_coords`; `rebuild`, `refresh` and `draw` do not update it), renamed or not. The translate assertion is dropped and the item closes as not testable headless.
- A live pin test in `tests/live/test_live_pymol_api.py` asserts `cmd.get_legal_name("b") == "b_"`, and that a 256-character name of letters comes back 255 characters long.
- `pyproject.toml` `[tool.mypy]` gains `mypy_path = "tests"`, and the `# type: ignore[import-not-found]` on the `support.pymol_script` import in `tests/live/test_live_interactions.py` goes. `uv run mypy tests/live/test_live_interactions.py` is clean.
  - Correction (2026-12-17): the setting is `mypy_path = "src:tests"`; `"tests"` alone left the live-test mypy run unable to resolve `pymol_hyperpowers`.
- `tests/unit/test_interactions_aromatic.py` uses the `m = load_script()` style throughout.

### 4.2 Band edges that detection cannot reach

Some band edges are never tested by detection. The cases are:

- the pi-pi `t_dcc` 6.0 edge, which the `_PI_MAX_DCC` check rejects before the bands are read;
- every `(class, measure, edge)` that a detector test places with `exact=False`, because `acos` cannot produce that angle exactly. The call sites are `tests/unit/test_interactions_polar.py` (`dha` 120), `tests/unit/test_interactions_sigma_pi.py` (`csa` 120), `tests/unit/test_interactions_weak.py` (aromatic H-bond `cha` 120, `ch_pi` `ch_cen` 120, `cf_carbonyl` `f_c_o` 60), and `tests/unit/test_interactions_aromatic.py` (the `_PI_OFF_FLOAT` edges, and the cation-pi `angle` 60 edge in `test_cation_pi_just_past_the_outermost_edges`).

A new parametrized test in `tests/unit/test_interactions_core.py` holds one row per case: class, measure, edge, the grade at the edge, and the grade 1e-6 below it. The grades are literal values copied from `criteria.md`, not read from `CRITERIA`, so the test fails when the bound in `CRITERIA` moves. Each row calls `grade_value(m.CRITERIA[cls][measure], value)` and is named after its class, measure and edge. Moving one bound fails exactly that row. The task lists the rows it found in its report.

### 4.3 The `hsg` fixture failure seen once

Run `uv run pytest -m live tests/live/test_live_interactions.py -q` 30 times as a tracked job, checking each run's exit status.

In every outcome, the `hsg` fixture's probe assertion is changed so that its message carries the probe's full output, so any later failure explains itself. Then:

- **All 30 pass:** the instrumented fixture is the resolution, and the backlog entry closes.
- **A run fails, and the cause is in the live test or fixture code:** debug it under hyperpowers:systematic-debugging, fix it there, and add a test that fails without the fix. The entry closes.
- **A run fails, and the cause is in the classifier script:** fix it in the script under the same rules, with a unit test. The entry closes.
- **A run fails, and the cause lies outside this repository (PyMOL itself, machine load), or cannot be found within the task:** record the failing output and what was ruled out in the task report, keep the instrumented fixture, and close the entry. The skill text gains no note.
- **A fix would need a design decision this spec does not make, or a change in `src/pymol_hyperpowers/`:** the task stops and reports BLOCKED, and the backlog entry stays.

## Stage 5: Text and backlog

- `skills/highlighting-interactions/SKILL.md`:
  - claims survive `.pse` save and load;
  - the clear and re-run ownership rule and its two limits (1.2);
  - copies made with `cmd.create` carry claims;
  - new `out` files follow the umask;
  - the `in_place` and `refuse` destination cases.
- `skills/highlighting-interactions/criteria.md` gets the chemistry corrections from 3.1, 3.2 and 3.3.
- The interactions spec and the first backlog spec get the corrections named in each section above. In the first backlog spec these cover:
  - 3.2: the registry replaced by atom claims;
  - 3.3: the list-based ownership and the record condition;
  - 3.4: the destination modes and the umask;
  - Decision 2's sentence that the record is lost on session load;
  - the out-of-scope line on persisting the record.
- `BACKLOG.md`: every entry is removed, and the file is deleted when empty.

## Decisions

1. **Backbone overrides are atom properties, and drawn objects are listed in PyMOL's session storage.** Both are saved in a `.pse`, and both work when the script is run after the session was loaded. Rejected:
   - a nested subgroup per run holding a hidden pseudoatom ledger object (it changes the object panel, and old flat groups need migration code);
   - a pseudoatom witness object per measurement (many internal objects, and it makes the atomic re-run much harder);
   - keeping the name-and-type ownership rule (it leaves the user-object deletion open).

   Codex proposed the ledger and the witness designs independently, and it converged on atom provenance tags. The list lives in private session storage (`cmd._pymol.session`) because measurement objects and groups accept no properties.
2. **A group whose name has no list entry uses the older name-and-type rule.** Rejected: moving every member of such a group out, which would leave the objects of sessions drawn by an earlier build, or merge-loaded, behind as loose top-level objects.
3. **A claim is written, in one `cmd.alter` per atom, before `cmd.set`, and every needed atom is set to 0 on every run.** Rejected: writing the claim after `cmd.set`, which leaves an atom at 0 with no claim when the write fails; skipping `cmd.set` for an atom that is already claimed, which a leftover claim would turn into a needed atom left unset. A claim whose `cmd.set` failed restores the value the atom already had.
4. **Special, linked and other-owned destinations are written in place, and read-only ones are refused.** Rejected:
   - always replacing (it breaks `/dev/null`, replaces FIFOs, splits hard links and changes owners);
   - always writing in place (it loses the all-or-nothing write for ordinary files).
5. **A new `out` file follows the umask, through a staging file created with mode 0o666.** The spill file stays 0600. Rejected: reading the umask with `os.umask`, which sets it process-wide for a moment.
6. **Colour restore runs in a `finally` of the rollback.** It renames nothing, so it cannot strand an object.
7. **A terminal O counts no H when its N has three heavy neighbours and at least two are terminal O.** Rejected: requiring bond orders, which residues read from PDB files lack.
8. **A cationic chalcogen five-ring N counts one H.**
9. **A terminal sp carbon with one H gets a virtual H on its axis at 1.06 Å.**
10. **Band edges that detection cannot reach are tested at the grading function.**
11. **The one-off live failure is either reproduced and fixed, or the fixture is made to explain itself.**

## Out of scope

- Telling a user-made measurement from the command's own when both carry the same name (1.2).
- Keeping the object list across a merge load of another `.pse`.
- Vinyl and other sp2 terminal carbons in residues without bond orders (first backlog spec, out of scope).
