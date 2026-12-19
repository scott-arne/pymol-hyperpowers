# Styling Skills Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use hyperpowers:subagent-driven-development (recommended) or hyperpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking. A correction added during execution that alters one of the spec's decisions names it: `Correction (<date>), decision <N> (<title>):`.

**Spec:** `docs/hyperpowers/specs/2026-12-17-styling-skills-design.md`

**Goal:** Six PyMOL styling skills (core, complexes, surfaces, transition states, lattices, illustrative) backed by one script, `skills/styling-core/scripts/pymol_styling.py`, that turns a scene into a publication figure and can undo what it did.

**Architecture:** One stdlib-only script registers every command with `cmd.extend`. Pure functions (colours, presets, framing geometry, YRB rules, ramps, lattice codes, label offsets) are unit-tested without PyMOL. A session record in `cmd._pymol.session.hp_styling` plus `p.hp_st_*` atom properties holds what `style_reset` and `style_clear` restore. Every command runs inside a transaction that rolls back on failure. Created objects carry ownership markers and are replaced through temporary and backup names.

**Tech Stack:** Python 3.10 inside PyMOL 3.2 (open source), stdlib only (numpy and PIL inside `style_blur` only), pytest, ruff, mypy strict, APBS and pdb2pqr30 from PyMOL's bundle.

## Global Constraints

- The script targets Python 3.10 (ruff `py310` per-file target) and imports only the standard library and the PyMOL API at module level. numpy and PIL are imported inside `style_blur` only. The script imports with no PyMOL present.
- Every colour the script uses is an `hp_st_` name defined with `set_color` at load (spec, Colours). PyMOL's built-in colour names are never used. Ramps take RGB lists whose components are converted with `float()`: integer components crash PyMOL 3.2.
- Session record: `cmd._pymol.session.hp_styling`, a dict with `"version": 1`. Atom properties: `p.hp_st_color`, `p.hp_st_vdw`, `p.hp_st_ss`, `p.hp_st_reps`, `p.hp_st_owner`.
- Created names are `<target>_<suffix>`, legal per `cmd.get_legal_name`. Temporary names `_hp_st_tmp_<n>_<suffix>`, backup names `_hp_st_bak_<n>_<suffix>`, where `<n>` is 8 random hex digits drawn per replacement until no existing name starts with `_hp_st_tmp_<n>_` or `_hp_st_bak_<n>_`.
- Selections are parenthesized before use. An empty selection raises `CmdException` naming it. Arguments typed in PyMOL arrive as strings and are parsed; a bad value raises `CmdException` naming the argument.
- The camera is not restored (except by `style_blur`). Named colours persist after `style_reset`.
- Docstrings are reStructuredText (`:param:`, `:returns:`, `:raises:`). Code passes `uv run ruff format src tests skills`, `uv run ruff check src tests skills` and `uv run mypy`.
- Commits: imperative subject in the repository's style (`Add ...`, `Check ...`), no `Co-Authored-By` line, nothing implying AI assistance. Before every commit run `git diff --cached | python3 ~/.claude/scripts/realval-scan.py` and expect `hits: 0`.
- Live tests start real headless PyMOL processes and must run outside the Bash sandbox (PyMOL cannot write its files inside it). They use `PYMOL_HP_PYMOL` or the default macOS install, and never fetch from the network.
- Unit tests: `uv run pytest tests/unit/<file> -v`. Live tests: `uv run pytest -m live tests/live/test_live_styling.py -v`.
- **Merge-expected files:** `skills/styling-core/scripts/pymol_styling.py`, `tests/support/styling.py`, `tests/live/test_live_styling.py`

Plan notes, departures from the spec's file list that change no decision:
- The unit-test stand-in for PyMOL is a new `StubCmd` in `tests/support/styling.py`, modelled on the `StubCmd` in `tests/unit/test_interactions_adapter.py`. `tests/support/fake_pymol.py` is the plugin's fake and stays unchanged; the spec's "Changes outside the styling skills" bullet about it is met by `tests/support/styling.py`.
- numpy is already in the mypy `ignore_missing_imports` override, so an inline `# type: ignore[import-not-found]` on it would be an unused ignore under strict mode. `"PIL"` and `"PIL.*"` are added to that override instead of inline ignores.
- All five preset columns of the `style_scene` table are implemented in Task 4, because the table's invariant (every preset writes the same keys) is tested there. Stage 5 writes the illustrative skill, runs its gallery and removes any preset the user rejects.

## Review Focus

1. An object whose name makes a derived name illegal (`1abc-A`, a name with `+` or a space): the command refuses before changing anything, naming the derived name and suggesting `name=`. Test in Task 3.
2. The target object was deleted or renamed by the user after styling: `style_clear` and `style_reset` skip it with a note and still restore everything else. Test in Task 2.
3. A multi-state object (an NMR ensemble): framing and fitting read coordinates of the current state (`cmd.get_state()`), not state 1. Test in Task 5.
4. Arguments typed in PyMOL (`transparency=abc`, `ortho=yes`, `samples=1`): each raises `CmdException` naming the argument and the accepted values, before any change. Tests in Tasks 4, 6 and 7.
5. A target that is not a molecule object (a map, a group, a selection name): commands that need an object raise `CmdException` saying it is not a molecule object. Test in Task 3.

## Grounding

- Script layout, PyMOL import fallback and module docstring: `skills/highlighting-interactions/scripts/pymol_interactions.py:1-31`.
- Argument parsing that raises `CmdException` naming the argument: `skills/highlighting-interactions/scripts/pymol_interactions.py:2601-2619`.
- Session storage of plain data in `cmd._pymol.session`: `skills/highlighting-interactions/scripts/pymol_interactions.py:2732-2785`.
- Name validation with `cmd.get_legal_name`: `skills/highlighting-interactions/scripts/pymol_interactions.py:2799-2853`.
- Ownership check by type and content: `skills/highlighting-interactions/scripts/pymol_interactions.py:2719-2729`.
- Fresh private prefix, rollback steps, staged deletion: `skills/highlighting-interactions/scripts/pymol_interactions.py:3011-3077`.
- Releasing foreign group members before deleting a group: `skills/highlighting-interactions/scripts/pymol_interactions.py:2994-3008` (`_release_foreign_members`).
- Command registration under a PyMOL-import guard: `skills/highlighting-interactions/scripts/pymol_interactions.py:3930-3936`.
- Clear command shape and summary line: `skills/highlighting-interactions/scripts/pymol_interactions.py:3887-3927`.
- Atom labels the interactions table prints: `skills/highlighting-interactions/scripts/pymol_interactions.py:162-165`, `657-660`, `779-783`.
- Loading a script by path in tests: `tests/support/interactions.py:1-30`.
- Recording stub of `cmd` with fault injection and object/group tables: `tests/unit/test_interactions_adapter.py:20-293`.
- Py3.10 compile and import-without-PyMOL tests: `tests/unit/test_interactions_core.py:11-18`, `166-185`.
- Live probe scripts that print JSON after a marker: `tests/support/pymol_script.py:1-79`, `tests/live/test_live_interactions.py:1-131`.
- Per-file ruff target, ignores and mypy file list: `pyproject.toml` (`[tool.ruff.per-file-target-version]`, `[tool.ruff.lint.per-file-ignores]`, `[tool.mypy]`).
- SKILL.md shape (frontmatter description of triggers only, Overview, Workflow, Quick reference and Common mistakes tables): `skills/highlighting-interactions/SKILL.md:1-133`.
- README skill sections: `README.md:48-61`.
- Plugin descriptions: `.claude-plugin/plugin.json`, `.claude-plugin/marketplace.json:11`.
- Version bump config: `vrzn.toml`.
- Error naming of empty selections in commands: `skills/highlighting-interactions/scripts/pymol_interactions.py:2622` (`validate`).

---

## Stage 1: Core and complexes

### Task 1: Script skeleton, colours and palettes

**Risk tier:** standard — new script and test support, plus lint configuration

**Depends on:** none

**Files:**
- Create: `skills/styling-core/scripts/pymol_styling.py`
- Create: `tests/support/styling.py`
- Create: `tests/unit/test_styling_colours.py`
- Modify: `pyproject.toml` (ruff per-file target and ignores, mypy `files`, mypy override)
- Modify: `.gitignore` (add `.hyperpowers/`)

**Interfaces:**
- Produces, in `pymol_styling.py`:
  - `RGB = tuple[float, float, float]`; `Vec = tuple[float, float, float]`; `CmdException` (from `pymol`, or the stand-in class as in the interactions script).
  - `hex_rgb(code: str) -> RGB`: `"#77AADD"` to channels in 0..1.
  - `blend_white(code: str, t: float = 0.5) -> str`: each 0..255 channel `c + (255 - c) * t`, rounded half up, returned as `"#RRGGBB"`.
  - `COLOURS: dict[str, RGB]`: every name of the spec's Colours table except `hp_st_el_<symbol>` (added in Task 14).
  - `PALETTES: dict[str, tuple[str, ...]]`: keys `"light"`, `"muted"`, `"tint"`, `"bright"`, values the colour names (`hp_st_light_1` ...).
  - `ACCENTS: tuple[str, ...]`: `hp_st_accent_1` ... `hp_st_accent_7`.
  - `palette_names(palette: str) -> tuple[str, ...]`: case-insensitive; unknown raises `CmdException("palette must be one of Light, Muted, Tint, Bright")`.
  - `assign_palette(chains: Sequence[str], palette: str) -> tuple[dict[str, str], list[str]]`: chain to colour name in palette order, cycling; the second item lists chains that reuse an earlier chain's colour.
  - `delta_e76(a: RGB, b: RGB) -> float`: sRGB to linear to XYZ (D65) to CIELAB, Euclidean distance.
  - `choose_accent(on_screen: Sequence[RGB], taken: Collection[str]) -> str`: the first accent not in `taken` whose ΔE76 to every `on_screen` colour is at least 25; if none qualifies, the untaken accent with the largest minimum ΔE; if all are taken, `ACCENTS[len(taken) % 7]`.
  - `define_colours(cmd: Any) -> None`: `cmd.set_color(name, [r, g, b])` for every entry of `COLOURS`, components as floats.
  - `parse_flag(value: object, name: str) -> bool`, `parse_number(value: object, name: str, low: float | None = None, high: float | None = None) -> float`, `parse_choice(value: object, name: str, choices: Sequence[str]) -> str`: each raises `CmdException` naming `name` and the accepted values.
- Produces, in `tests/support/styling.py`: `SCRIPT_PATH`, `load_script() -> types.ModuleType` (by path, cached under module name `pymol_styling`).

**Mirror:** `tests/support/interactions.py:1-30` (loader); `skills/highlighting-interactions/scripts/pymol_interactions.py:1-31` (header, import fallback); `tests/unit/test_interactions_core.py:166-185` (py310 tests).

- [ ] **Step 1: Write the failing tests** in `tests/unit/test_styling_colours.py`

```python
import pytest
from support.styling import load_script

def test_tint_values_are_the_okabe_ito_blend():
    m = load_script()
    okabe = ["#56B4E9", "#E69F00", "#CC79A7", "#009E73", "#0072B2", "#D55E00", "#F0E442"]
    assert [m.blend_white(c) for c in okabe] == ["#ABDAF4", "#F3CF80", "#E6BCD3", "#80CFB9", "#80B9D9", "#EAAF80", "#F8F2A1"]
    assert [m.COLOURS[n] for n in m.PALETTES["tint"]] == [m.hex_rgb(c) for c in ["#ABDAF4", "#F3CF80", "#E6BCD3", "#80CFB9", "#80B9D9", "#EAAF80", "#F8F2A1"]]

def test_palette_orders_and_lengths():
    m = load_script()
    assert m.COLOURS[m.PALETTES["light"][0]] == m.hex_rgb("#77AADD")
    assert m.COLOURS[m.PALETTES["muted"][8]] == m.hex_rgb("#882255")
    assert m.COLOURS[m.PALETTES["bright"][7]] == m.hex_rgb("#00CCCC")
    assert [len(m.PALETTES[k]) for k in ("light", "muted", "tint", "bright")] == [8, 9, 7, 8]
    assert m.palette_names("Light") == m.PALETTES["light"]
    with pytest.raises(m.CmdException, match="Light, Muted, Tint, Bright"):
        m.palette_names("pastel")

def test_assign_palette_cycles_and_reports_repeats():
    m = load_script()
    chains = [chr(ord("A") + i) for i in range(9)]
    colours, repeated = m.assign_palette(chains, "light")
    assert colours["A"] == "hp_st_light_1" and colours["I"] == "hp_st_light_1"
    assert repeated == ["I"]

def test_every_colour_name_is_reserved_and_greys_are_exact():
    m = load_script()
    assert all(n.startswith("hp_st_") for n in m.COLOURS)
    assert m.COLOURS["hp_st_gray70"] == (0.70, 0.70, 0.70)
    assert m.COLOURS["hp_st_white"] == (1.0, 1.0, 1.0) and m.COLOURS["hp_st_black"] == (0.0, 0.0, 0.0)
    assert m.COLOURS["hp_st_water"] == m.hex_rgb("#E0301E")
    assert m.COLOURS["hp_st_op_1"] == (0.733, 0.800, 0.933)

def test_delta_e76_reference_values():
    m = load_script()
    assert m.delta_e76((1.0, 1.0, 1.0), (0.0, 0.0, 0.0)) == pytest.approx(100.0, abs=0.01)
    assert m.delta_e76(m.hex_rgb("#E69F00"), (0.95, 0.78, 0.0)) == pytest.approx(20.9, abs=0.1)

def test_accent_choice():
    m = load_script()
    greys = [(0.85, 0.85, 0.85), (0.70, 0.70, 0.70)]
    assert m.choose_accent(greys, ()) == "hp_st_accent_1"
    light = [m.COLOURS[n] for n in m.PALETTES["light"]]
    assert m.choose_accent(light, ()) == "hp_st_accent_2"          # bluish green is 13.0 from Light #44BB99
    yrb_yellow = (0.95, 0.78, 0.0)
    assert m.choose_accent([yrb_yellow, m.hex_rgb("#009E73")], ()) == "hp_st_accent_3"   # orange is 20.9 from YRB yellow
    assert m.choose_accent(greys, {"hp_st_accent_1"}) == "hp_st_accent_2"

def test_define_colours_passes_float_lists():
    m = load_script()
    seen = []
    class C:
        def set_color(self, name, rgb): seen.append((name, rgb))
    m.define_colours(C())
    assert {n for n, _ in seen} == set(m.COLOURS)
    assert all(isinstance(v, float) for _, rgb in seen for v in rgb)

@pytest.mark.parametrize(("value", "expected"), [("0", False), ("1", True), (1, True)])
def test_parse_flag(value, expected):
    assert load_script().parse_flag(value, "ortho") is expected

def test_parse_errors_name_the_argument():
    m = load_script()
    with pytest.raises(m.CmdException, match="ortho"):
        m.parse_flag("yes", "ortho")
    with pytest.raises(m.CmdException, match="samples"):
        m.parse_number("1", "samples", low=2)
    with pytest.raises(m.CmdException, match="mode.*site, overview"):
        m.parse_choice("closeup", "mode", ("site", "overview"))
```

Add `test_script_compiles_under_python_310` and `test_script_imports_under_python_310_without_pymol`, copying the two tests at `tests/unit/test_interactions_core.py:166-185` with `SCRIPT_PATH` from `support.styling` and module name `pymol_styling`.

- [ ] **Step 2: Run to verify they fail**

Run: `uv run pytest tests/unit/test_styling_colours.py -v`
Expected: FAIL (`support.styling` or the script does not exist)

- [ ] **Step 3: Create `tests/support/styling.py`** with `SCRIPT_PATH = <repo>/skills/styling-core/scripts/pymol_styling.py` and `load_script()` as in `tests/support/interactions.py:16-30`.

- [ ] **Step 4: Create the script** with the module docstring (what it is, `run <path>/pymol_styling.py`, Python 3.10, imports without PyMOL), the import fallback, and the Interfaces above. Colour table values come from the spec's Colours, palette and accent tables; `hp_st_gray25` ... `hp_st_gray85` are `(v, v, v)` for v in 0.25, 0.40, 0.55, 0.70, 0.80, 0.85; YRB values from the spec's YRB table; `hp_st_ts_forming` `#0072B2`, `hp_st_ts_breaking` `#D55E00`, `hp_st_iface_asu` `#7FB6DE`, `hp_st_iface_mate` `#E69F00`, `hp_st_asu` `#0072B2`, `hp_st_surface` `#E6E6E6`. Tint colours are computed with `blend_white` from the Okabe-Ito hex values. Commands are registered at the bottom under the same guard as `pymol_interactions.py:3930-3936` (no commands yet).

- [ ] **Step 5: Update `pyproject.toml`**: add `"skills/styling-core/scripts/pymol_styling.py" = "py310"` to `[tool.ruff.per-file-target-version]`; add the same path with `["T201", "PLC0415", "INP001"]` to `[tool.ruff.lint.per-file-ignores]`; append the path to `[tool.mypy] files`; add `"PIL"`, `"PIL.*"` to the existing override's `module` list. Add `.hyperpowers/` to `.gitignore`.

- [ ] **Step 6: Run the tests and checks**

Run: `uv run pytest tests/unit/test_styling_colours.py -v && uv run ruff check skills tests && uv run mypy`
Expected: all PASS, ruff and mypy report no errors

- [ ] **Step 7: Commit**

```bash
git add skills/styling-core/scripts/pymol_styling.py tests/support/styling.py tests/unit/test_styling_colours.py pyproject.toml .gitignore
git diff --cached | python3 ~/.claude/scripts/realval-scan.py
git commit -m "Add the styling script skeleton with colours and palettes"
```

### Task 2: Session record, transactions, reset and clear

**Risk tier:** high — durable-record writer: the session record and atom properties decide what `style_reset` restores in users' sessions

**Depends on:** Task 1

**Files:**
- Modify: `skills/styling-core/scripts/pymol_styling.py`
- Modify: `tests/support/styling.py` (add `StubCmd`, `install_stub`)
- Create: `tests/unit/test_styling_state.py`

**Interfaces:**
- Consumes: `CmdException`, `parse_flag` (Task 1).
- Produces, in the script:
  - `RECORD_ATTR = "hp_styling"`, `RECORD_VERSION = 1`.
  - `read_record(cmd: Any) -> dict[str, Any]`: the record, or a new empty one `{"version": 1, "baseline": {}, "objects": {}, "owned": {}, "preset": None, "accents": {}}`. A record with a higher version raises `CmdException("... update pymol_styling.py")`; a lower one gains the missing keys.
  - `write_record(cmd: Any, record: dict[str, Any]) -> None`.
  - `object_own_setting(cmd: Any, name: str, obj: str) -> object | None`: the object's own value, or `None` when it inherits. Reads `cmd.get_object_settings(obj)` (a list of `[index, type, value]`, or `None`) against `pymol.setting._get_index(name)`.
  - `cell_shown(cmd: Any, obj: str) -> bool`: `12 in cmd.get_vis()[obj][2]`.
  - `class Transaction`: context manager, `Transaction(cmd)`. Methods: `set_global(name: str, value: object) -> None` (records the original in `baseline` only if absent, then `cmd.set`); `set_object(name: str, value: object, obj: str) -> None` (records `object_own_setting` once per object and name in `objects[obj]["settings"]`); `set_atoms(name: str, value: object, selection: str) -> None` (atom-level settings such as `stick_radius` and `sphere_scale` on a selection: first records each atom's own value, once, in the atom property `p.hp_st_s_<name>` as `repr(value)`, or `""` when the atom inherits, read with `atom_own_values`; then `cmd.set(name, value, selection)`); `save_atoms(selection: str) -> None` (alters `p.hp_st_color=color`, `p.hp_st_vdw=vdw`, `p.hp_st_ss=ss`, `p.hp_st_reps=reps` on atoms where `p.hp_st_color` is `None`); `unset_object(name: str, obj: str) -> None` (records the original like `set_object`, then `cmd.unset(name, obj)`); `set_enabled(obj: str, enabled: bool) -> None` (records the original once in `objects[obj]["enabled"]`); `show_cell(obj: str) -> None` (records `cell_shown` once in `objects[obj]["cell"]`); `record_bond(obj: str, id1: int, id2: int, order: int) -> None` (appends to `objects[obj]["bonds"]`); `add_undo(fn: Callable[[], None]) -> None`; `on_commit(fn: Callable[[], None]) -> None` (runs after the outermost transaction exits normally). Transactions nest: a `Transaction` opened while another is active for the same `cmd` joins it, so a command called by another command (`style_ligand` from `style_complex`, `style_surface` from `style_esp`) commits or rolls back with its caller; only the outermost exit writes the record and runs the commit callbacks. On an exception the outermost transaction runs every undo in reverse order (restoring settings, atom-level settings, enabled flags, bonds and the record as they were before, and clearing `p.hp_st_*` values it wrote), then re-raises the original exception.
  - Correction (2026-12-17): `stick_radius` is a bond-level setting in PyMOL 3.2 (checked: `cmd.set("stick_radius", v, sel)` writes a value on each bond, `cmd.get_bond` reads them, and `cmd.unset` on the selection wipes a user's own bond values), so `set_atoms` cannot record or restore it. `Transaction.set_bonds(name: str, value: object, selection: str) -> None` handles bond-level settings: first records, once per bond, each bond's own value from `cmd.get_bond(name, selection)` (`None` when the bond inherits) under `objects[obj]["bond_settings"][name]` as `[ID1, ID2, value]` with atom `ID`s in ascending order (indices are converted to IDs with one `iterate`), then `cmd.set(name, value, selection)`. `restore_object` restores them with `cmd.unset_bond(name, a, b)` for `None` and `cmd.set_bond(name, value, a, b)` otherwise, `a` and `b` selecting the two atoms by `ID` in that object; the undo of a failed transaction does the same. `set_atoms` refuses a name in `BOND_SETTINGS = ("stick_radius", "stick_color", "stick_transparency", "valence", "line_width", "line_color")` with `CmdException` naming `set_bonds`. `test_atom_level_settings_restore_own_and_inherited` uses `sphere_scale` instead of `stick_radius`, and `test_bond_level_settings_restore_own_and_inherited` checks that a user's own bond `stick_radius` on one bond and an inheriting bond both come back after `set_bonds` and `style_reset`. The `StubCmd` gains `bond_settings`, `get_bond`, `set_bond` and `unset_bond`, and `set(name, value, selection)` writes bond values for names in `BOND_SETTINGS`.
  - `atom_own_values(cmd: Any, name: str, selection: str) -> dict[tuple[str, int], object | None]`: each atom's own value of `name`, or `None` when it inherits. One scratch copy of the selection (`cmd.get_unused_name`) gets two different object-level values; atoms whose reading does not change hold their own value. The scratch object is deleted in a `finally`. Generalises `atom_setting` in `pymol_interactions.py:2685-2712` to many atoms with one copy.
  - `restore_object(cmd: Any, record: dict[str, Any], obj: str) -> list[str]`: restores one object's settings (`cmd.unset(name, obj)` where the original was `None`), atom-level settings from `p.hp_st_s_<name>` (`cmd.unset(name, atom)` for `""`, else the recorded value; then clears the property), atom colours, vdw, ss and reps from `p.hp_st_*` (then clears them), enabled flag, cell, removed bonds (`cmd.bond` by `ID` with the recorded order); returns note lines. An object no longer present is skipped with the note `"<obj>: no longer exists, skipped"`.
  - Commands `style_reset(quiet: str = "0") -> None` and `style_clear(obj: str, quiet: str = "0") -> None`: reset restores the baseline globals (colour space via `cmd.space`, background via `cmd.bg_color`, others via `cmd.set`), every object, then deletes owned output (Task 3 fills that in through `delete_owned`), and empties the record; clear restores and deletes for one object and keeps the rest. Both print one summary line unless quiet; on no record they print `"style_reset: nothing recorded"` (or `style_clear`).
- Produces, in `tests/support/styling.py`: `StubCmd` and `install_stub(monkeypatch, stub) -> None` (sets `sys.modules["pymol"]` to a namespace with `cmd=stub`, `CmdException`, and `setting` with `_get_index`).

`StubCmd` behaviour (documented in its docstring): `settings` (global name to value), `object_settings` (object to name to value), `atom_settings` (`(model, index)` to name to value; `set(name, value, selection)` on a selection that is not an object name writes here, `unset` removes, `iterate` exposes `s.<name>` as the atom value, else the object value, else the global), `objects` (name to type string, `"object:molecule"` etc.), `groups` (member to group), `enabled` (set of names), `cell` (set of objects with the cell shown), `colors` (name to RGB), `atoms` (list of dicts with `model`, `index`, `ID`, `elem`, `name`, `resn`, `resi`, `chain`, `segi`, `color`, `vdw`, `ss`, `reps`, `coord`, `p`), `bonds` (set of `(model, ID1, ID2, order)`), `selections` (selection text without outer parentheses to a list of `(model, index)`; an object name selects its atoms; `all` selects every atom; anything else raises `CmdException("Invalid selection")`), `view` (18 floats), `state` (current state), `_pymol.session`. `iterate` and `alter` exec the expression per selected atom with the atom fields, `p` (an `AtomProperties` as in the adapter test) and the `space` dict; `alter` writes changed fields back. `fail` and `fail_after` inject failures as in `tests/unit/test_interactions_adapter.py:33-80`. Every call is appended to `calls`. Unknown method names raise `AttributeError`.

**Mirror:** `tests/unit/test_interactions_adapter.py:20-293` (stub); `skills/highlighting-interactions/scripts/pymol_interactions.py:2732-2785` (session storage), `3024-3065` (rollback reporting).

- [ ] **Step 1: Write the failing tests** in `tests/unit/test_styling_state.py`

```python
def test_baseline_records_first_value_only(monkeypatch):
    m, stub = setup(monkeypatch, settings={"ambient": 0.14})
    with m.Transaction(stub) as tx:
        tx.set_global("ambient", 0.45)
    with m.Transaction(stub) as tx:
        tx.set_global("ambient", 1.0)
    assert m.read_record(stub)["baseline"] == {"ambient": 0.14}
    m.style_reset(quiet="1")
    assert stub.settings["ambient"] == 0.14
    assert m.read_record(stub)["baseline"] == {}

def test_failure_rolls_back_every_category(monkeypatch):
    m, stub = setup(monkeypatch, settings={"ambient": 0.14}, objects={"m": "object:molecule"}, atoms=two_atoms("m"))
    stub.enabled = {"m"}
    with pytest.raises(RuntimeError):
        with m.Transaction(stub) as tx:
            tx.set_global("ambient", 0.45)
            tx.set_object("stick_radius", 0.15, "m")
            tx.save_atoms("m")
            stub.alter("m", "color = 7")
            tx.set_enabled("m", False)
            raise RuntimeError("boom")
    assert stub.settings["ambient"] == 0.14
    assert "stick_radius" not in stub.object_settings.get("m", {})
    assert [a["color"] for a in stub.atoms] == [3, 3]
    assert all(a["p"].hp_st_color is None for a in stub.atoms)
    assert stub.enabled == {"m"}
    assert m.read_record(stub)["baseline"] == {}

def test_clear_restores_one_object_and_keeps_others(monkeypatch):
    m, stub = setup(monkeypatch, objects={"a": "object:molecule", "b": "object:molecule"}, atoms=two_atoms("a") + two_atoms("b"))
    with m.Transaction(stub) as tx:
        tx.set_object("stick_radius", 0.15, "a")
        tx.set_object("stick_radius", 0.15, "b")
        tx.save_atoms("a or b")
        stub.alter("a or b", "reps = 0")
    m.style_clear("a", quiet="1")
    assert [x["reps"] for x in stub.atoms if x["model"] == "a"] == [33, 33]
    assert [x["reps"] for x in stub.atoms if x["model"] == "b"] == [0, 0]
    assert "b" in m.read_record(stub)["objects"]

def test_object_deleted_by_user_is_skipped(monkeypatch, capsys):
    m, stub = setup(monkeypatch, settings={"ambient": 0.14}, objects={"a": "object:molecule"}, atoms=two_atoms("a"))
    with m.Transaction(stub) as tx:
        tx.set_global("ambient", 0.45)
        tx.set_object("stick_radius", 0.15, "a")
    del stub.objects["a"]
    m.style_reset()
    assert "a: no longer exists, skipped" in capsys.readouterr().out
    assert stub.settings["ambient"] == 0.14

def test_removed_bond_and_cell_are_restored(monkeypatch):
    ...  # record_bond("m", 1, 5, 1) after removing it from stub.bonds; show_cell("m"); style_reset; bond back, "m" not in stub.cell

def test_record_version(monkeypatch):
    m, stub = setup(monkeypatch)
    stub._pymol.session.hp_styling = {"version": 2}
    with pytest.raises(m.CmdException, match="update pymol_styling.py"):
        m.read_record(stub)
    stub._pymol.session.hp_styling = {"version": 0, "baseline": {"ambient": 0.1}}
    assert m.read_record(stub)["owned"] == {} and m.read_record(stub)["baseline"] == {"ambient": 0.1}

def test_nested_transaction_rolls_back_with_its_caller(monkeypatch):
    m, stub = setup(monkeypatch, settings={"ambient": 0.14, "direct": 0.45})
    with pytest.raises(RuntimeError):
        with m.Transaction(stub) as outer:
            with m.Transaction(stub) as inner:
                inner.set_global("direct", 0.5)
            outer.set_global("ambient", 0.45)
            raise RuntimeError("boom")
    assert (stub.settings["ambient"], stub.settings["direct"]) == (0.14, 0.45)

def test_commit_callbacks_run_only_after_the_outermost_exit(monkeypatch):
    m, stub = setup(monkeypatch)
    ran = []
    with m.Transaction(stub):
        with m.Transaction(stub) as inner:
            inner.on_commit(lambda: ran.append(1))
        assert ran == []
    assert ran == [1]

def test_atom_level_settings_restore_own_and_inherited(monkeypatch):
    m, stub = setup(monkeypatch, objects={"m": "object:molecule"}, atoms=two_atoms("m"))
    stub.atom_settings = {("m", 1): {"sphere_scale": 0.3}}           # atom 2 inherits
    with m.Transaction(stub) as tx:
        tx.set_atoms("sphere_scale", 0.15, "m")
    m.style_reset(quiet="1")
    assert stub.atom_settings == {("m", 1): {"sphere_scale": 0.3}}

def test_reset_without_record(monkeypatch, capsys):
    m, stub = setup(monkeypatch)
    m.style_reset()
    assert capsys.readouterr().out.strip() == "style_reset: nothing recorded"
```

`setup(monkeypatch, **tables)` builds a `StubCmd` and calls `install_stub`; `two_atoms(obj)` returns two carbon atom dicts with `color` 3, `reps` 33, `vdw` 1.7, `ss` "L". Write `test_removed_bond_and_cell_are_restored` out with those assertions.

- [ ] **Step 2: Run to verify they fail**

Run: `uv run pytest tests/unit/test_styling_state.py -v`
Expected: FAIL (`StubCmd` or `Transaction` missing)

- [ ] **Step 3: Implement `StubCmd` and `install_stub`** in `tests/support/styling.py` as described above.

- [ ] **Step 4: Implement the record, `Transaction`, `restore_object`, `style_reset`, `style_clear`** and register the two commands.

- [ ] **Step 5: Run the tests**

Run: `uv run pytest tests/unit/test_styling_state.py tests/unit/test_styling_colours.py -v`
Expected: PASS

- [ ] **Step 6: Commit**

```bash
git add skills/styling-core/scripts/pymol_styling.py tests/support/styling.py tests/unit/test_styling_state.py
git diff --cached | python3 ~/.claude/scripts/realval-scan.py
git commit -m "Record styling changes in the session and restore them on reset"
```

### Task 3: Owned output, names and replacement

**Risk tier:** high — deletes and renames objects in the user's session; a mistake loses user data

**Depends on:** Task 2

**Files:**
- Modify: `skills/styling-core/scripts/pymol_styling.py`
- Create: `tests/unit/test_styling_names.py`

**Interfaces:**
- Consumes: `Transaction`, `read_record`, `write_record` (Task 2).
- Produces:
  - `require_molecule(cmd: Any, obj: str) -> None`: raises `CmdException("'<obj>' is not a molecule object")` unless `cmd.get_type(obj) == "object:molecule"`.
  - `single_object(cmd: Any, selection: str, argument: str) -> str`: the one object holding the selection's atoms; raises `CmdException` naming `argument` when the selection is empty or spans objects.
  - `derived_name(cmd: Any, target: str, suffix: str, base: str = "") -> str`: `f"{base or target}_{suffix}"`; raises `CmdException("'<name>' is not a legal PyMOL name; pass name=")` unless `cmd.get_legal_name(name) == name`.
  - `owned_marker(cmd: Any, name: str) -> dict[str, Any]`: `{"type": cmd.get_type(name), ...}` plus, by type: molecule `"token"` (`secrets.token_hex(8)`, written as `p.hp_st_owner` on every atom); map, surface, measurement `"extent"` (`cmd.get_extent(name)` rounded to 0.01); selection `"count"` (`cmd.count_atoms(name)`); group and ramp nothing more.
  - `is_owned(cmd: Any, record: dict[str, Any], name: str) -> bool`: the name is in `record["owned"]`, exists, has the recorded type, and its marker matches (all atoms carry the token; extent or count equal).
  - `claim(cmd: Any, record: dict[str, Any], name: str, target: str, command: str) -> None`: raises `CmdException(f"'{name}' exists and was not created by styling; rename it or pass name=")` when `name` exists and `is_owned` is false, and `CmdException(f"'{name}' belongs to styling of {other_target} ({other_command}); pass name=")` when it is owned under a different target or command. A recorded name that no longer exists, or fails the marker check, is dropped from `record["owned"]`.
  - `owned_by(record: dict[str, Any], name: str, target: str, command: str) -> bool`: the owned entry for `name` has this target and command (the caller has already checked `is_owned`).
  - `replace_outputs(tx: Transaction, target: str, command: str, build: Callable[[Callable[[str], str]], Mapping[str, str]]) -> list[str]`: `n = fresh_token(cmd)` first: 8 hex digits from `secrets.token_hex(4)`, re-drawn until no name in `cmd.get_names("all")` starts with `_hp_st_tmp_<n>_` or `_hp_st_bak_<n>_` (as `_fresh_prefix` at `pymol_interactions.py:3011-3021`); every temporary and backup name of this call uses it. `build` receives `temp(suffix) -> str` returning `_hp_st_tmp_<n>_<suffix>` names, creates the new output under them, and returns a mapping of each temporary name to its final name (final names may only be known after building, as for `symexp` mates). `command` is the key that groups one command's outputs for one target (`"style_surface"`, `"style_esp"`, `"style_lattice"`, `"ts_bond:<ID1>-<ID2>"`, `"style_ts"`). Then: `claim(cmd, record, final, target, command)` every final name (a foreign one aborts the whole call); the four steps of the spec's "Owned output and names": rename the previous outputs (owned entries with this `target` and `command` that pass `is_owned`) to `_hp_st_bak_<n>_<suffix>`, rename temporaries to finals and record each in `owned` as `{"target": target, "command": command, "marker": owned_marker(...)}`. The backups are deleted by a `tx.on_commit` callback, so they survive until the whole command, and any command enclosing it, has succeeded. `tx.add_undo` registers the reverse: delete the new finals, rename the backups back, restore the previous `owned` entries. So a failure anywhere later in the transaction (colouring, settings, a nested command) restores the previous output, and a failure inside `replace_outputs` itself deletes its temporaries and re-raises. A failure deleting a backup at commit prints `"styling: left backup objects <names>"`. Returns the final names.
  - Correction (2026-12-17), from Task 2's review: `style_reset` also restores atom records on molecule objects copied from styled ones (`copied_atom_records` in Task 2 skips names in `record["objects"]` and `record["owned"]`). An owned molecule the user renamed becomes the user's object but keeps `p.hp_st_owner` and any copied `p.hp_st_*`, so `copied_atom_records` must also skip every molecule object whose atoms carry `p.hp_st_owner`, whatever its name. Test `test_renamed_owned_output_keeps_user_edits_through_reset`: an output created through `replace_outputs` from a styled source (so it carries copied `p.hp_st_color`), renamed by the user with `set_name`, recoloured, then `style_reset`: its colour stays the user's.
  - `delete_owned(cmd: Any, record: dict[str, Any], target: str | None) -> list[str]`: deletes owned outputs of `target` (all when `None`) that pass `is_owned`; members of an owned group that are not owned move to the top level first (`cmd.group(<group>, <member>, action="remove")` as in `_release_foreign_members`); entries that fail the check are dropped and reported. Called by `style_clear` and `style_reset`.

**Mirror:** `skills/highlighting-interactions/scripts/pymol_interactions.py:2719-2729`, `2799-2853`, `2994-3077`, `3155-3167`.

- [ ] **Step 1: Write the failing tests** in `tests/unit/test_styling_names.py`

```python
def test_illegal_derived_name_is_refused(monkeypatch):
    m, stub = setup(monkeypatch)
    stub.get_legal_name = lambda n: n.replace("+", "_")
    with pytest.raises(m.CmdException, match="'a\\+b_surf' is not a legal PyMOL name; pass name="):
        m.derived_name(stub, "a+b", "surf")
    assert m.derived_name(stub, "a+b", "surf", base="ab") == "ab_surf"

def test_non_molecule_target_is_refused(monkeypatch):
    m, stub = setup(monkeypatch, objects={"mp": "object:map"})
    with pytest.raises(m.CmdException, match="'mp' is not a molecule object"):
        m.require_molecule(stub, "mp")

def test_foreign_object_with_derived_name_is_refused(monkeypatch):
    m, stub = setup(monkeypatch, objects={"m_surf": "object:molecule"}, atoms=two_atoms("m_surf"))
    with pytest.raises(m.CmdException, match="'m_surf' exists and was not created by styling"):
        m.claim(stub, m.read_record(stub), "m_surf", "m", "style_surface")

def test_user_replacement_under_owned_name_is_foreign(monkeypatch):
    m, stub, record = owned_surface(monkeypatch)        # "m_surf" created through replace_outputs
    stub.delete("m_surf"); add_molecule(stub, "m_surf")  # the user's own object, no token
    assert not m.is_owned(stub, m.read_record(stub), "m_surf")
    m.style_reset(quiet="1")
    assert "m_surf" in stub.objects

def test_rerun_replaces_and_leaves_no_temporaries_or_backups(monkeypatch):
    m, stub, _ = owned_surface(monkeypatch)
    rerun_surface(m, stub)
    assert [n for n in stub.objects if n.startswith(("_hp_st_tmp_", "_hp_st_bak_"))] == []
    assert m.is_owned(stub, m.read_record(stub), "m_surf")

def test_failure_during_rename_keeps_previous_output(monkeypatch):
    m, stub, _ = owned_surface(monkeypatch)
    token_before = first_atom(stub, "m_surf")["p"].hp_st_owner
    stub.fail = {"set_name": stub.call_numbers.get("set_name", 0) + 2}   # second rename of the rerun
    with pytest.raises(m.CmdException):
        rerun_surface(m, stub)
    assert first_atom(stub, "m_surf")["p"].hp_st_owner == token_before
    assert [n for n in stub.objects if n.startswith(("_hp_st_tmp_", "_hp_st_bak_"))] == []

def test_clear_moves_foreign_group_members_out(monkeypatch):
    ...  # owned group "m_mates" holding owned "m_m01000000" and the user's "mine"; style_clear("m"): "mine" survives with group "", the rest deleted

def test_pre_existing_private_looking_names_are_never_touched(monkeypatch):
    m, stub, _ = owned_surface(monkeypatch)
    add_molecule(stub, "_hp_st_tmp_00000000_surf"); add_molecule(stub, "_hp_st_bak_00000000_surf")
    tokens = iter(["00000000", "11111111", "a" * 16, "b" * 16])    # fresh_token draws twice, then the owner marker
    monkeypatch.setattr(m.secrets, "token_hex", lambda n: next(tokens))
    rerun_surface(m, stub)
    assert {"_hp_st_tmp_00000000_surf", "_hp_st_bak_00000000_surf"} <= set(stub.objects)

def test_same_base_from_another_target_is_refused(monkeypatch):
    m, stub, _ = owned_surface(monkeypatch)                 # "m_surf" owned by target "m", command "style_surface"
    with pytest.raises(m.CmdException, match="'m_surf' belongs to styling of m"):
        m.claim(stub, m.read_record(stub), "m_surf", "other", "style_surface")
    with pytest.raises(m.CmdException, match="belongs to styling of m"):
        m.claim(stub, m.read_record(stub), "m_surf", "m", "style_esp")

def test_renamed_output_becomes_the_users(monkeypatch):
    ...  # set_name("m_surf", "kept"); style_reset; "kept" still exists; the owned entry is gone
```

The helpers `owned_surface`, `rerun_surface`, `add_molecule`, `first_atom` live in the test module: `owned_surface` runs `replace_outputs(tx, "m", "style_surface", build)` inside a `Transaction` with a `build` that creates a two-atom molecule under `temp("surf")` and returns `{temp("surf"): "m_surf"}`. Write the two `...` tests out with the assertions in their comments, and add:

```python
def test_empty_or_spanning_selection_names_the_argument(monkeypatch):
    m, stub = setup(monkeypatch, objects={"a": "object:molecule", "b": "object:molecule"}, atoms=two_atoms("a") + two_atoms("b"))
    stub.selections["none"] = []
    with pytest.raises(m.CmdException, match="lig"):
        m.single_object(stub, "none", "lig")
    with pytest.raises(m.CmdException, match="lig.*one object"):
        m.single_object(stub, "a or b", "lig")

def test_foreign_final_found_after_build_aborts_and_cleans_up(monkeypatch):
    m, stub, _ = owned_surface(monkeypatch)
    add_molecule(stub, "m_extra")   # the user's
    with pytest.raises(m.CmdException, match="'m_extra' exists"):
        with m.Transaction(stub) as tx:
            m.replace_outputs(tx, "m", "style_surface", lambda temp: {make(stub, temp("surf")): "m_surf", make(stub, temp("extra")): "m_extra"})
    assert m.is_owned(stub, m.read_record(stub), "m_surf")
    assert [n for n in stub.objects if n.startswith(("_hp_st_tmp_", "_hp_st_bak_"))] == []
```

`make(stub, name)` adds a two-atom molecule and returns `name`. Also add:

```python
def test_failure_after_replacement_in_the_same_command_restores_previous_output(monkeypatch):
    m, stub, _ = owned_surface(monkeypatch)
    token_before = first_atom(stub, "m_surf")["p"].hp_st_owner
    with pytest.raises(RuntimeError):
        with m.Transaction(stub) as tx:
            m.replace_outputs(tx, "m", "style_surface", lambda temp: {make(stub, temp("surf")): "m_surf"})
            raise RuntimeError("colouring failed")
    assert first_atom(stub, "m_surf")["p"].hp_st_owner == token_before
    assert [n for n in stub.objects if n.startswith(("_hp_st_tmp_", "_hp_st_bak_"))] == []
```

- [ ] **Step 2: Run to verify they fail**

Run: `uv run pytest tests/unit/test_styling_names.py -v`
Expected: FAIL

- [ ] **Step 3: Implement the Interfaces above** and call `delete_owned` from `style_reset` (all) and `style_clear` (its target).

- [ ] **Step 4: Run the tests**

Run: `uv run pytest tests/unit/test_styling_names.py tests/unit/test_styling_state.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add skills/styling-core/scripts/pymol_styling.py tests/unit/test_styling_names.py
git diff --cached | python3 ~/.claude/scripts/realval-scan.py
git commit -m "Check styling output ownership by marker and replace it through backups"
```

### Task 4: Scene presets, chain palettes and ligand accents

**Risk tier:** standard — new commands over the tested state layer

**Depends on:** Task 3

**Files:**
- Modify: `skills/styling-core/scripts/pymol_styling.py`
- Create: `tests/unit/test_styling_scene.py`

**Interfaces:**
- Consumes: `Transaction`, `define_colours`, `assign_palette`, `choose_accent`, `palette_names`, parse helpers.
- Produces:
  - `PRESETS: dict[str, dict[str, object]]`: the spec's `style_scene` table for `publication`, `goodsell`, `toon`, `rubber`, `xray`, every column with the same 22 keys (all rows except `orthoscopic` and `field_of_view`). `bg_color` is stored under the key `"bg_color"` and applied with `cmd.bg_color`; `space` with `cmd.space`.
  - `preset_settings(preset: str, ortho: bool, fov: float) -> dict[str, object]`: the preset's 22 keys plus `orthoscopic` (1 or 0) and `field_of_view`.
  - Command `style_scene(preset: str = "publication", ortho: str = "0", fov: str = "20", quiet: str = "0") -> None`: defines colours, applies `preset_settings` through `tx.set_global`, stores `record["preset"]`.
  - `note_on_screen(record: dict[str, Any], names: Iterable[str]) -> None`: adds colour names to `record["accents"]["on_screen"]` (no duplicates). Every command that puts colours on screen calls it before any `style_ligand`: `style_chains` (its palette colours), `style_complex` (`hp_st_gray85`, `hp_st_gray70`, `hp_st_water`), `style_surface` (its scheme's colours: the four YRB colours, `hp_st_surface`, or the chain colours). `style_ligand` chooses against `[COLOURS[n] for n in on_screen]`.
  - Command `style_chains(obj: str, palette: str = "Light", quiet: str = "0") -> dict[str, str]`: `require_molecule(obj)` first; per chain of `obj` (`cmd.get_chains`), `tx.save_atoms`, colours carbons (`cmd.color(name, f"({obj}) and chain {c} and elem C")`), cartoon and surface (`tx.set_atoms("cartoon_color", name, chain_sel)`, `tx.set_atoms("surface_color", name, chain_sel)`, atom-level because they apply to one chain); prints `"style_chains: palette repeats for chains I"` when chains repeat; records the colours used with `note_on_screen`.
  - Command `style_ligand(selection: str, accent: str = "", radius: str = "0.22", quiet: str = "0") -> str`: picks `accent` (a name from `ACCENTS`, or `choose_accent` over the on-screen colours, with accents already given to other ligands in `record["accents"]["taken"]`), colours the selection's carbons, sets `stick_radius` on the selection's bonds through `tx.set_bonds("stick_radius", r, selection)` (correction 2026-12-17: bond-level setting, see Task 2), returns the accent name.
  - Correction (2026-12-17), from Task 4's review: the spec gives one accent per ligand, chosen against the colours the styling commands have put on screen, so the accent bookkeeping is kept per owner. `note_on_screen(record: dict[str, Any], names: Iterable[str], owner: str) -> None` stores `record["accents"]["on_screen"]` as `{owner: [names]}` and replaces that owner's earlier list; `style_chains` and `style_complex` pass their object, `style_surface` its surface object's name. `record["accents"]["taken"]` maps a ligand key (the selection's atoms from `cmd.index(selection)`, sorted, as a string) to its accent and the objects its atoms lie in; styling the same atoms again chooses against the other ligands' accents only. `style_clear(obj)` drops the `on_screen` entries owned by `obj` or its outputs and the `taken` entries whose atoms lie in `obj`; `style_reset` empties both. Tests: styling the same ligand twice returns the same accent; `style_chains`, then `style_clear` of that object, then `style_ligand` returns `hp_st_accent_1`; the `protein_with_chains` fixture gives `lig` and `lig2` different atoms.

**Mirror:** `skills/highlighting-interactions/scripts/pymol_interactions.py:2601-2619` (argument parsing).

- [ ] **Step 1: Write the failing tests** in `tests/unit/test_styling_scene.py`

```python
def test_every_preset_writes_the_same_keys():
    m = load_script()
    keys = {frozenset(v) for v in m.PRESETS.values()}
    assert len(keys) == 1 and len(next(iter(keys))) == 22
    assert set(m.PRESETS) == {"publication", "goodsell", "toon", "rubber", "xray"}

def test_spec_values():
    m = load_script()
    p = m.PRESETS
    assert (p["publication"]["ambient"], p["publication"]["direct"], p["publication"]["ray_trace_gain"]) == (0.45, 0.5, 0.06)
    assert (p["goodsell"]["ambient"], p["goodsell"]["reflect"], p["goodsell"]["depth_cue"]) == (1.0, 0, 0)
    assert p["toon"]["ray_trace_mode"] == 3 and p["xray"]["light_count"] == 1 and p["rubber"]["direct"] == 0.2
    assert all(v["bg_color"] == "hp_st_white" and v["ray_trace_color"] == "hp_st_black" for v in p.values())

def test_goodsell_then_publication_equals_publication(monkeypatch):
    m, stub = setup(monkeypatch)
    m.style_scene("publication", quiet="1"); after_one = dict(stub.settings)
    m.style_reset(quiet="1")
    m.style_scene("goodsell", quiet="1"); m.style_scene("publication", quiet="1")
    assert stub.settings == after_one

def test_ortho_and_fov_are_written_every_call(monkeypatch):
    m, stub = setup(monkeypatch)
    m.style_scene(ortho="1", fov="70", quiet="1")
    m.style_scene(quiet="1")
    assert (stub.settings["orthoscopic"], stub.settings["field_of_view"]) == (0, 20.0)

def test_bad_arguments_change_nothing(monkeypatch):
    m, stub = setup(monkeypatch)
    for kwargs, word in (({"preset": "sketch"}, "preset"), ({"ortho": "yes"}, "ortho"), ({"fov": "abc"}, "fov")):
        with pytest.raises(m.CmdException, match=word):
            m.style_scene(**kwargs)
    assert stub.settings == {} and m.read_record(stub)["baseline"] == {}

def test_style_chains_and_ligand_accent(monkeypatch, capsys):
    m, stub = protein_with_chains(monkeypatch, "ABCDEFGHI")   # nine chains plus ligand selection "lig"
    colours = m.style_chains("m")
    assert colours["A"] == "hp_st_light_1" and "repeats for chains I" in capsys.readouterr().out
    assert m.style_ligand("lig") == "hp_st_accent_2"          # Light is on screen
    assert m.style_ligand("lig2") != "hp_st_accent_2"
    with pytest.raises(m.CmdException, match="accent"):
        m.style_ligand("lig", accent="hp_st_light_1")

def test_style_chains_reset_restores_chain_settings(monkeypatch):
    m, stub = protein_with_chains(monkeypatch, "AB")
    before = (dict(stub.atom_settings), [a["color"] for a in stub.atoms])
    m.style_chains("m")
    m.style_reset(quiet="1")
    assert (stub.atom_settings, [a["color"] for a in stub.atoms]) == before

def test_style_chains_refuses_a_map(monkeypatch):
    m, stub = setup(monkeypatch, objects={"mp": "object:map"})
    with pytest.raises(m.CmdException, match="'mp' is not a molecule object"):
        m.style_chains("mp")
```

`protein_with_chains` builds a `StubCmd` molecule `m` with one carbon per chain and two ligand selections. `cmd.get_chains` on the stub returns the sorted distinct chains of the selection.

- [ ] **Step 2: Run to verify they fail**

Run: `uv run pytest tests/unit/test_styling_scene.py -v`
Expected: FAIL

- [ ] **Step 3: Implement** the Interfaces; register `style_scene`, `style_chains`, `style_ligand`. Validate every argument before opening the transaction.

- [ ] **Step 4: Run the tests**

Run: `uv run pytest tests/unit/test_styling_scene.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add skills/styling-core/scripts/pymol_styling.py tests/unit/test_styling_scene.py
git diff --cached | python3 ~/.claude/scripts/realval-scan.py
git commit -m "Add style_scene presets, chain palettes and ligand accents"
```

### Task 5: Framing and projected fit

**Risk tier:** standard — geometry with a live check of its sign conventions in Task 8

**Depends on:** Task 2

**Files:**
- Modify: `skills/styling-core/scripts/pymol_styling.py`
- Create: `tests/unit/test_styling_framing.py`

**Interfaces:**
- Consumes: parse helpers (Task 1). The camera is not recorded, so these commands do not use `Transaction`.
- Produces:
  - `to_camera(view: Sequence[float], point: Vec) -> Vec`: `c_j = Σ_i (p − o)_i · view[3*i + j]` with `o = view[12:15]` (the convention `(coords − origin) @ R`, R read row-major from `view[0:9]`). Larger z is nearer the camera.
  - `camera_to_model(view: Sequence[float], c: Vec) -> Vec`: the inverse.
  - `rotate_xy(points: Sequence[Vec], x_deg: float, y_deg: float) -> list[Vec]`: rotate camera-space points about the camera x axis by `x_deg`, then about y by `y_deg`.
  - `covered_fraction(focus: Sequence[Vec], context: Sequence[Vec], radius: float = 1.5) -> float`: share of focus points with a context point within `radius` in xy and a larger z.
  - `view_score(focus: Sequence[Vec], context: Sequence[Vec]) -> float`: xy bounding-box area of `focus` × (1 − covered)².
  - `best_rotation(focus: Sequence[Vec], context: Sequence[Vec]) -> tuple[float, float, float]`: over x in 0, 15, ..., 345 and y in −30, −15, 0, 15, 30, the `(x_deg, y_deg, covered)` with the highest score; ties keep the first found in that loop order.
  - `fit_distance(half_width: float, half_height: float, depth_front: float, fov_deg: float, aspect: float, margin: float) -> float`: `max(half_height, half_width / aspect) / (1 − margin) / tan(fov/2) + depth_front`.
  - Command `style_frame(focus: str, mode: str = "site", context: str = "", buffer: str = "4", width: str = "900", height: str = "640", quiet: str = "0") -> float`: the spec's five steps. Reads coordinates with `cmd.get_coords(sel, state=cmd.get_state())`. Applies the rotation with `cmd.turn("x", x_deg)` then `cmd.turn("y", y_deg)` after `cmd.orient(focus)`. `context` default: `polymer and name N+CA+C+O and (byres (polymer within 12 of (<focus>))) and not (byres (polymer within 4 of (<focus>)))`. Site mode: fit focus plus `buffer`, front clip 3 Å in front of the focus's nearest atom, rear 12 Å behind its farthest (view[15], view[16] measured from the camera). Overview: `style_fit` on the object holding the focus. Prints `"style_frame: <covered as percent> of the focus covered"`, returns the covered fraction.
  - Command `style_fit(selection: str, width: str = "900", height: str = "640", margin: str = "0.06") -> None`: recentres the origin on the projected box centre (`camera_to_model`), sets view[9:12] to `(0, 0, −fit_distance(...))`, clip planes 5 Å beyond the selection's depth; `aspect = width / height`, `fov = cmd.get("field_of_view")`.
  - Correction (2026-12-17), from Task 5's review: a rod of atoms on one line has zero bounding-box area both face-on and end-on, so `test_end_on_view_loses_to_face_on` uses two parallel lines 1 Å apart in x. `view_score` uses the plain bounding-box area, with no padding: a pad ranks thin edge-on projections above larger compact ones.

**Mirror:** none: no existing camera geometry in the repository.

- [ ] **Step 1: Write the failing tests** in `tests/unit/test_styling_framing.py`

```python
IDENTITY = [1, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0, -50, 0, 0, 0, 40, 60, 0]

def test_camera_round_trip():
    m = load_script()
    view = rotated_view(30, 40)            # helper: IDENTITY turned by 30 deg about x and 40 about y, origin (1, 2, 3)
    p = (4.0, -2.0, 7.5)
    assert m.camera_to_model(view, m.to_camera(view, p)) == pytest.approx(p)

def test_covered_face_on_view_loses_to_uncovered():
    m = load_script()
    focus = [(x, y, 0.0) for x in (-2, 0, 2) for y in (-1, 0, 1)]
    blocker = [(x, y, 5.0) for x, y, _ in focus]
    assert m.covered_fraction(focus, blocker) == 1.0
    assert m.view_score(focus, blocker) < m.view_score(focus, [(x, y, -5.0) for x, y, _ in focus])

def test_end_on_view_loses_to_face_on():
    m = load_script()
    rod = [(x, 0.0, z) for x in (0.0, 1.0) for z in range(-5, 6)]
    assert m.view_score(m.rotate_xy(rod, 90, 0), []) > m.view_score(rod, [])

def test_best_rotation_avoids_a_blocker():
    m = load_script()
    focus = [(x, y, 0.0) for x in (-3, 0, 3) for y in (-1, 1)]
    blocker = [(x, y, 6.0) for x in (-3, 0, 3) for y in (-1, 1)]
    x_deg, y_deg, covered = m.best_rotation(focus, blocker)
    assert covered == 0.0 and (x_deg, y_deg) != (0, 0)

def test_fit_distance_value():
    m = load_script()
    assert m.fit_distance(10, 5, 0, 20, 1.5, 0.06) == pytest.approx(40.22, abs=0.01)
    assert m.fit_distance(10, 5, 3, 20, 1.5, 0.06) == pytest.approx(43.22, abs=0.01)

def test_frame_reads_the_current_state(monkeypatch):
    m, stub = framing_stub(monkeypatch, state=3)
    m.style_frame("lig", quiet="1")
    assert all(kw.get("state") == 3 for name, _, kw in stub.calls if name == "get_coords")

def test_frame_rejects_bad_mode(monkeypatch):
    m, stub = framing_stub(monkeypatch)
    with pytest.raises(m.CmdException, match="mode"):
        m.style_frame("lig", mode="closeup")
```

`framing_stub` gives the stub `get_coords`, `orient`, `turn`, `get_view`, `set_view` and `get_state` backed by `stub.view` and the atom coords; `turn` applies the rotation to `stub.view` the way PyMOL does (the live test in Task 8 confirms the unit convention against PyMOL).

- [ ] **Step 2: Run to verify they fail**

Run: `uv run pytest tests/unit/test_styling_framing.py -v`
Expected: FAIL

- [ ] **Step 3: Implement** the Interfaces and register `style_frame` and `style_fit`.

- [ ] **Step 4: Run the tests**

Run: `uv run pytest tests/unit/test_styling_framing.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add skills/styling-core/scripts/pymol_styling.py tests/unit/test_styling_framing.py
git diff --cached | python3 ~/.claude/scripts/realval-scan.py
git commit -m "Add style_frame and style_fit"
```

### Task 6: Secondary-structure tidy, render and focal blur

**Risk tier:** standard — file output and a time budget, no record changes beyond `ss`

**Depends on:** Task 4, Task 5

**Files:**
- Modify: `skills/styling-core/scripts/pymol_styling.py`
- Create: `tests/unit/test_styling_render.py`

**Interfaces:**
- Consumes: `Transaction.save_atoms`, `fit_distance`, `to_camera` (Tasks 2, 5), `read_record` (`record["preset"]`).
- Produces:
  - `short_segments(residues: Sequence[tuple[str, str]], min_len: int) -> list[str]`: `residues` are `(residue key, ss)` in structural order; returns the keys of every run of `H` or `S` shorter than `min_len`.
  - `residue_runs(cmd: Any, selection: str) -> list[list[tuple[str, str]]]`: one list per model and chain of `(residue key, ss)`, read with one `cmd.iterate` over `(<selection>) and polymer and name CA` in PyMOL's atom order (which handles insertion codes and negative numbers without sorting), consecutive duplicates removed; the residue key is `model/chain/resi`. Algorithm locked after the plan review (was "by `resi` order").
  - Command `style_tidy_ss(selection: str, min_len: str = "4") -> int`: `tx.save_atoms`, sets `ss='L'` on the short runs of each list from `residue_runs`, `cmd.rebuild()`, returns the number of residues changed.
  - `outline_gain(scale: float) -> float`: `min(max(0.013 * scale ** -0.63, 0.03), 0.15)`.
  - `image_scale(distance: float, fov_deg: float, height_px: int) -> float`: `2 · distance · tan(fov/2) / height_px`.
  - `SIZES: dict[str, tuple[float, float | None, str]]`: `acs1` (3.33, None, "in"), `acs2` (7, None, "in"), `acs_toc` (3.25, 1.75, "in"), `nature1` (89, None, "mm"), `nature2` (183, None, "mm"), `cell_ga` (1200, 1200, "px").
  - `render_size(size: str, width: str, height: str, dpi: float, aspect: float) -> tuple[int, int]`: px, `in` or `mm` suffixes; missing height from `aspect` (window width / height); nothing given means `acs1`; values rounded with `round`.
  - Command `style_render(out: str, size: str = "", width: str = "", height: str = "", dpi: str = "300", transparent: str = "0", outline: str = "auto") -> tuple[int, int]`: for the render only sets `ray_opaque_background` (when transparent), `cartoon_sampling` 14, `surface_quality` 1 and `ray_trace_gain` (auto: `outline_gain(image_scale(...))` unless `record["preset"]` is `goodsell` or `toon`; a number in [0, 1]: that gain; anything else raises `CmdException("outline must be auto or a number")`), then `cmd.png(out, width=w, height=h, dpi=dpi, ray=1)`, then restores each value it changed (in a `finally`). Never loads the image.
  - `blur_offsets(samples: int, aperture: float) -> list[tuple[float, float]]`: for i in 0..samples−1, θ = i·π·110/144, r = ½·aperture·√(i/(samples−1)), offset `(r·cos θ, r·sin θ)` in degrees.
  - Command `style_blur(out: str, focus: str = "", aperture: str = "2.5", samples: str = "24", budget: str = "300", preview: str = "0", width: str = "", height: str = "") -> str`: the spec's five steps; frames go to a `tempfile.mkdtemp()` directory deleted in a `finally`; after frame 1, `elapsed × samples > budget` raises `CmdException("style_blur: estimated <n> s exceeds budget=<budget>")`; numpy and PIL imported inside the function; averages with numpy (float32) and saves with PIL; restores `cmd.set_view(original)` and the light (`light` setting) in a `finally`. `samples` must be at least 2.

**Mirror:** none for rendering; error messages follow `pymol_interactions.py:2601-2619`.

- [ ] **Step 1: Write the failing tests** in `tests/unit/test_styling_render.py`

```python
def test_outline_gain_passes_the_measured_points_and_clamps():
    m = load_script()
    assert m.outline_gain(0.03) == pytest.approx(0.1184, abs=1e-4)
    assert m.outline_gain(0.17) == pytest.approx(0.0397, abs=1e-4)
    assert m.outline_gain(0.005) == 0.15 and m.outline_gain(1.0) == 0.03

def test_image_scale():
    assert load_script().image_scale(40.222, 20, 640) == pytest.approx(0.02216, abs=1e-5)

@pytest.mark.parametrize(("args", "expected"), [
    (("", "", "", 300, 1.5), (999, 666)),
    (("acs_toc", "", "", 300, 1.5), (975, 525)),
    (("nature1", "", "", 300, 1.0), (1051, 1051)),
    (("cell_ga", "", "", 300, 1.5), (1200, 1200)),
    (("", "7in", "", 300, 2.0), (2100, 1050)),
    (("", "800", "", 300, 1.5), (800, 533)),
])
def test_render_size(args, expected):
    assert load_script().render_size(*args) == expected

def test_short_segments():
    m = load_script()
    residues = [(str(i), s) for i, s in enumerate("LHHHLSSSSLHHHHHL")]
    assert m.short_segments(residues, 4) == ["1", "2", "3"]

def test_blur_offsets():
    m = load_script()
    offsets = m.blur_offsets(24, 2.5)
    assert len(offsets) == 24 and offsets[0] == (0.0, 0.0)
    assert math.hypot(*offsets[-1]) == pytest.approx(1.25)

def test_render_restores_settings_and_never_loads(monkeypatch, tmp_path):
    m, stub = render_stub(monkeypatch, settings={"ray_trace_gain": 0.06, "cartoon_sampling": -1, "surface_quality": 0})
    m.style_render(str(tmp_path / "f.png"), width="600", height="400")
    assert stub.settings == {"ray_trace_gain": 0.06, "cartoon_sampling": -1, "surface_quality": 0}
    assert any(n == "png" and kw["ray"] == 1 for n, _, kw in stub.calls)
    assert not any(n == "load" for n, _, _ in stub.calls)

def test_numeric_outline_is_used_for_the_render(monkeypatch, tmp_path):
    m, stub = render_stub(monkeypatch, settings={"ray_trace_gain": 0.06, "cartoon_sampling": -1, "surface_quality": 0})
    m.style_render(str(tmp_path / "f.png"), width="600", height="400", outline="0.09")
    assert stub.gain_at_png == [0.09] and stub.settings["ray_trace_gain"] == 0.06
    with pytest.raises(m.CmdException, match="outline must be auto or a number"):
        m.style_render(str(tmp_path / "f.png"), outline="thick")

def test_goodsell_keeps_its_gain_under_auto(monkeypatch, tmp_path):
    ...  # record["preset"] = "goodsell"; the gain seen at png time is 0.1

def test_blur_budget_and_restore(monkeypatch, tmp_path):
    m, stub = render_stub(monkeypatch)
    view = list(stub.view)
    with pytest.raises(m.CmdException, match="exceeds budget=1"):
        m.style_blur(str(tmp_path / "b.png"), budget="1", preview="1")   # stub png sleeps 0.1 s per frame
    assert stub.view == view and list(tmp_path.iterdir()) == []
    with pytest.raises(m.CmdException, match="samples"):
        m.style_blur(str(tmp_path / "b.png"), samples="1")
```

`render_stub` adds `png` (writes a tiny file and appends `ray_trace_gain` at call time to `stub.gain_at_png`), `get_viewport` returning `(900, 600)`, `rebuild`, and `set_view`. Write `test_goodsell_keeps_its_gain_under_auto` out.

- [ ] **Step 2: Run to verify they fail**

Run: `uv run pytest tests/unit/test_styling_render.py -v`
Expected: FAIL

- [ ] **Step 3: Implement** the Interfaces; register `style_tidy_ss`, `style_render`, `style_blur`.

- [ ] **Step 4: Run the tests and mypy**

Run: `uv run pytest tests/unit/test_styling_render.py -v && uv run mypy`
Expected: PASS, mypy clean

- [ ] **Step 5: Commit**

```bash
git add skills/styling-core/scripts/pymol_styling.py tests/unit/test_styling_render.py
git diff --cached | python3 ~/.claude/scripts/realval-scan.py
git commit -m "Add style_tidy_ss, style_render and style_blur"
```

### Task 7: Complexes and grids

**Risk tier:** standard — composes earlier commands

**Depends on:** Task 4, Task 5

**Files:**
- Modify: `skills/styling-core/scripts/pymol_styling.py`
- Create: `tests/unit/test_styling_complex.py`

**Interfaces:**
- Consumes: `style_chains`, `style_ligand` (Task 4), `style_frame` (Task 5), `single_object` (Task 3), `Transaction`.
- Produces:
  - `auto_transparency(covered: float, site_residues: int) -> float`: 0.35 when `covered > 0.30` or `site_residues > 12`, else 0.0.
  - `water_selection(lig: str, site: str) -> str`: `"((resn HOH and name O) within 3.3 of ((<lig>) and elem N+O)) and ((resn HOH and name O) within 3.3 of ((<site>) and elem N+O))"`.
  - Correction (2026-12-17), from Task 7's review: the earlier form `resn HOH and name O and (within 3.3 of ...)` is a malformed selection in PyMOL 3.2 (`within` needs a selection on its left; checked headless), so `water_selection` puts the water selection on the left of each `within`; the geometry rule is unchanged. "Other `resn HOH` hidden" covers every object that holds a ligand or site atom, so a site spanning two objects hides that object's non-bridging waters too.
  - Command `style_complex(lig: str, site: str = "", chains: str = "0", palette: str = "Light", transparency: str = "auto", frame: str = "1", quiet: str = "0") -> dict[str, object]`: the spec's bullets. `site` default `byres (polymer.protein within 4 of (<lig>)) and not (<lig>)`. `<lig>` must lie in one object (`single_object`). `note_on_screen(record, ["hp_st_gray85", "hp_st_gray70", "hp_st_water"], obj)` (owner per Task 4's correction) before `style_ligand`; cartoon `hp_st_gray85` or `style_chains`; pocket carbons `hp_st_gray70`, `tx.set_bonds("stick_radius", 0.15, site)` (correction 2026-12-17: bond-level setting, see Task 2); `style_ligand`; hydrogens `hp_st_white`; waters per `water_selection` as spheres, `tx.set_atoms("sphere_scale", 0.25, waters)`, `hp_st_water`, other `resn HOH` hidden (`tx.save_atoms` first, so reps restore); never hides backbone atoms and never changes hydrogen visibility. `transparency` is `auto` or a number in [0, 1]; auto uses the covered fraction from `style_frame` (frame=0: covered 0.0). Prints the transparency it chose and why. Returns `{"accent", "transparency", "covered", "waters", "site_residues"}`.
  - Command `style_grid(objs: str, chains: str = "0") -> None`: objects space-separated, each checked with `require_molecule` before any change; sets `grid_mode` 1 and `orthoscopic` 1 through `tx.set_global`, applies the same cartoon colours (or `style_chains`) to each, and one shared view.

**Mirror:** none beyond Tasks 4 and 5.

- [ ] **Step 1: Write the failing tests** in `tests/unit/test_styling_complex.py`

```python
@pytest.mark.parametrize(("covered", "residues", "expected"), [(0.30, 12, 0.0), (0.31, 0, 0.35), (0.0, 13, 0.35)])
def test_auto_transparency(covered, residues, expected):
    assert load_script().auto_transparency(covered, residues) == expected

def test_complex_defaults(monkeypatch):
    m, stub = complex_stub(monkeypatch)        # molecule "m": protein residues, ligand resn MK1, two waters (one bridging)
    result = m.style_complex("resn MK1", frame="0", quiet="1")
    assert result["waters"] == 1 and result["transparency"] == 0.0
    assert "byres (polymer.protein within 4 of (resn MK1)) and not (resn MK1)" in queries(stub)
    assert not any(n == "hide" and "name N+C+O" in str(a) for n, a, _ in stub.calls)

def test_transparency_argument(monkeypatch):
    m, stub = complex_stub(monkeypatch)
    with pytest.raises(m.CmdException, match="transparency must be auto or a number"):
        m.style_complex("resn MK1", transparency="abc")
    m.style_complex("resn MK1", frame="0", transparency="0.4", quiet="1")
    assert stub.object_settings["m"]["cartoon_transparency"] == 0.4

def test_ligand_spanning_objects_is_refused(monkeypatch):
    m, stub = complex_stub(monkeypatch, second_ligand_object=True)
    with pytest.raises(m.CmdException, match="lig"):
        m.style_complex("resn MK1")

def test_complex_then_reset_restores_reps_and_colours(monkeypatch):
    m, stub = complex_stub(monkeypatch)
    before = [(a["color"], a["reps"]) for a in stub.atoms]
    m.style_complex("resn MK1", frame="0", quiet="1")
    m.style_reset(quiet="1")
    assert [(a["color"], a["reps"]) for a in stub.atoms] == before
```

`complex_stub` registers the selections the command builds in `stub.selections` and records every selection text in a `queries` list (helper `queries(stub)`).

- [ ] **Step 2: Run to verify they fail**

Run: `uv run pytest tests/unit/test_styling_complex.py -v`
Expected: FAIL

- [ ] **Step 3: Implement** and register `style_complex`, `style_grid`.

- [ ] **Step 4: Run the stage's unit tests**

Run: `uv run pytest tests/unit/test_styling_*.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add skills/styling-core/scripts/pymol_styling.py tests/unit/test_styling_complex.py
git diff --cached | python3 ~/.claude/scripts/realval-scan.py
git commit -m "Add style_complex and style_grid"
```

### Task 8: Stage 1 live tests, fixtures and the core and complexes skills

**Risk tier:** standard — skill text sets behaviour rules for agents; live tests against real PyMOL

**Depends on:** Task 6, Task 7

**Files:**
- Create: `tests/data/1m17.cif.gz`, `tests/data/5t35.cif.gz`
- Create: `tests/live/test_live_styling.py`
- Create: `skills/styling-core/SKILL.md`
- Create: `skills/styling-complexes/SKILL.md`

**Interfaces:**
- Consumes: every command of Tasks 2-7.
- Produces: `tests/live/test_live_styling.py` with a `PRELUDE` (as `tests/live/test_live_interactions.py:20-68`: `cmd.run(SCRIPT)`, command handles from `cmd.keyword`, `emit`) and `probe(tmp_path, body)`, extended by Tasks 12, 16 and 20.

- [ ] **Step 1: Add the fixtures.** Run `curl -fsSL https://files.rcsb.org/download/1M17.cif | gzip -9 > tests/data/1m17.cif.gz` and the same for `5T35` into `tests/data/5t35.cif.gz`. The proxy variables come from the environment; do not prefix them on the command. In the Bash sandbox the command needs `files.rcsb.org` in its allowed domains. Check with `gzip -t tests/data/1m17.cif.gz tests/data/5t35.cif.gz` (no output means valid). PyMOL loads `.cif.gz` directly.

- [ ] **Step 2: Write the live tests** (each loads fixtures from `tests/data/`, no network):

```python
def test_reset_restores_globals_including_space_and_background(tmp_path):
    r = probe(tmp_path, BODY_RESET)   # cmd.space("cmyk"); bg_color grey; record get(...) for every preset key; style_scene goodsell; style_reset
    assert r["after"] == r["before"]

def test_record_survives_pse_round_trip(tmp_path):
    r = probe(tmp_path, BODY_PSE)     # style_scene; save .pse; reinitialize; load .pse; style_reset
    assert r["ambient"] == r["ambient_before"]

def test_interactions_and_styling_clear_in_either_order(tmp_path):
    r = probe(tmp_path, BODY_IX)      # 1HSG prep; interactions then style_complex, clear in both orders, and the reverse
    assert r["scenes"] == [r["original"]] * 4    # per-atom (color, reps, helper) and object list

def test_object_own_setting_and_cell(tmp_path):
    r = probe(tmp_path, BODY_OWN)
    assert r == {"unset": None, "set": 0.15, "cell_before": False, "cell_after": True}

def test_frame_reports_the_covered_fraction_it_leaves(tmp_path):
    r = probe(tmp_path, BODY_FRAME)   # 1HSG: style_frame resn MK1; recompute covered_fraction from cmd.get_view() and coordinates
    assert r["reported"] == pytest.approx(r["recomputed"], abs=1e-6)

def test_render_size_and_overview_loops_stay_coloured(tmp_path):
    r = probe(tmp_path, BODY_RENDER)  # 5T35 overview with style_fit, style_render outline=auto 999 px; count loop pixels darker than 0.2
    assert r["size"] == [999, 666] and r["dark_loop_fraction"] < 0.5

def test_close_range_outlines_stay_visible(tmp_path):
    r = probe(tmp_path, BODY_CLOSE)   # 1HSG style_complex framed on MK1, style_render outline=auto 999 px; fraction of ligand-edge pixels darker than 0.2
    assert r["gain"] == pytest.approx(0.12, abs=0.02) and r["dark_edge_fraction"] > 0.3

def test_blur_writes_restores_and_stops_early(tmp_path):
    r = probe(tmp_path, BODY_BLUR, timeout=300)
    assert r["written"] and r["view_restored"] and "exceeds budget" in r["budget_error"]

def test_reps_colours_enabled_restored(tmp_path):
    r = probe(tmp_path, BODY_RESTORE) # style_complex on 1M17 (resn AQ4); style_clear 1m17; compare per-atom color, reps, vdw, ss and enabled objects
    assert r["after"] == r["before"]
```

Write each `BODY_*` probe script as `tests/live/test_live_interactions.py` does: load, act, `emit({...})`. The loop-pixel check reads the PNG with PyMOL's bundled numpy and PIL inside the probe, over pixels whose colour in a flat-shaded reference render (outline 0) is the cartoon colour.

  - Correction (2026-12-17), decision 8 (Outline thickness follows the scale), from Task 8's live tests: the gain law alone left 75% of loop pixels dark in the 5T35 overview at 999 px at every gain, because a 0.2 Å loop is about 2 px wide there. `loop_radius(scale: float, current: float) -> float` in `pymol_styling.py` returns `max(current, min(1.6 * scale, 0.5))`; `style_render` adds `cartoon_loop_radius` to its render-only overrides with that value (current = the global value before the render, scale = the same `image_scale` the gain uses), for every preset and any `outline`, restored after the render like `cartoon_sampling`. Unit tests in `tests/unit/test_styling_render.py`: `test_loop_radius_floor_and_cap` (`loop_radius(0.03, 0.2) == 0.2`, `loop_radius(0.213, 0.2) == pytest.approx(0.3408)`, `loop_radius(1.0, 0.2) == 0.5`, `loop_radius(0.213, 0.6) == 0.6`) and `test_render_restores_loop_radius` (the global `cartoon_loop_radius` is back to its earlier value after `style_render`, also when `cmd.png` raises). The overview live test keeps `dark_loop_fraction < 0.5`. The close-range gain assertion is 0.12 ± 0.02 (the spec's formula gives 0.119 at the 1HSG site framing, 0.0296 Å/px; the earlier 0.15 was an arithmetic slip).

- [ ] **Step 3: Run the live tests**

Run (outside the Bash sandbox): `uv run pytest -m live tests/live/test_live_styling.py -v`
Expected: PASS. A failure of `test_frame_reports_the_covered_fraction_it_leaves` means the rotation or projection convention is wrong; fix `to_camera` or the turn order and rerun the unit tests.

- [ ] **Step 4: Write `skills/styling-core/SKILL.md`** (use hyperpowers:writing-skills). Frontmatter: `name: styling-core`, a description giving triggers only (publication figures, figure styling, rendering, ray tracing, outlines, palettes, framing, focal blur in PyMOL). Sections: Overview (the script, how to load it with `run <skill dir>/scripts/pymol_styling.py`, that loading again keeps the record); Rules every styling skill states (build the scene with `using-pymol` first; preview with a ray-traced screenshot of about 600 px because OpenGL never shows outlines; a user request overrides any default); Workflow (`style_scene`, palettes, `style_frame`/`style_fit`, `style_render`, `style_reset`/`style_clear`); What reset restores and what it does not (the camera: store `view 1, store` first; named colours persist); Palettes table (Light default, Tint and Light colour-blind safe, Bright not); Focal blur (offer it, ask before using it, budget); Quick reference table of every core command with defaults; Common mistakes table, including: an OpenGL screenshot to judge outlines; `zoom` leaving empty borders (use `style_fit`); a fixed `ray_trace_gain` at overview zoom blackening loops; `cartoon_transparency` removing the outlines of opaque sticks; colour names like `blue` changed by startup scripts; `delete` instead of `style_clear`.

- [ ] **Step 5: Write `skills/styling-complexes/SKILL.md`** (hyperpowers:writing-skills). Description triggers: protein-ligand complex figures, binding-site figures, pocket views, aligned complexes. Sections: prerequisite (`using-pymol` scene and `styling-core`, loading the script from `../styling-core/scripts/`); Workflow (`style_complex`, then `interactions` as needed, `style_render`); Rules (one accent per ligand, no red/green pair; transparency costs the stick outlines, say so when used; grade bridging waters with `interactions ... classes=default+water_bridge`; `style_grid` and `ortho=1` for series); Quick reference; Common mistakes (hiding `name C+N+O` by hand; transparency without mentioning the outline cost; comparing a series with different ranges or views).

- [ ] **Step 6: Run the whole suite and checks**

Run: `uv run pytest && uv run ruff format --check src tests skills && uv run ruff check src tests skills && uv run mypy`
Expected: PASS, all clean

- [ ] **Step 7: Commit**

```bash
git add tests/data/1m17.cif.gz tests/data/5t35.cif.gz tests/live/test_live_styling.py skills/styling-core/SKILL.md skills/styling-complexes/SKILL.md
git diff --cached | python3 ~/.claude/scripts/realval-scan.py
git commit -m "Add the styling-core and styling-complexes skills with live tests"
```

### Task 9: Stage 1 verification and gallery approval

**Risk tier:** high — a durable write outside the repository: it edits the user's `~/.pymolrc`, only after the user confirms

**Depends on:** Task 8

**Files:**
- Modify (outside the repository, after confirmation): `~/.pymolrc`

- [ ] **Step 1: Full checks.** Run `uv run pytest`, `uv run pytest -m live` (outside the sandbox), `uv run ruff check src tests skills`, `uv run mypy`. Expected: all pass.

- [ ] **Step 2: Render the gallery** in a headless PyMOL (`pymol -cqk`) from a scratch script under `.hyperpowers/` (not committed), before and after for: 1HSG `style_complex` (buried, expect transparency 0.35), 1M17 `style_complex` (open cleft), 5T35 `style_chains` with each of Light, Muted, Tint, Bright, 5T35 overview with `outline=auto` beside a fixed `ray_trace_gain 0.12`, and one `style_blur` frame set. Put the PNGs and one HTML page in the brainstorming companion's content directory (start the companion with the brainstorming skill's `scripts/start-server.sh` if it is not running) and give the user the URL.

- [ ] **Step 3: Wait for the user's gallery approval.** Changes the user asks for become fix tasks before Stage 2 starts.

  - Correction (2026-12-18), decision 2 (State model: one baseline for global settings, records per object, an owned-object list), from the stage 1 gallery. The user approved the look and asked for three fixes before Stage 2, made by one implementer in a lane worktree with the usual review and Codex gate (this task's tier, high):
    1. Reinitialize. `reinitialize` deletes the `hp_st_` colours and leaves `cmd._pymol.session.hp_styling` in place. `ensure_session(cmd) -> bool` in `pymol_styling.py` returns `True` after it finds any `hp_st_` colour missing (`cmd.get_color_index(name) == -1`), defines the colours again (`define_colours`) and replaces the record with a fresh empty version-1 record; otherwise it changes nothing and returns `False`. Every registered command calls it first. Unit tests: `test_reinitialize_starts_a_fresh_record` (the stub gains `reinitialize()`, which drops objects and `set_color` names but keeps `session`; after `style_ligand`, `reinitialize`, a new object and `style_ligand` again, the accent is `hp_st_accent_1` and the record lists only the new object) and `test_present_colours_keep_the_record`. Live test `test_reinitialize_then_style_again` on 1HSG: `style_ligand`, `cmd.reinitialize()`, load again, `style_ligand` returns `hp_st_accent_1` with no error, and `test_record_survives_pse_round_trip` still passes.
    2. Coverage-only transparency. `auto_transparency(covered: float) -> float` returns 0.35 when `covered > AUTO_COVERED_LIMIT` (0.30), else 0.0; `AUTO_RESIDUE_LIMIT` and the residue argument go. The reason line reads `<n>% of the ligand covered (above the 30% coverage limit)` or `(within the 30% coverage limit)`; the site residue count stays in the returned dict. Unit tests replace the four-case reason test with above/within cases, plus `covered == 0.30` giving 0.0. styling-complexes SKILL.md drops the residue trigger.
    3. Front clip. In `style_frame` `mode=site` the front clip plane goes 1 Å in front of the nearest atom of any enabled object whose camera-space position lies in front of the camera and projects inside the image (at the `width` and `height` given), floored at 0.1; the rear plane stays `SITE_REAR_CLIP` (12 Å) behind the focus. The covered fraction counts the same atoms the clip keeps. Unit test `test_site_front_clip_keeps_every_atom_in_frame` (an atom in front of the focus and inside the frame ends up behind the front plane; an atom outside the frame does not move the plane). Live test on 1HSG after `style_complex`: no enabled atom that projects inside the 999 x 666 frame lies in front of the front clip plane, recomputed from `cmd.get_view()`, and in the 999 x 666 render fewer than 0.1% of pixels have a 7 x 7 neighbourhood entirely darker than 0.1 (the black patches).
    4. Fog (added 2026-12-18 after the first fix run: the deeper slab put the 1HSG ligand in the fog, dark ligand-edge share 0.63 to 0.17). `style_frame` `mode=site` sets `fog_start` through the transaction's `set_global` (so `style_reset` restores it) to `clamp((d_focus_far + 1 - front) / (back - front), 0, 1)`, where `front` and `back` are the clip distances it set and `d_focus_far` is the camera distance of the farthest focus atom. `mode=overview` and `style_fit` leave `fog_start` alone. Unit test `test_site_fog_starts_behind_the_focus` (the value from a stub view, and `style_reset` restores the earlier `fog_start`). `test_close_range_outlines_stay_visible` keeps `dark_edge_fraction > 0.3`.
    5. Transparency coverage (added 2026-12-18). `style_complex` decides `transparency=auto` from `ligand_coverage(cmd, ligand: str) -> float`: the share of ligand atoms with an atom of `(byobj (<ligand>)) and polymer.protein and name N+CA+C+O` (pocket included) within 1.5 Å on screen and nearer the camera, counting only backbone atoms the view keeps (in the image, between the clip planes), with the same projection helpers as `style_frame`. The returned dict's `covered` and the reason line report this value; `style_frame`'s own covered fraction and its search context are unchanged. Unit test `test_transparency_counts_pocket_backbone` (a pocket backbone atom over the ligand gives 0.35 where the framing context alone gives 0). Live: the 1HSG `style_complex` test asserts `transparency == 0.35`, and the 1M17 test (`test_reps_colours_enabled_restored` setup or a new one) asserts 0.0.
    6. Superseding items 3 and 4 (2026-12-18, after the second fix run: the item 3 plane kept foreground 16 to 33 Å in front of 1M17's ligand, so the view hid most of it and `ligand_coverage` read 0.767). `style_frame` `mode=site` goes back to the front plane `SITE_FRONT_CLIP` = 3.0 Å in front of the focus (the code at 1c6f85b) and no longer sets `fog_start`; the `shown=` argument of `_place_camera`, `SITE_FOG_GAP` and the fog tests go, and so does any helper only they used. Every `style_scene` preset writes `ray_interior_color` `hp_st_gray70` (the preset-keys invariant test covers it; `style_reset` restores it like every preset key). `ligand_coverage` (item 5) stays and counts backbone between the 3 Å front plane and the rear plane. Tests: the item 3 unit test is replaced by `test_site_front_clip_is_three_angstroms_before_the_focus`; the live front-clip test becomes `test_close_render_has_no_black_cut_faces` (1HSG after `style_complex` at transparency 0, 999 x 666: fewer than 0.1% of pixels with a 7 x 7 neighbourhood entirely darker than 0.1); the 1HSG test asserts `transparency == 0.35` and a 1M17 `style_complex` test asserts `transparency == 0.0`; `test_close_range_outlines_stay_visible` keeps `dark_edge_fraction > 0.3`. The skills drop the fog and keep-every-atom wording.
    After the fixes, the controller re-renders 1HSG and 1M17 for the user before Step 4.

- [ ] **Step 4: Confirm and edit `~/.pymolrc`.** Ask the user to confirm. Copy the file to `~/.pymolrc.bak-<date>` first. Remove exactly two lines: the one that loads `pretty.py` and the one that is `setPretty`; refuse and ask the user if either is not found exactly once. Show the user `diff ~/.pymolrc.bak-<date> ~/.pymolrc` (two deleted lines) and the restore command `cp ~/.pymolrc.bak-<date> ~/.pymolrc`.

## Stage 2: Surfaces

### Task 10: YRB and `style_surface`

**Risk tier:** standard — new command creating owned objects through Task 3's machinery

**Depends on:** Task 9

**Files:**
- Modify: `skills/styling-core/scripts/pymol_styling.py`
- Create: `tests/unit/test_styling_surfaces.py`

**Interfaces:**
- Consumes: `require_molecule`, `derived_name`, `claim`, `replace_outputs`, `Transaction`, `style_ligand`, `style_chains` colours.
- Produces:
  - `yrb_class(resn: str, name: str, elem: str, bonded: Collection[str]) -> str`: in order: `"r"` for ASP OD1/OD2 and GLU OE1/OE2; `"b"` for LYS NZ and ARG NE/NH1/NH2; `"y"` for carbon with no N or O in `bonded`; else `"w"`.
  - Command `style_surface(obj: str, scheme: str = "yrb", carve: str = "", cutoff: str = "7", ao: str = "10", transparency: str = "0", cavities: str = "0", ligand: str = "", name: str = "") -> str`: builds `<base>_surf` with `replace_outputs(tx, obj, "style_surface", build)` from `cmd.create(temp("surf"), "(<obj>) and polymer and not hydro")`, shows only the surface; `carve` makes the named selection `temp("carve")` mapped to `<base>_carve` (owned) and sets `surface_carve_selection` to the final name `<base>_carve` (it resolves once the renames finish) and `surface_carve_cutoff` on the copy; `two_sided_lighting` 1; `ao` > 0 sets `ambient_occlusion_mode` 1 and `ambient_occlusion_scale`, 0 sets mode 0; `transparency` in [0, 1] sets surface `transparency` on the copy; `cavities=1` sets `surface_cavity_mode` 1; schemes `yrb` (colour atoms of the copy by `yrb_class`, reading bonded elements with `cmd.iterate` over neighbours), `plain` (`hp_st_surface`), `chains` (the chain palette of the source object's chains); `note_on_screen` with the scheme's colours and the surface object's name as owner (Task 4's correction); `ligand=<sel>` then runs `style_ligand(sel)`, which joins this command's transaction. Returns the surface object name. Global settings go through `tx.set_global`, object settings through `tx.set_object`.

**Mirror:** Task 3's `replace_outputs` contract.

- [ ] **Step 1: Write the failing tests**

```python
@pytest.mark.parametrize(("resn", "name", "elem", "bonded", "expected"), [
    ("ARG", "CB", "C", ("C", "C"), "y"),
    ("ARG", "NH1", "N", ("C",), "b"),
    ("ALA", "O", "O", ("C",), "w"),
    ("HIS", "CB", "C", ("C", "C"), "y"),
    ("HIS", "ND1", "N", ("C", "C"), "w"),
    ("GLU", "OE2", "O", ("C",), "r"),
    ("SER", "CB", "C", ("C", "O"), "w"),
])
def test_yrb_class(resn, name, elem, bonded, expected):
    assert load_script().yrb_class(resn, name, elem, bonded) == expected

def test_surface_on_a_heavy_atom_copy_with_named_carve(monkeypatch):
    m, stub = surface_stub(monkeypatch)            # molecule "m" with a ligand "lig"
    assert m.style_surface("m", carve="lig") == "m_surf"
    assert stub.objects["m_carve"] == "selection"
    assert stub.object_settings["m_surf"]["surface_carve_selection"] == "m_carve"
    assert stub.object_settings["m_surf"]["two_sided_lighting"] == 1

def test_ligand_is_recoloured_only_when_given(monkeypatch):
    m, stub = surface_stub(monkeypatch)
    m.style_surface("m", carve="lig")
    assert not any(n == "color" and "lig" in str(a) for n, a, _ in stub.calls)
    m.style_surface("m", carve="lig", ligand="lig")
    assert any(n == "color" and "lig" in str(a) for n, a, _ in stub.calls)

def test_ligand_accent_avoids_yrb_yellow(monkeypatch):
    m, stub = surface_stub(monkeypatch)
    m.style_ligand("lig", accent="hp_st_accent_1")          # bluish green already given to another ligand
    m.style_surface("m", carve="lig", ligand="lig2")
    assert m.read_record(stub)["accents"]["taken"][-1] == "hp_st_accent_4"   # orange is 20.9 from YRB yellow, blue 9.7 from YRB blue

def test_ao_and_bad_scheme(monkeypatch):
    m, stub = surface_stub(monkeypatch)
    m.style_surface("m", ao="0")
    assert stub.settings["ambient_occlusion_mode"] == 0
    with pytest.raises(m.CmdException, match="scheme"):
        m.style_surface("m", scheme="rainbow")

def test_surface_reset_removes_copy_and_selection(monkeypatch):
    m, stub = surface_stub(monkeypatch)
    m.style_surface("m", carve="lig")
    m.style_reset(quiet="1")
    assert "m_surf" not in stub.objects and "m_carve" not in stub.objects
```

- [ ] **Step 2: Run to verify they fail**

Run: `uv run pytest tests/unit/test_styling_surfaces.py -v`
Expected: FAIL

- [ ] **Step 3: Implement** and register `style_surface`.

- [ ] **Step 4: Run the tests**

Run: `uv run pytest tests/unit/test_styling_surfaces.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add skills/styling-core/scripts/pymol_styling.py tests/unit/test_styling_surfaces.py
git diff --cached | python3 ~/.claude/scripts/realval-scan.py
git commit -m "Add style_surface with YRB colouring and carved surfaces"
```

### Task 11: Electrostatics with `style_esp`

**Risk tier:** standard — runs external executables with a timeout and cleans up after failure

**Depends on:** Task 10

**Files:**
- Modify: `skills/styling-core/scripts/pymol_styling.py`
- Modify: `tests/unit/test_styling_surfaces.py`

**Interfaces:**
- Consumes: `style_surface` (Task 10, scheme `plain` when `<base>_surf` is missing), `claim`, `is_owned`, `owned_by`, `replace_outputs`, `Transaction`. The test helper `surface_stub` gains `maps=` (extra map objects), `foreign_surf=` (a user molecule named `m_surf`) and `second_molecule=` (a second molecule object with its own atoms).
- Produces:
  - `esp_ramp(kind: str, value_range: float) -> tuple[list[float], list[list[float]]]`: `rwb` levels `[-r, 0.0, r]`, colours `#B2182B`, `[1.0, 1.0, 1.0]`, `#2166AB`; `rainbow` levels `[-r, -r/2, 0.0, r/2, r]`, colours (0.85, 0, 0), (1.0, 0.85, 0), (0.1, 0.75, 0.2), (0, 0.7, 0.9), (0, 0.15, 0.85). Every component a Python `float`. `value_range <= 0` raises `CmdException` naming `range`.
  - `find_tool(name: str) -> str | None`: the executable next to `sys.executable`, else `shutil.which(name)`.
  - `run_apbs(cmd: Any, obj: str, workdir: Path, timeout: float = 300) -> Path`: saves `(<obj>) and polymer and not hydro` as PDB, runs `pdb2pqr30 --ff=AMBER --apbs-input <in>.in --keep-chain <pdb> <pqr>` then `apbs <in>.in` with `subprocess.run(..., timeout=remaining, capture_output=True)`; returns the `.dx` path. A missing tool raises `CmdException("style_esp: <tool> not found")`; a non-zero exit or timeout raises `CmdException` ending with the last 20 lines of the tool's output.
  - Command `style_esp(obj: str, source: str = "apbs", map: str = "", range: str = "5", ramp: str = "rwb", density: str = "", iso: str = "0.002", name: str = "") -> dict[str, object]`: per the spec's `style_esp` bullets. `source=apbs` loads the `.dx` as owned `<base>_esp_map`; `source=map` and `density=` maps are borrowed (only read: never renamed, recoloured or deleted, never added to `owned`). All outputs go through one `replace_outputs(tx, obj, "style_esp", build)`: the map under `temp("esp_map")`, the ramp under `temp("esp_ramp")` (`cmd.ramp_new(temp_ramp, map, levels, colours)` with `esp_ramp` output, `map` being the temporary map name or the borrowed map), the isosurface under `temp("esp_iso")`. `surface_color` is set to the final ramp name after `replace_outputs` returns, because it names the ramp. Checked in PyMOL 3.2: a ramp keeps colouring a surface after both it and its map are renamed with `set_name`. The coloured surface is `<base>_surf` (reused only when `is_owned` and `owned_by(record, surf, obj, "style_surface")`; another target's or command's owned surface is refused as in `claim`; created via `style_surface(obj, scheme="plain", name=name)` when missing, which joins this command's transaction, so a later failure in APBS or the ramp also removes a surface this call created; refused when foreign), or with `density=`, the owned isosurface `<base>_esp_iso` (`cmd.isosurface(temp, density, iso)`). Sets `surface_color` to the ramp and `surface_ramp_above_mode` 1 on the coloured surface. Prints `"style_esp: range ±<r> <units>"` (units `kT/e` for apbs, `au` for maps). On failure nothing it created remains (the transaction and `replace_outputs` roll back; the temporary directory is removed in a `finally`). Returns `{"surface", "map", "ramp", "range"}`.

- [ ] **Step 1: Write the failing tests** (append to `tests/unit/test_styling_surfaces.py`)

```python
def test_ramps_are_float_lists_and_symmetric():
    m = load_script()
    levels, colours = m.esp_ramp("rwb", 5)
    assert levels == [-5.0, 0.0, 5.0] and colours[1] == [1.0, 1.0, 1.0]
    levels, colours = m.esp_ramp("rainbow", 0.05)
    assert levels == pytest.approx([-0.05, -0.025, 0.0, 0.025, 0.05])
    assert colours[2] == [0.1, 0.75, 0.2]
    assert all(type(c) is float for rgb in colours for c in rgb)
    with pytest.raises(m.CmdException, match="range"):
        m.esp_ramp("rwb", 0)

def test_borrowed_maps_are_untouched_through_rerun_and_reset(monkeypatch):
    m, stub = surface_stub(monkeypatch, maps={"pot": "object:map", "dens": "object:map"})
    m.style_esp("m", source="map", map="pot", density="dens", range="0.05")
    m.style_esp("m", source="map", map="pot", density="dens", range="0.05")
    m.style_reset(quiet="1")
    assert {"pot", "dens"} <= set(stub.objects)
    assert not any(n in ("delete", "set_name") and a and a[0] in ("pot", "dens") for n, a, _ in stub.calls)

def test_esp_creates_the_surface_when_missing_and_refuses_a_foreign_one(monkeypatch):
    m, stub = surface_stub(monkeypatch, maps={"pot": "object:map"})
    assert m.style_esp("m", source="map", map="pot")["surface"] == "m_surf"
    m2, stub2 = surface_stub(monkeypatch, maps={"pot": "object:map"}, foreign_surf=True)
    with pytest.raises(m2.CmdException, match="'m_surf' exists and was not created by styling"):
        m2.style_esp("m", source="map", map="pot")

def test_esp_refuses_another_targets_surface_under_the_same_base(monkeypatch):
    m, stub = surface_stub(monkeypatch, maps={"pot": "object:map"}, second_molecule="n")
    m.style_surface("n", name="shared")
    with pytest.raises(m.CmdException, match="'shared_surf' belongs to styling of n"):
        m.style_esp("m", source="map", map="pot", name="shared")

def test_apbs_failure_reports_tail_and_leaves_nothing(monkeypatch, tmp_path):
    m, stub = surface_stub(monkeypatch)
    monkeypatch.setattr(m, "find_tool", lambda n: "/bin/false" if n == "apbs" else "/usr/bin/true")
    before = set(stub.objects)
    with pytest.raises(m.CmdException, match="apbs"):
        m.style_esp("m")
    assert set(stub.objects) == before          # "m_surf" did not exist, so the surface made on the way is gone too
    assert m.read_record(stub)["owned"] == {}

def test_missing_tool(monkeypatch):
    m, stub = surface_stub(monkeypatch)
    monkeypatch.setattr(m, "find_tool", lambda n: None)
    with pytest.raises(m.CmdException, match="pdb2pqr30 not found"):
        m.style_esp("m")
```

- [ ] **Step 2: Run to verify they fail**

Run: `uv run pytest tests/unit/test_styling_surfaces.py -v`
Expected: FAIL on the new tests

- [ ] **Step 3: Implement** and register `style_esp`.

- [ ] **Step 4: Run the tests**

Run: `uv run pytest tests/unit/test_styling_surfaces.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add skills/styling-core/scripts/pymol_styling.py tests/unit/test_styling_surfaces.py
git diff --cached | python3 ~/.claude/scripts/realval-scan.py
git commit -m "Add style_esp with APBS, borrowed maps and float ramps"
```

### Task 12: Stage 2 live tests and the surfaces skill

**Risk tier:** standard — skill text and live tests

**Depends on:** Task 11

**Files:**
- Modify: `tests/live/test_live_styling.py`
- Create: `skills/styling-surfaces/SKILL.md`

- [ ] **Step 1: Write the live tests**

```python
def test_carved_surface_draws(tmp_path):
    r = probe(tmp_path, BODY_CARVE)    # 1M17: style_surface 1m17, carve=resn AQ4; 300 px ray render; count non-background pixels
    assert r["non_background"] > 1000

def test_apbs_on_1m17_renders_and_session_answers(tmp_path):
    r = probe(tmp_path, BODY_APBS, timeout=600)   # style_esp 1m17; 600 px ray render; then cmd.count_atoms("all")
    assert r["map_type"] == "object:map" and r["rendered"] and r["atoms"] > 0

def test_integer_ramp_guard(tmp_path):
    r = probe(tmp_path, BODY_RAMP)     # esp_ramp output passed to cmd.ramp_new on a gaussian map; process survives
    assert r["ramp_type"] == "object:ramp"
```

- [ ] **Step 2: Run them**

Run (outside the sandbox): `uv run pytest -m live tests/live/test_live_styling.py -v`
Expected: PASS

- [ ] **Step 3: Write `skills/styling-surfaces/SKILL.md`** (hyperpowers:writing-skills). Description triggers: molecular surfaces, binding-pocket surfaces, hydrophobicity (YRB), electrostatic potential, APBS, ESP maps, ambient occlusion. Sections: prerequisite and loading; Workflow (`style_surface` schemes, carving, `ligand=`, `style_esp` sources); Rules (one `range` across a series, put the printed range in the caption; `rwb` for proteins, `rainbow` for small-molecule ESP with green at zero; AO scale 10 on carved surfaces); YRB description and its source; Quick reference; Common mistakes: an inline expression in `surface_carve_selection` (the surface vanishes); `ao=25` on a carved surface (black cut edges); a hand-built `ramp_new` with integer RGB values (crashes PyMOL; write `1.0`); colour names in ramps (startup scripts redefine them); YRB from the original script (`remove hydro` deletes your hydrogens).

- [ ] **Step 4: Run the whole suite and checks**

Run: `uv run pytest && uv run ruff check src tests skills && uv run mypy`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add tests/live/test_live_styling.py skills/styling-surfaces/SKILL.md
git diff --cached | python3 ~/.claude/scripts/realval-scan.py
git commit -m "Add the styling-surfaces skill with live tests"
```

### Task 13: Stage 2 verification and gallery approval

**Risk tier:** low — no code: the controller runs checks and the gallery with the user

**Depends on:** Task 12

- [ ] **Step 1: Full checks** as in Task 9 Step 1. Expected: all pass.
- [ ] **Step 2: Render the gallery**: 1M17 YRB carved around AQ4 with `ao=10` and with `ao=0`, `plain`, `chains`; APBS `rwb` and `rainbow` on the carved surface. Show it in the companion with the URL.
- [ ] **Step 3: Wait for the user's approval.** Requested changes become fix tasks before Stage 3.
  - Correction (2026-12-18), from the stage 2 gallery. The user approved the look and asked for two fixes before Stage 3, made by one implementer in a lane worktree with the usual task review and Codex gate (run at standard: the fixes change code):
    1. `style_frame` `mode=site`: when the object containing the focus has an owned, carved `style_surface` output (`<obj>_surf` with a recorded carve), the front plane goes 1 Å in front of the nearest atom of `<obj>_surf` within the carve cutoff of `<obj>_carve`, less that atom's van der Waals radius, when this is nearer the camera than `SITE_FRONT_CLIP`; otherwise the 3 Å plane stays. Unit test: a stub with a carved surface whose near atom lies 8 Å before the focus puts the front plane at that depth minus radius minus 1. Live test on 1M17 (carve around AQ4): after `style_frame`, no atom of the carved region of `m17_surf` lies in front of the front plane, and a 300 px ray render has fewer `hp_st_gray70` pixels than with the 3 Å plane. The skill's workflow runs `style_frame` after `style_surface`.
    2. `style_esp` disables `<obj>_esp_ramp` after creating it. Unit test: the ramp is disabled after a run and after a rerun; live: `cmd.get_names("public_objects", enabled_only=1)` excludes the ramp.

## Stage 3: Transition states

### Task 14: `style_ts` with Bondi radii and element colours

**Risk tier:** standard — new command, atom `vdw` changes recorded through Task 2

**Depends on:** Task 13

**Files:**
- Modify: `skills/styling-core/scripts/pymol_styling.py`
- Create: `tests/unit/test_styling_ts.py`

**Interfaces:**
- Consumes: `Transaction`, `require_molecule`, `derived_name`, `claim`, `replace_outputs`, `COLOURS`, `define_colours`.
- Produces:
  - `BONDI: dict[str, float]`: H 1.20, C 1.70, N 1.55, O 1.52, F 1.47, P 1.80, S 1.80, Cl 1.75, Br 1.85, I 1.98, Ar 1.88, As 1.85, Cd 1.58, Cu 1.40, Ga 1.87, Au 1.66, He 1.40, In 1.93, Kr 2.02, Pb 2.02, Li 1.82, Mg 1.73, Hg 1.55, Ne 1.54, Ni 1.63, Pd 1.63, Pt 1.72, K 2.75, Se 1.90, Si 2.10, Ag 1.72, Na 2.27, Te 2.06, Tl 1.96, Sn 2.17, U 1.86, Xe 2.16, Zn 1.39 (pretty.py's table; every other element 2.00 through `bondi_radius`).
  - `bondi_radius(elem: str) -> float`.
  - `ELEMENT_RGB: dict[str, RGB]`: the spec's eight fixed element colours plus every other element's colour in a clean PyMOL, generated once with a headless probe (`pymol -cqk`: for each symbol, a pseudoatom with that `elem`, `util.cbag`-free `cmd.color("atomic", ...)`, read `color` with `iterate`, convert with `cmd.get_color_tuple`) and pasted into the script as literals. `COLOURS` gains `hp_st_el_<symbol>` for each.
  - Command `style_ts(obj: str, hydrogens: str = "all", keep: str = "", bonds: str = "uniform", vdw_shell: str = "0", name: str = "") -> None`: `tx.save_atoms(obj)`; `alter vdw` to `bondi_radius(elem)` and `cmd.rebuild()`; shows sticks and spheres; `tx.set_atoms("sphere_scale", 0.17, obj)`, then `tx.set_atoms("sphere_scale", 0.11, f"({obj}) and hydro")`, `tx.set_object("stick_radius", 0.10, obj)`; `bonds=uniform` sets `stick_color` `hp_st_gray55` with `tx.set_object`, `element` removes it with `tx.unset_object("stick_color", obj)`; colours C `hp_st_gray70`, H `hp_st_white`, others `hp_st_el_<symbol>`; `valence` 0 on the object; `hydrogens=key` hides `hydro and nbr. elem C` except `keep`; `vdw_shell=1` builds owned `<base>_vdw` through `replace_outputs(tx, obj, "style_ts", build)` (copy, spheres only, `sphere_scale` 1.0, `sphere_transparency` 0.7). Prints a reminder to run `style_scene ortho=1` when `orthoscopic` is 0.

- [ ] **Step 1: Write the failing tests** in `tests/unit/test_styling_ts.py`

```python
def test_bondi_table():
    m = load_script()
    assert (m.bondi_radius("C"), m.bondi_radius("H"), m.bondi_radius("Fe"), m.bondi_radius("Zn")) == (1.70, 1.20, 2.00, 1.39)

def test_element_colours_are_reserved_and_fixed_ones_match_spec():
    m = load_script()
    assert m.COLOURS["hp_st_el_O"] == m.hex_rgb("#E0301E") and m.COLOURS["hp_st_el_N"] == m.hex_rgb("#3050F8")
    assert len(m.ELEMENT_RGB) > 100

def test_style_ts_sets_radii_and_reset_restores(monkeypatch):
    m, stub = ts_stub(monkeypatch)              # molecule "ts": C, H, O atoms with vdw 1.0
    m.style_ts("ts")
    assert sorted({a["vdw"] for a in stub.atoms}) == [1.2, 1.52, 1.7]
    m.style_reset(quiet="1")
    assert {a["vdw"] for a in stub.atoms} == {1.0}

def test_element_bonds_restore_a_users_stick_color(monkeypatch):
    m, stub = ts_stub(monkeypatch)
    stub.object_settings["ts"] = {"stick_color": "hp_st_gray25"}    # the user's own value
    m.style_ts("ts", bonds="element")
    assert "stick_color" not in stub.object_settings["ts"]
    m.style_reset(quiet="1")
    assert stub.object_settings["ts"]["stick_color"] == "hp_st_gray25"

def test_key_hydrogens_keep_the_named_ones(monkeypatch):
    m, stub = ts_stub(monkeypatch)
    m.style_ts("ts", hydrogens="key", keep="ts and name H7")
    hides = [a for n, a, _ in stub.calls if n == "hide"]
    assert any("not (ts and name H7)" in str(a) for a in hides)

def test_vdw_shell_is_owned(monkeypatch):
    m, stub = ts_stub(monkeypatch)
    m.style_ts("ts", vdw_shell="1")
    assert m.is_owned(stub, m.read_record(stub), "ts_vdw")
```

- [ ] **Step 2: Run to verify they fail**

Run: `uv run pytest tests/unit/test_styling_ts.py -v`
Expected: FAIL

- [ ] **Step 3: Generate `ELEMENT_RGB`** with the probe described above (outside the sandbox), paste the literals, then implement and register `style_ts`.

- [ ] **Step 4: Run the tests**

Run: `uv run pytest tests/unit/test_styling_ts.py tests/unit/test_styling_colours.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add skills/styling-core/scripts/pymol_styling.py tests/unit/test_styling_ts.py
git diff --cached | python3 ~/.claude/scripts/realval-scan.py
git commit -m "Add style_ts with Bondi radii and element colours"
```

### Task 15: Partial bonds and labels

**Risk tier:** high — durable-record writer: adds the `bonds` and `ts_pairs` entries `style_reset` uses to restore the user's bonds

**Depends on:** Task 14

**Files:**
- Modify: `skills/styling-core/scripts/pymol_styling.py`
- Modify: `tests/unit/test_styling_ts.py`

**Interfaces:**
- Consumes: `Transaction.record_bond`, `single_object`, `claim`, `replace_outputs`, `to_camera`.
- Produces:
  - `label_offset(a: tuple[float, float], b: tuple[float, float], centre: tuple[float, float], distance: float = 1.5) -> tuple[float, float]`: a screen-space vector of length `distance`, perpendicular to `b − a`, pointing away from `centre` (if the midpoint equals the centre, the +90° perpendicular).
  - Command `ts_bond(a1: str, a2: str, kind: str = "forming", colour: str = "0", label: str = "1") -> str`: validates everything before any change: arguments, both derived names (`derived_name(obj, "ts")` and `derived_name(obj, f"ts_{n}")`) and `claim` on both; then: each selection one atom (`CmdException` naming `a1` or `a2`), both in one object; if bonded (`cmd.count_atoms(f"({a1}) and nbr. ({a2})")`), `tx.record_bond` with the order from `get_model` then `cmd.unbond`; creates `<obj>_ts_<n>` (next free n, or the existing object for the same pair, which is replaced) through `replace_outputs(tx, obj, f"ts_bond:{id1}-{id2}", build)` with the IDs in ascending order, in the owned group `<obj>_ts` (created through `replace_outputs(tx, obj, "ts_group", ...)` on first use and kept afterwards); `dash_radius` 0.06, `dash_length` 0.18, `dash_gap` 0.16, `dash_color` `hp_st_gray25`, or with `colour=1` `hp_st_ts_forming` / `hp_st_ts_breaking` by `kind` (`forming` or `breaking`); `label=1` sets `label_distance_digits` 2, `label_font_id` 7, `label_size` 22, `label_color` `hp_st_black`, `label_outline_color` `hp_st_white`, and `label_position` `(dx, dy, 0.0)` from `label_offset` on the atoms' and the molecule centroid's camera coordinates; `label=0` hides labels on it. Returns the object name. Pairs are stored in the record (`objects[obj]["ts_pairs"]`: object name to `[ID1, ID2]`) for `ts_relabel`.
  - Command `ts_relabel(obj: str) -> int`: recomputes `label_position` for each recorded pair object of `obj` in the current view; returns the count.

- [ ] **Step 1: Write the failing tests**

```python
def test_label_offset_is_perpendicular_and_away():
    m = load_script()
    dx, dy = m.label_offset((0.0, 0.0), (2.0, 0.0), (1.0, -3.0))
    assert (dx, dy) == pytest.approx((0.0, 1.5))
    dx, dy = m.label_offset((0.0, 0.0), (0.0, 2.0), (5.0, 1.0))
    assert (dx, dy) == pytest.approx((-1.5, 0.0))

def test_ts_bond_removes_a_bond_and_reset_restores_it(monkeypatch):
    m, stub = ts_stub(monkeypatch, bonded=[("ts", 1, 2, 1)])
    assert m.ts_bond("ts and index 1", "ts and index 2", kind="breaking") == "ts_ts_1"
    assert ("ts", 1, 2, 1) not in stub.bonds
    m.style_reset(quiet="1")
    assert ("ts", 1, 2, 1) in stub.bonds and "ts_ts_1" not in stub.objects

def test_ts_bond_settings_and_colours(monkeypatch):
    m, stub = ts_stub(monkeypatch)
    m.ts_bond("ts and index 1", "ts and index 5", colour="1")
    s = stub.object_settings["ts_ts_1"]
    assert (s["dash_radius"], s["dash_length"], s["dash_gap"], s["dash_color"]) == (0.06, 0.18, 0.16, "hp_st_ts_forming")

def test_ts_bond_argument_errors(monkeypatch):
    m, stub = ts_stub(monkeypatch, second_object=True)
    with pytest.raises(m.CmdException, match="a1"):
        m.ts_bond("ts and elem C", "ts and index 5")
    with pytest.raises(m.CmdException, match="one object"):
        m.ts_bond("ts and index 1", "other and index 1")
    with pytest.raises(m.CmdException, match="kind"):
        m.ts_bond("ts and index 1", "ts and index 5", kind="partial")

def test_illegal_target_name_changes_nothing(monkeypatch):
    m, stub = ts_stub(monkeypatch, bonded=[("ts", 1, 2, 1)])
    stub.get_legal_name = lambda n: n + "_x"
    with pytest.raises(m.CmdException, match="not a legal PyMOL name"):
        m.ts_bond("ts and index 1", "ts and index 2")
    assert ("ts", 1, 2, 1) in stub.bonds and m.read_record(stub)["objects"] == {}

def test_rerun_on_the_same_pair_replaces(monkeypatch):
    m, stub = ts_stub(monkeypatch)
    m.ts_bond("ts and index 1", "ts and index 5")
    m.ts_bond("ts and index 1", "ts and index 5", colour="1")
    assert [n for n in stub.objects if n.startswith("ts_ts_")] == ["ts_ts_1"]
```

- [ ] **Step 2: Run to verify they fail**

Run: `uv run pytest tests/unit/test_styling_ts.py -v`
Expected: FAIL on the new tests

- [ ] **Step 3: Implement** and register `ts_bond`, `ts_relabel`.

- [ ] **Step 4: Run the tests**

Run: `uv run pytest tests/unit/test_styling_ts.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add skills/styling-core/scripts/pymol_styling.py tests/unit/test_styling_ts.py
git diff --cached | python3 ~/.claude/scripts/realval-scan.py
git commit -m "Add ts_bond and ts_relabel for forming and breaking bonds"
```

### Task 16: Stage 3 fixture, live tests and the transition-states skill

**Risk tier:** standard — skill text and live tests

**Depends on:** Task 15

**Files:**
- Create: `tests/data/da_ts.xyz`
- Modify: `tests/live/test_live_styling.py`
- Create: `skills/styling-transition-states/SKILL.md`

- [ ] **Step 1: Create `tests/data/da_ts.xyz`** with exactly this content (an approximate acrolein + butadiene Diels-Alder TS; the forming bonds are atoms 1-5 and 4-6, 2.27 Å):

```
18
acrolein + butadiene Diels-Alder TS, hand-placed test geometry
C -1.450 1.170 0.000
C -0.700 0.000 0.000
C 0.700 0.000 0.000
C 1.450 1.170 0.000
C -0.690 1.600 2.100
C 0.690 1.600 2.100
C 1.430 2.810 2.510
O 2.640 2.810 2.510
H -1.220 -0.950 0.000
H 1.220 -0.950 0.000
H -0.990 2.070 -0.370
H -2.470 1.120 -0.370
H 0.990 2.070 -0.370
H 2.470 1.120 -0.370
H -1.230 2.490 2.400
H -1.230 0.710 2.400
H 1.230 0.710 2.400
H 0.880 3.770 2.510
```

- [ ] **Step 2: Write the live tests**

```python
def test_ts_scene_and_reset(tmp_path):
    r = probe(tmp_path, BODY_TS)   # load da_ts.xyz as "ts"; style_ts ts; ts_bond ts and index 1, ts and index 5; same for 4, 6; style_reset
    assert r["vdw_after_ts"]["C"] == 1.7 and r["objects_after_bonds"] == ["ts", "ts_ts", "ts_ts_1", "ts_ts_2"]   # sorted(cmd.get_names("all"))
    assert r["vdw_after_reset"] == r["vdw_before"] and r["objects_after_reset"] == ["ts"]

def test_label_position_is_a_screen_offset(tmp_path):
    r = probe(tmp_path, BODY_LABEL)
    assert r["length"] == pytest.approx(1.5, abs=0.01) and r["z"] == 0.0

def test_element_colours_match_clean_pymol(tmp_path):
    r = probe(tmp_path, BODY_ELEMENTS)   # compare hp_st_el_Fe, _Se, _Mg with cmd.color("atomic") results in a clean session
    assert r["mismatches"] == []
```

- [ ] **Step 3: Run them**

Run (outside the sandbox): `uv run pytest -m live tests/live/test_live_styling.py -v`
Expected: PASS

- [ ] **Step 4: Write `skills/styling-transition-states/SKILL.md`** (hyperpowers:writing-skills). Description triggers: transition-state figures, reaction mechanisms, forming and breaking bonds, CYLview or HoukMol style, XYZ or SDF geometries. Sections: input (XYZ or SDF via `load`; PyMOL bonds by distance, so name the forming and breaking pairs); Workflow (`style_scene ortho=1`, `style_ts`, `ts_bond` per pair, `ts_relabel` after turning, `style_render`); Rules (name pairs explicitly; offer focal blur, do not apply it; CYLview's quadrant shading cannot be drawn, do not promise it); Quick reference; Common mistakes (relying on PyMOL's bonding; default H-bond dashes for TS bonds; `pretty.py`'s `dash_gap 0.01` drawing solid lines; labels not recomputed after turning).

- [ ] **Step 5: Run the whole suite and checks; commit**

Run: `uv run pytest && uv run ruff check src tests skills && uv run mypy`
Expected: PASS

```bash
git add tests/data/da_ts.xyz tests/live/test_live_styling.py skills/styling-transition-states/SKILL.md
git diff --cached | python3 ~/.claude/scripts/realval-scan.py
git commit -m "Add the styling-transition-states skill with live tests"
```

### Task 17: Stage 3 verification and gallery approval

**Risk tier:** low — no code: the controller runs checks and the gallery with the user

**Depends on:** Task 16

- [ ] **Step 1: Full checks** as in Task 9 Step 1.
- [ ] **Step 2: Render the gallery** of `da_ts.xyz`: `bonds=uniform` and `bonds=element`, `colour=0` and `colour=1`, labels on, `vdw_shell=1`, and a `style_blur` version. Show it in the companion with the URL.
- [ ] **Step 3: Wait for the user's approval.** Requested changes become fix tasks before Stage 4.

- Correction (2026-12-18), from the stage 3 gallery. The user approved the look and asked for these changes before Stage 4, made by one implementer in a lane worktree with the usual task review and Codex gate (run at standard: the fixes change code):
  1. `ts_bond` and `ts_relabel` set `label_position` to `(dx, dy, 1.75)`, PyMOL's default label depth, instead of z 0.0, so a label is drawn in front of an atom rather than hidden behind it. `test_label_position_is_a_screen_offset` asserts `r["z"] == 1.75`; the unit tests that pin z change the same way.
  2. `ts_bond` gains `name: str = ""` as its last argument: a non-empty base replaces `<obj>` in both derived names (`<name>_ts`, `<name>_ts_<n>`), validated and claimed like the other creating commands' `name=` before any change. The record still lives under `objects[<obj>]`, so `ts_relabel <obj>`, `style_clear <obj>` and `style_reset` cover every pair whatever base drew it. Re-running a pair with another base replaces that pair's object, and an owned group the move leaves empty is deleted. Tests: `name=` puts the objects under the new base; the foreign-name refusal's "pass name=" now names a real option (a call with `name=` succeeds where the default name is taken by a foreign object); a pair re-run under another base leaves one object for the pair and no empty group; `style_clear <obj>` removes outputs under both bases and restores the removed bond.
  3. The shell keeps every hydrogen with `hydrogens=key` (no code change). `skills/styling-transition-states/SKILL.md` says so, and documents `ts_bond`'s `name=` and the label depth.

## Stage 4: Lattices

### Task 18: Object names in the interactions table across objects

**Risk tier:** standard — changes labels other machinery (tables, returned dicts) reports

**Depends on:** Task 17

**Files:**
- Modify: `skills/highlighting-interactions/scripts/pymol_interactions.py` (`Atom`, `read_structure`)
- Modify: `tests/unit/test_interactions_adapter.py`
- Modify: `skills/highlighting-interactions/SKILL.md` (Reading the table)

**Interfaces:**
- Produces: `Atom.label_prefix: str = ""` (new dataclass field). `Atom.label()`, `Ring.label()` and the charge-group `label()` return `f"{prefix}:{...}"` when the (first) atom's `label_prefix` is set. `read_structure` sets `label_prefix` to the atom's object name on every atom when the set of objects holding side-1 atoms differs from the set holding side-2 atoms; otherwise leaves it empty.

**Mirror:** `tests/unit/test_interactions_adapter.py:445-468` (read_structure tests).

- Correction (2026-12-18), from the Task 18 Codex gate (the user chose it): `read_structure` sets `label_prefix` on every atom when the union of the objects holding side-1 and side-2 atoms has more than one object, not only when the two sets differ. Two selections that both take atoms from the same two objects would otherwise print identical chain and residue labels for atoms in different objects. Test: `test_labels_carry_object_names_when_both_sides_span_the_same_objects`, where both sides hold disjoint atoms from `1ubq` and `1ubq_m01000000`, so every label starts with one of the two object names.

- [ ] **Step 1: Write the failing tests** (in `tests/unit/test_interactions_adapter.py`)

```python
def test_labels_carry_object_names_when_sides_span_objects():
    s = _read_two_objects(side1_obj="1ubq", side2_obj="1ubq_m01000000")
    assert all(a.label().startswith(("1ubq:", "1ubq_m01000000:")) for a in s.atoms)

def test_labels_unchanged_within_one_object():
    s = _read()
    assert all(":" not in a.label() for a in s.atoms)

def test_table_and_dicts_name_both_objects(monkeypatch):
    rows = _rows_for_two_objects()   # one salt bridge between 1ubq A/LYS 6/NZ and 1ubq_m01000000 A/GLU 51/OE1
    assert rows[0]["atoms1"] == ["1ubq:A/LYS 6/NZ"] and rows[0]["atoms2"][0].startswith("1ubq_m01000000:A/GLU 51/")
```

Build `_read_two_objects` and `_rows_for_two_objects` from the existing `_stub_model` and `_read` helpers with atoms whose `model` differs by side.

- [ ] **Step 2: Run to verify they fail**

Run: `uv run pytest tests/unit/test_interactions_adapter.py -v -k "object"`
Expected: FAIL

- [ ] **Step 3: Implement** the field and the prefix rule; update the SKILL.md "Reading the table" section with one sentence: labels start with the object name when the two selections come from different objects (for example symmetry mates).

- [ ] **Step 4: Run all interactions tests**

Run: `uv run pytest tests/unit/test_interactions_*.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add skills/highlighting-interactions/scripts/pymol_interactions.py tests/unit/test_interactions_adapter.py skills/highlighting-interactions/SKILL.md
git diff --cached | python3 ~/.claude/scripts/realval-scan.py
git commit -m "Name the objects in interaction labels when the sides span objects"
```

### Task 19: `style_lattice`

**Risk tier:** standard — creates many owned objects and toggles visibility of a group

**Depends on:** Task 17

**Files:**
- Modify: `skills/styling-core/scripts/pymol_styling.py`
- Create: `tests/unit/test_styling_lattice.py`

**Interfaces:**
- Consumes: `require_molecule`, `derived_name`, `claim`, `replace_outputs`, `Transaction.set_enabled`, `Transaction.show_cell`, `to_camera`, `style_frame`.
- Produces:
  - `parse_mate(name: str, prefix: str) -> tuple[int, str]`: from a `symexp` name, the operator number and the 8-character code (two-digit operator plus three two-character cell offsets, each `00`, `01` or `-1`); raises `ValueError` on anything else.
  - `operator_colour(op: int) -> str`: 0 to `hp_st_gray80`; n ≥ 1 to `hp_st_op_{(n − 1) % 3 + 1}`.
  - `cutaway_hidden(mate_z: Mapping[str, float], asu_z: float, threshold: float = 5.0) -> set[str]`: mates whose camera z exceeds `asu_z + threshold`.
  - Command `style_lattice(obj: str, mode: str = "cutaway_surface", cutoff: str = "4", cell: str = "1", mate: str = "", name: str = "") -> dict[str, object]`: the spec's five steps. one `replace_outputs(tx, obj, "style_lattice", build)`: `build` runs `symexp` with prefix `temp("m")`, maps each created name to `<base>_m<code>` using `parse_mate`, and adds the group (`temp("mates")` to `<base>_mates`) and, in interface mode, the two selections; group `<base>_mates` (owned); `alter segi` to the code on each mate; `tx.save_atoms(obj)` before any change to the ASU, then colours the ASU `hp_st_asu` and the mates (owned copies) by `operator_colour`; modes `cutaway_surface`, `cutaway_cartoon`, `interface`; cutaway sets `ray_trace_disco_factor` 0.3 and `depth_cue` 1 through `tx.set_global`; visibility: enable the group, then `cmd.enable`/`cmd.disable` each member by name; `cell=1` `tx.show_cell(obj)`, `cmd.show("cell", obj)`, `cell_color` `hp_st_gray40`. Interface mode picks `mate` or the mate with most atoms within `cutoff` of the ASU, creates owned selections `<base>_iface_asu` and `<base>_iface_mate` (`byres` within 4.5 Å), colours their carbons `hp_st_iface_asu` / `hp_st_iface_mate`, frames with `style_frame` on both, and prints `interactions <base>_iface_asu, <base>_iface_mate` as the suggested next command. Returns `{"mates", "hidden", "mate", "group"}`.

- [ ] **Step 1: Write the failing tests** in `tests/unit/test_styling_lattice.py`

```python
@pytest.mark.parametrize(("name", "expected"), [
    ("1ubq_m03000000", (3, "03000000")), ("1ubq_m0300-1-1", (3, "0300-1-1")), ("1ubq_m00000100", (0, "00000100")),
])
def test_parse_mate(name, expected):
    assert load_script().parse_mate(name, "1ubq_m") == expected

def test_parse_mate_rejects_other_names():
    with pytest.raises(ValueError):
        load_script().parse_mate("1ubq_mates", "1ubq_m")

def test_operator_colours_cycle():
    m = load_script()
    assert [m.operator_colour(i) for i in range(6)] == ["hp_st_gray80", "hp_st_op_1", "hp_st_op_2", "hp_st_op_3", "hp_st_op_1", "hp_st_op_2"]

def test_cutaway_hides_only_mates_in_front():
    assert load_script().cutaway_hidden({"a": 10.1, "b": 4.9, "c": -20.0}, 0.0) == {"a"}

def test_lattice_groups_names_and_segi(monkeypatch):
    m, stub = lattice_stub(monkeypatch)     # symexp stub creates two mates named <prefix>01000000 and <prefix>0200-1-1
    result = m.style_lattice("1ubq", mode="cutaway_cartoon")
    assert sorted(result["mates"]) == ["1ubq_m01000000", "1ubq_m0200-1-1"]
    assert {stub.groups[n] for n in result["mates"]} == {"1ubq_mates"}
    assert {a["segi"] for a in stub.atoms if a["model"] == "1ubq_m0200-1-1"} == {"0200-1-1"}

def test_rerun_after_turning_replaces_mates(monkeypatch):
    m, stub = lattice_stub(monkeypatch)
    m.style_lattice("1ubq"); m.style_lattice("1ubq")
    assert [n for n in stub.objects if n.startswith(("_hp_st_tmp_", "_hp_st_bak_"))] == []
    assert sorted(n for n in stub.objects if n.startswith("1ubq_m")) == ["1ubq_m01000000", "1ubq_m0200-1-1", "1ubq_mates"]

def test_reset_restores_enabled_and_cell(monkeypatch):
    m, stub = lattice_stub(monkeypatch)
    asu_before = [(a["color"], a["reps"]) for a in stub.atoms if a["model"] == "1ubq"]
    m.style_lattice("1ubq")
    m.style_reset(quiet="1")
    assert "1ubq" in stub.enabled and "1ubq" not in stub.cell
    assert [(a["color"], a["reps"]) for a in stub.atoms if a["model"] == "1ubq"] == asu_before
    assert not any(n.startswith("1ubq_m") for n in stub.objects)
```

- [ ] **Step 2: Run to verify they fail**

Run: `uv run pytest tests/unit/test_styling_lattice.py -v`
Expected: FAIL

- [ ] **Step 3: Implement** and register `style_lattice`.

- [ ] **Step 4: Run the tests**

Run: `uv run pytest tests/unit/test_styling_lattice.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add skills/styling-core/scripts/pymol_styling.py tests/unit/test_styling_lattice.py
git diff --cached | python3 ~/.claude/scripts/realval-scan.py
git commit -m "Add style_lattice with cutaways, interfaces and the unit cell"
```

### Task 20: Stage 4 fixture, live tests and the lattices skill

**Risk tier:** standard — skill text and live tests

**Depends on:** Task 18, Task 19

**Files:**
- Create: `tests/data/1ubq.cif.gz`
- Modify: `tests/live/test_live_styling.py`
- Create: `skills/styling-lattices/SKILL.md`

- [ ] **Step 1: Add the fixture**: `curl -fsSL https://files.rcsb.org/download/1UBQ.cif | gzip -9 > tests/data/1ubq.cif.gz`, then `gzip -t tests/data/1ubq.cif.gz` (no output means valid). The proxy variables come from the environment; do not prefix them. In the Bash sandbox the command needs `files.rcsb.org` in its allowed domains.

- [ ] **Step 2: Write the live tests**

```python
def test_lattice_on_1ubq(tmp_path):
    r = probe(tmp_path, BODY_LATTICE)   # style_lattice 1ubq; record groups, segi of one mate, enabled mates, mate camera z vs ASU
    assert r["all_in_group"] and len(r["segi"]) == 8
    assert all(z - r["asu_z"] > 5 for z in r["disabled_z"]) and all(z - r["asu_z"] <= 5 for z in r["enabled_z"])

def test_interface_table_names_both_objects(tmp_path):
    r = probe(tmp_path, BODY_IFACE)     # style_lattice mode=interface; interactions on the two iface selections
    assert r["rows"] and all(a.split(":")[0] in ("1ubq", r["mate"]) for row in r["rows"] for a in row["atoms1"] + row["atoms2"])
```

- [ ] **Step 3: Run them**

Run (outside the sandbox): `uv run pytest -m live tests/live/test_live_styling.py -v`
Expected: PASS

- [ ] **Step 4: Write `skills/styling-lattices/SKILL.md`** (hyperpowers:writing-skills). Description triggers: crystal packing, symmetry mates, asymmetric unit, unit cell, crystal contacts. Sections: Workflow (`style_lattice` modes, re-run after turning, `interface` then `interactions`); Rules (crystal contacts are not biological interfaces, say which you show; selections by operator through `segi`); Quick reference; Common mistakes (`disable` with a selection expression; enabling a mate inside a disabled group; the transparent grey overview that hides the mates; renaming chains of copies).

- [ ] **Step 5: Run the whole suite and checks; commit**

Run: `uv run pytest && uv run ruff check src tests skills && uv run mypy`
Expected: PASS

```bash
git add tests/data/1ubq.cif.gz tests/live/test_live_styling.py skills/styling-lattices/SKILL.md
git diff --cached | python3 ~/.claude/scripts/realval-scan.py
git commit -m "Add the styling-lattices skill with live tests"
```

### Task 21: Stage 4 verification and gallery approval

**Risk tier:** low — no code: the controller runs checks and the gallery with the user

**Depends on:** Task 20

- [ ] **Step 1: Full checks** as in Task 9 Step 1.
- [ ] **Step 2: Render the gallery** of 1UBQ: `cutaway_surface`, `cutaway_cartoon`, `interface` with the interactions table beside it. Show it in the companion with the URL.
- [ ] **Step 3: Wait for the user's approval.** Requested changes become fix tasks before Stage 5.
  - Correction (2026-12-18), from the stage 4 gallery. The user approved the look and asked for two fixes before Stage 5, made by one implementer in a lane worktree with the usual task review and Codex gate (run at standard: the fixes change code):
    1. Charges before the interface table. On 1UBQ the interface table without formal charges has two H-bonds and no salt bridge; after the `using-pymol` `alter` lines (Asp OD2 and Glu OE2 -1, Lys NZ and Arg NH2 +1) it adds salt bridges Lys6-Glu51 (good) and Arg42-Asp58 (medium) and a poor His68-Arg54 cation-pi. `style_lattice` interface mode prints `style_lattice: next, set formal charges if they are not set (the using-pymol alter lines on polymer.protein reach the mates too), then run: interactions <obj>_iface_asu, <obj>_iface_mate` in place of the current line. `skills/styling-lattices/SKILL.md` adds the charge step to its workflow before the `interactions` step, a Quick reference row, and a Common mistakes row (interface table without charges: salt bridges and cation-pi missing with no warning). Unit test: the printed line (capsys) names the charges and both selections. Live test on 1UBQ: `style_lattice 1ubq, interface`, then the two `alter` lines on `polymer.protein`, then `interactions 1ubq_iface_asu, 1ubq_iface_mate` returns a `salt_bridge` row with `1ubq:A/LYS 6/NZ` in `atoms1` and a `1ubq_m03000000:A/GLU 51/` atom in `atoms2`.
    2. No cell in the interface close-up. `cell` defaults to `""`: on for `cutaway_surface` and `cutaway_cartoon`, off for `interface`; `1` and `0` override either way, anything else is refused as before. When the cell resolves off, it ends shown only if it was shown before any styling command touched the object: the record's saved cell state when there is one, else the current state. So `cutaway_surface` then `interface` ends with the cell hidden, and a cell the user showed first stays. Unit tests: interface mode with the default hides the cell and sets no `cell_color`; a cutaway then an interface run leaves the cell hidden; a cell shown before any styling survives an interface run; `cell="1"` in interface mode shows it; the cutaway default still shows it (the existing `test_cell_is_shown_in_grey`). `style_reset` restores the original cell state in every case. The spec's signature line and item 4, and the skill, say the default per mode.
    3. Default mate counts polymer atoms (added 2026-12-18 after the Task 21 Codex gate, user's choice). Without `mate=`, interface mode picks the mate with the most `polymer` atoms within `cutoff` of the ASU's `polymer` atoms; waters and other non-polymer atoms no longer count (on 1UBQ, all atoms pick `1ubq_m02000000`, 37 of which 25 are waters; polymer atoms pick `1ubq_m03000000`, 13 against 12). Ties go to the first mate in sorted name order, as now. A mate with no polymer atom in reach cannot be picked; when none has one, the refusal reads `no mate has polymer atoms within <cutoff> A of <obj>`. Unit test: a stub where one mate has more water atoms in reach and another more polymer atoms picks the polymer one. The item 1 live test drops `mate=` and runs the plain `style_lattice 1ubq, interface` with waters present, asserting the chosen mate is `1ubq_m03000000`; it also asserts that before the `alter` lines the table has no `salt_bridge` row and after them it has the Lys6-Glu51 one. The existing BODY_IFACE live test's expectations follow the new pick. The spec's interface bullet and the skill's `mate=` sentence say polymer atoms.

## Stage 5: Illustrative

### Task 22: Illustrative skill and preset gallery

**Risk tier:** standard — skill text, and removal of presets the user rejects

**Depends on:** Task 21

**Files:**
- Create: `skills/styling-illustrative/SKILL.md`
- Modify (only for rejected presets): `skills/styling-core/scripts/pymol_styling.py`, `tests/unit/test_styling_scene.py`, `skills/styling-core/SKILL.md`, `docs/hyperpowers/specs/2026-12-17-styling-skills-design.md`

- [ ] **Step 1: Render the preset gallery** (controller): 4HHB with `style_chains` Light as spheres and as surface under `goodsell`, `toon`, `rubber`, `xray`, beside `publication`. Show it in the companion with the URL and ask which presets to keep.

- [ ] **Step 2: Remove rejected presets**: delete their `PRESETS` entries and test expectations (`test_every_preset_writes_the_same_keys` keeps its single-key-set assertion with the smaller preset set), their rows in the spec's tables with a dated note, and their mention in `styling-core`. Skip if the user keeps all four.

- [ ] **Step 3: Write `skills/styling-illustrative/SKILL.md`** (hyperpowers:writing-skills). Description triggers: graphical abstracts, TOC graphics, Goodsell style, cartoon or toon look, illustrative figures of large assemblies. Sections: when to use the presets; combining them with chain palettes on spheres or surfaces; `toon` quantizes colours (pale blue turns cyan); Quick reference; Common mistakes (`ray_trace_mode 3` expecting exact palette colours; leaving `depth_cue` on with flat lighting; using an illustrative preset for a binding-site figure).

  - Correction (2026-12-19), from the stage 5 gallery. The user kept all four illustrative presets, so Step 2 is skipped. `style_chains` colours only carbons (plus cartoon and surface), which leaves sphere figures with red O and blue N. The user chose skill text over a new option: the skill's section on chain palettes tells the agent, for spheres, to colour every polymer atom of each chain with the colour `style_chains` returned (`color <colour>, <obj> and chain <X> and polymer`, one line per chain from the returned map), leaving hemes, ions and ligands in element colours; `style_reset` still restores the original colours. A Common mistakes row covers chain-coloured spheres that keep element-coloured N and O. Verified on 4HHB under all five presets (`.hyperpowers/gallery5`).
    Fix round 1 (2026-12-19, from the Task 22 Codex gate). An agent drives PyMOL through the MCP `do` tool, which returns printed output only, so the returned map is out of its reach. `style_chains` (unless `quiet=1`) prints its summary as `style_chains: coloured <n> chains of <obj>: <chain> <colour>, <chain> <colour>, ...` in chain order, an empty chain identifier shown as `""`; the repeated-palette warning stays as it is. Unit test: capsys on a two-chain stub gives exactly `style_chains: coloured 2 chains of <obj>: A hp_st_light_1, B hp_st_light_2`. The spec's Palettes paragraph says so. The skill reads the colours from that printed line. The skill's workflow also stops deleting solvent (`remove solvent` cannot be undone by `style_reset`): it shows the representation on `<obj> and not solvent` and hides solvent instead.

- [ ] **Step 4: Run the tests; commit**

Run: `uv run pytest tests/unit/test_styling_scene.py -v && uv run ruff check src tests skills`
Expected: PASS

```bash
git add skills/styling-illustrative/SKILL.md
git add -u
git diff --cached | python3 ~/.claude/scripts/realval-scan.py
git commit -m "Add the styling-illustrative skill"
```

### Task 23: README, plugin descriptions, version and final verification

**Risk tier:** low — documentation and metadata; the version bump is mechanical through vrzn

**Depends on:** Task 22

**Files:**
- Modify: `README.md` (a "The styling skills" section after "The highlighting-interactions skill")
- Modify: `.claude-plugin/plugin.json`, `.claude-plugin/marketplace.json`
- Modify (by vrzn): `pyproject.toml`, `src/pymol_hyperpowers/plugin.py`

- [ ] **Step 1: README section**: what the six skills are, that the script lives in `skills/styling-core/scripts/pymol_styling.py` and runs inside PyMOL, that the Claude Code plugin carries them, and the `ln -s` lines for Codex and Antigravity for each skill directory, in the style of `README.md:59-61`.

- [ ] **Step 2: Plugin descriptions**: add "and publication styling: scene presets, palettes, framing, surfaces, electrostatics, transition states and crystal lattices" to the description in `plugin.json`, and "and publication styling" to the plugin entry in `marketplace.json`.

- [ ] **Step 3: Bump the version**: `vrzn bump minor -y` (or `/Users/johnss51/Applications/micromamba/envs/main/bin/vrzn bump minor -y` when `vrzn` is not on `PATH`). Expected: 0.4.0 becomes 0.5.0 in `pyproject.toml` and `PLUGIN_VERSION`.

- [ ] **Step 4: Final checks**

Run: `uv run pytest && uv run pytest -m live` (live outside the sandbox) `&& uv run ruff format --check src tests skills && uv run ruff check src tests skills && uv run mypy`
Expected: all pass

- [ ] **Step 5: Commit**

```bash
git add README.md .claude-plugin/plugin.json .claude-plugin/marketplace.json pyproject.toml src/pymol_hyperpowers/plugin.py
git diff --cached | python3 ~/.claude/scripts/realval-scan.py
git commit -m "Document the styling skills and bump the version to 0.5.0"
```
