# Interactions Backlog, Third Round, Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use hyperpowers:subagent-driven-development (recommended) or hyperpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking. A correction added during execution that alters one of the spec's decisions names it: `Correction (<date>), decision <N> (<title>):`.

**Spec:** docs/hyperpowers/specs/2026-12-17-interactions-backlog-3-design.md

**Goal:** Settle the 11 `BACKLOG.md` entries: three behaviour changes in the interactions classifier, seven test changes, one entry dropped, then delete `BACKLOG.md`.

**Architecture:** All code changes are in the single classifier script `skills/highlighting-interactions/scripts/pymol_interactions.py`: the publish step's drawn-list write, the order of checks in `validate_name`, and the `out` write path (`_write_table`, `_destination_mode`, `_write_in_place`, `_replace_file`). Everything else is tests, plus moving the live probe helper into `tests/support/pymol_script.py` so its error branches can be unit-tested without the `live` marker.

**Tech Stack:** Python 3.10 stdlib (classifier), pytest, headless PyMOL 3.2.0 for live tests, uv, ruff, mypy.

## Global Constraints

- The classifier script `skills/highlighting-interactions/scripts/pymol_interactions.py` stays a single stdlib-only file that runs on Python 3.10.
- `src/pymol_hyperpowers/` does not change.
- Python code passes `uv run ruff format --check`, `uv run ruff check` and `uv run mypy` on the files it touches.
- Docstrings are reStructuredText. No emojis anywhere.
- Live tests start their own headless PyMOL processes. No test and no task touches a PyMOL session the user has open, and no task calls the pymol MCP tools.
- Unit tests: `uv run pytest tests/unit -q`. Live tests: `uv run pytest -m live -q` (they need an unsandboxed shell).
- A task that changes a rule an earlier spec states adds a dated correction there: `Correction (2026-12-17, backlog 3): ...`.
- **Merge-expected files:** `tests/unit/test_interactions_adapter.py`

## Review Focus

1. A name re-run after a run that drew nothing, then run again with rows: the second run must record its full list and own its objects normally. Test in Task 1.
2. A reserved word in another case (`Sele`, `ALL`) with an object of that name present: the reserved message, not the not-a-group message. Test in Task 1.
3. An `out` symlink that exists before the command starts must still be followed (the user's own link). The existing `test_out_symlink_to_dev_null` must pass unchanged after Task 2.
4. An existing ordinary `out` file in a directory that refuses new files must still be written in place. The existing `test_out_file_in_read_only_directory` must pass unchanged after Task 2.
5. A FIFO `out` with a reader must still receive the whole table. The existing `test_out_fifo_receives_the_table` must pass unchanged after Task 2.

## Grounding

- Name-check messages and `CmdException` style: `skills/highlighting-interactions/scripts/pymol_interactions.py:2824-2860` (`_check_name`, `validate_name`).
- Drawn-list write at publish: `skills/highlighting-interactions/scripts/pymol_interactions.py:3221-3222`; `_set_drawn_list` at `:2756-2769`.
- Descriptor open with optional platform flags: `skills/highlighting-interactions/scripts/pymol_interactions.py:3580-3594` (`_create_exclusive`, `getattr(os, "O_BINARY", 0)`).
- `out` dispatch and error reporting: `skills/highlighting-interactions/scripts/pymol_interactions.py:3690-3720` (`_write_table`); `_destination_mode` `:3609-3634`; `_write_in_place` `:3637-3645`; `_replace_file` `:3648-3687`.
- Destination unit tests (faked stat, real temp dirs): `tests/unit/test_interactions_adapter.py:2680-2826`; `_spill_run` helper `:2357-2377`.
- Drawn-list unit tests: `tests/unit/test_interactions_adapter.py:1895-1909` (`_set_list`, `_drawn_list`, `test_list_after_a_run_equals_the_drawn_objects`); previous-run helper `:977-995`.
- Reserved-word test: `tests/unit/test_interactions_adapter.py:937-945`.
- Missing-atom unit test: `tests/unit/test_interactions_adapter.py:1754-1759`; `atom_setting` at `skills/highlighting-interactions/scripts/pymol_interactions.py:2685-2712`.
- Anion-pi fixture: `tests/unit/test_interactions_sigma_pi.py:449-479`; chalcogen charged-N test: `:183-186`.
- Aromatic helper pattern (`m = load_script()` at the top of a geometry helper): `tests/unit/test_interactions_aromatic.py:233-236` (`benzene`); the inline call to fix: `:253` (`indole`).
- Live probe helper: `tests/live/test_live_interactions.py:81-99`; support module: `tests/support/pymol_script.py:16-55` (`run_pymol`, `result_json`).
- Live test shape: `tests/live/test_live_interactions.py:907-938` (re-created H), `:973-1007` (large-object restore).
- Live marker accounting: `tests/conftest.py:36-62`.

---

### Task 1: Empty runs leave no list entry; reserved words are checked first

**Risk tier:** standard — changes two behaviour rules of the command and amends two specs.

**Depends on:** none

**Files:**
- Modify: `skills/highlighting-interactions/scripts/pymol_interactions.py` (publish step near `:3222`; `validate_name` near `:2836-2853`)
- Modify: `docs/hyperpowers/specs/2026-12-17-interactions-backlog-2-design.md` (section 1.2), `docs/hyperpowers/specs/2026-12-15-highlighting-interactions-design.md` (`name` parameter, the reserved-names and drawn-list corrections)
- Test: `tests/unit/test_interactions_adapter.py`

**Interfaces:**
- Consumes: `_set_drawn_list(cmd, name, objects: Sequence[str] | None)`, `_drawn_lists(cmd) -> dict[str, list[str]]`, `_RESERVED_WORDS`.
- Produces: no new names. `validate_name(cmd, name) -> list[str]` keeps its signature; only its check order changes.

- [ ] **Step 1: Write the failing tests**

```python
def test_run_that_draws_nothing_removes_the_list_entry():
    m = load_script()
    stub = _previous_run()
    _set_list(stub, {"interactions": ["interactions_hbond"]})
    m.draw(stub, "interactions", [], _structure())
    assert "interactions" not in m._drawn_lists(stub)


def test_run_after_an_empty_run_records_its_list():
    m = load_script()
    stub = StubCmd()
    m.draw(stub, "interactions", [], _structure())
    m.draw(stub, "interactions", _rerun_rows(), _structure())
    drawn = ["interactions_centroids", "interactions_hbond", "interactions_hbond_poor", "interactions_pi_pi"]
    assert _drawn_list(stub) == {"interactions": drawn}


@pytest.mark.parametrize("name", ["sele", "Sele", "ALL"])
def test_reserved_word_wins_over_an_existing_object(name):
    m = load_script()
    stub = StubCmd(objects={name: "selection"})
    stub.get_legal_name = lambda n: n
    with pytest.raises(m.CmdException, match=f"^name '{name}' is reserved by PyMOL; choose another name$"):
        m.validate_name(stub, name)


def test_non_group_object_still_reports_not_a_group():
    m = load_script()
    with pytest.raises(m.CmdException, match="^name 'm' is an existing object that is not a group$"):
        m.validate_name(StubCmd(objects={"m": "object:molecule"}), "m")
```

If `StubCmd.get_names("all")` does not list a `"selection"` entry the way the not-a-group check reads it, give the stub whatever `objects` value makes `_check_name` raise the not-a-group message for `sele` on the unchanged code; the test must fail on the current order.

- [ ] **Step 2: Run them to verify they fail**

Run: `uv run pytest tests/unit/test_interactions_adapter.py -q -k "draws_nothing or after_an_empty_run or reserved_word_wins or still_reports_not_a_group"`
Expected: `test_run_that_draws_nothing_removes_the_list_entry` and `test_reserved_word_wins_over_an_existing_object` FAIL; the other two may pass already.

- [ ] **Step 3: Implement**

At publish, record `None` when nothing was drawn: `_set_drawn_list(cmd, name, sorted(staged_of) or None)`. In `validate_name`, check in this order: the identifier pattern (the first check of `_check_name`), then `name.lower() in _RESERVED_WORDS` with the existing message, then the not-a-group rule, then the rest unchanged. `_check_name` stays shared with `interactions_clear`, which must still not check reserved words; split it or run the pattern check first, whichever keeps `interactions_clear`'s behaviour and messages identical. Update `validate_name`'s `:raises:` text to the new order.

- [ ] **Step 4: Run the adapter tests**

Run: `uv run pytest tests/unit/test_interactions_adapter.py -q`
Expected: all pass, including `test_validate_name_rejects_reserved_words` (still `stub.calls == []`) and `test_name_messages_match_between_commands`.

- [ ] **Step 5: Add the spec corrections**

In the backlog-2 spec section 1.2 and in the interactions spec's `name` paragraph, add `Correction (2026-12-17, backlog 3):` sentences: a run that draws nothing removes the name's list entry instead of recording an empty list; `interactions` checks the reserved words before the existing-object-not-a-group rule, so `name=sele` reports the reserved message even when a selection `sele` exists, and `interactions_clear` still does not check reserved words.

- [ ] **Step 6: Run the unit suite, ruff and mypy, then commit**

Run: `uv run pytest tests/unit -q && uv run ruff format --check && uv run ruff check && uv run mypy`
Expected: all pass, no issues.

```bash
git add skills/highlighting-interactions/scripts/pymol_interactions.py tests/unit/test_interactions_adapter.py docs/hyperpowers/specs/2026-12-17-interactions-backlog-2-design.md docs/hyperpowers/specs/2026-12-15-highlighting-interactions-design.md
git commit -m "Leave no list entry for an empty run and check reserved names first"
```

### Task 2: Bind the in-place `out` write to the classified file

**Risk tier:** high — hardens a file-write path against a swap by another process (security surface).

**Depends on:** Task 1

**Files:**
- Modify: `skills/highlighting-interactions/scripts/pymol_interactions.py` (`_destination_mode`, `_write_in_place`, `_replace_file`, `_write_table`, near `:3609-3720`)
- Modify: `docs/hyperpowers/specs/2026-12-17-interactions-backlog-2-design.md` (section 2.2), `docs/hyperpowers/specs/2026-12-16-interactions-backlog-design.md` (the `out` correction near line 150), `docs/hyperpowers/specs/2026-12-15-highlighting-interactions-design.md` (the `out` parameter correction)
- Test: `tests/unit/test_interactions_adapter.py`

**Interfaces:**
- Consumes: `_create_exclusive(path: Path, mode: int) -> TextIO`.
- Produces:
  - `_destination_mode(target: Path, info: os.stat_result | None) -> tuple[str, str]`: the decision from `info` (`None` means the path does not exist); it no longer stats.
  - `_write_in_place(table: str, target: Path, expected: os.stat_result) -> None`.
  - `_replace_file(table: str, target: Path, existing: os.stat_result | None) -> None`.
  - `_write_table(table: str, path: Path, *, new: bool = False) -> str | None`: unchanged signature; it now stats the resolved target once inside its `try`.

- [ ] **Step 1: Write the failing tests**

Update `test_destination_mode` to call `m._destination_mode(target, info)`, where `info` is `None` for `missing` and `_DESTINATIONS[case][0]` otherwise (keep the `os.access` fake), with the same expected results. Then add, using real files under `temp_dir` / `tmp_path` and calling the private functions directly so the swap falls between classification and the write:

```python
def test_in_place_refuses_a_file_swapped_in_after_classification(tmp_path):
    m = load_script()
    target = tmp_path / "out.txt"
    target.write_text("old", encoding="utf-8")
    info = os.stat(target)
    target.unlink()
    target.write_text("other", encoding="utf-8")  # a new inode at the same path
    with pytest.raises(OSError, match="destination changed before writing"):
        m._write_in_place("table", target, info)
    assert target.read_text(encoding="utf-8") == "other"


@pytest.mark.skipif(not hasattr(os, "O_NOFOLLOW"), reason="no O_NOFOLLOW on this platform")
def test_in_place_refuses_a_symlink_swapped_in_after_classification(tmp_path):
    m = load_script()
    target, victim = tmp_path / "out.txt", tmp_path / "victim.txt"
    target.write_text("old", encoding="utf-8")
    victim.write_text("keep", encoding="utf-8")
    info = os.stat(target)
    target.unlink()
    target.symlink_to(victim)
    with pytest.raises(OSError) as caught:
        m._write_in_place("table", target, info)
    assert caught.value.errno == errno.ELOOP
    assert victim.read_text(encoding="utf-8") == "keep"


def test_in_place_without_o_nofollow_refuses_a_swapped_symlink(monkeypatch, tmp_path):
    m = load_script()
    target, victim = tmp_path / "out.txt", tmp_path / "victim.txt"
    target.write_text("old", encoding="utf-8")
    victim.write_text("keep", encoding="utf-8")
    info = os.stat(target)
    target.unlink()
    target.symlink_to(victim)
    monkeypatch.setattr(m.os, "O_NOFOLLOW", 0, raising=False)
    with pytest.raises(OSError, match="destination changed before writing"):
        m._write_in_place("table", target, info)
    assert victim.read_text(encoding="utf-8") == "keep"


def test_in_place_does_not_recreate_a_deleted_destination(tmp_path):
    m = load_script()
    target = tmp_path / "out.txt"
    target.write_text("old", encoding="utf-8")
    info = os.stat(target)
    target.unlink()
    with pytest.raises(FileNotFoundError):
        m._write_in_place("table", target, info)
    assert not target.exists()


def test_write_table_reports_a_destination_deleted_after_classification(monkeypatch, tmp_path):
    m = load_script()
    target, other = tmp_path / "a", tmp_path / "b"
    target.write_text("old", encoding="utf-8")
    os.link(target, other)  # two links, so the destination is classified in_place
    real_mode = m._destination_mode

    def classify_then_delete(path, info):
        result = real_mode(path, info)
        target.unlink()
        return result

    monkeypatch.setattr(m, "_destination_mode", classify_then_delete)
    message = m._write_table("table", target)
    assert message == f"could not write {target}: No such file or directory"
    assert not target.exists()
    assert other.read_text(encoding="utf-8") == "old"


def test_replace_fallback_refuses_a_file_swapped_in_after_classification(monkeypatch, tmp_path):
    m = load_script()
    target = tmp_path / "out.txt"
    target.write_text("old", encoding="utf-8")
    info = os.stat(target)
    target.unlink()
    target.write_text("other", encoding="utf-8")

    def refuse(path, mode):
        raise PermissionError(errno.EACCES, "Permission denied", str(path))

    monkeypatch.setattr(m, "_create_exclusive", refuse)
    with pytest.raises(OSError, match="destination changed before writing"):
        m._replace_file("table", target, info)
    assert target.read_text(encoding="utf-8") == "other"


@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="no named pipes on this platform")
def test_in_place_never_truncates_a_fifo(monkeypatch, tmp_path):
    m = load_script()
    pipe = tmp_path / "pipe"
    os.mkfifo(pipe)
    reader = os.open(pipe, os.O_RDONLY | os.O_NONBLOCK)
    truncated = []
    monkeypatch.setattr(m.os, "ftruncate", lambda fd, length: truncated.append(fd))
    try:
        m._write_in_place("table", pipe, os.stat(pipe))
        assert os.read(reader, 100) == b"table"
    finally:
        os.close(reader)
    assert truncated == []


def test_in_place_open_flags_include_o_binary(monkeypatch, tmp_path):
    m = load_script()
    target = tmp_path / "out.txt"
    target.write_text("old", encoding="utf-8")
    bit = 1 << 30
    monkeypatch.setattr(m.os, "O_BINARY", bit, raising=False)
    seen = []
    real_open = os.open

    def spy(path, flags, *args):
        seen.append(flags)
        return real_open(path, flags & ~bit, *args)

    monkeypatch.setattr(m.os, "open", spy)
    m._write_in_place("table", target, os.stat(target))
    assert seen and seen[0] & bit
    assert target.read_text(encoding="utf-8") == "table"


def test_out_with_a_nul_character_is_reported(monkeypatch, capsys, temp_dir):
    rows = _table_rows(load_script(), 1)
    m = load_script()
    with pytest.raises(m.CmdException, match="^could not write "):
        _spill_run(monkeypatch, rows, quiet=1, out="bad\0name.txt")
    assert list(temp_dir.iterdir()) == []
```

`m.os` is the same module object as the test's `os`; the `O_BINARY`, `O_NOFOLLOW` and `ftruncate` patches are therefore scoped by `monkeypatch`. In the NUL test, also assert that the output group was drawn before the raise: check the stub `_spill_run` uses (build it with `_session()` and pass `stub=`) has `"interactions"` with type `object:group`. If `_spill_run`'s raise prevents reading its return value, build the stub first and pass it in.

- [ ] **Step 2: Run them to verify they fail**

Run: `uv run pytest tests/unit/test_interactions_adapter.py -q -k "destination_mode or in_place or replace_fallback or nul_character or deleted_after_classification"`
Expected: FAIL (`_write_in_place` takes two arguments; `_destination_mode` takes one).

- [ ] **Step 3: Implement**

- `_write_table`: after `os.path.realpath`, read `info = os.stat(target)` inside the existing `try` (`None` on `FileNotFoundError`), then `_destination_mode(target, info)`, then `_write_in_place(table, target, info)` or `_replace_file(table, target, info)`. The existing `OSError` and `ValueError` handlers report every failure; `OSError("destination changed before writing")` has no `strerror`, so it reports as `could not write <path>: destination changed before writing`.
- `_destination_mode(target, info)`: the current rules, reading `info` instead of `target.stat()`; `os.access` stays.
- `_write_in_place(table, target, expected)`: `fd = os.open(target, os.O_WRONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0))` (no `O_CREAT`); `fstat(fd)`; if `(st_dev, st_ino)` differ from `expected`, close and raise `OSError("destination changed before writing")`; if `stat.S_ISREG` on the `fstat` result, `os.ftruncate(fd, 0)`; then write through `os.fdopen(fd, "w", encoding="utf-8")`. Close the descriptor on every failure path before the `fdopen` takes it over, as `_create_exclusive` does.
- `_replace_file(table, target, existing)`: drop its own `target.stat()`; use `existing` for the kept mode and as `expected` in the `PermissionError` fallback.
- Update the four docstrings: `_destination_mode`'s `info`, `_write_in_place`'s binding and its `:raises OSError:` for a changed destination, `_replace_file`'s `existing`, and `_write_table`'s single stat.

- [ ] **Step 4: Run the adapter tests**

Run: `uv run pytest tests/unit/test_interactions_adapter.py -q`
Expected: all pass, including `test_out_symlink_to_dev_null`, `test_out_file_in_read_only_directory`, `test_out_fifo_receives_the_table`, `test_out_through_a_hard_link` and `test_out_dev_null_reports_no_failure` unchanged.

- [ ] **Step 5: Add the spec corrections**

In the backlog-2 spec section 2.2, the first backlog spec's `out` correction, and the interactions spec's `out` correction, add `Correction (2026-12-17, backlog 3):` sentences: the in-place write opens the resolved target without following a symlink and without creating it, checks it is the file that was classified (same device and inode), truncates only a regular file, and refuses with `destination changed before writing` otherwise; the in-place fallback of the atomic replace is bound the same way; a symlink present when the command starts is still followed.

- [ ] **Step 6: Run the unit suite, ruff and mypy, then commit**

Run: `uv run pytest tests/unit -q && uv run ruff format --check && uv run ruff check && uv run mypy`
Expected: all pass, no issues.

```bash
git add skills/highlighting-interactions/scripts/pymol_interactions.py tests/unit/test_interactions_adapter.py docs/hyperpowers/specs/2026-12-17-interactions-backlog-2-design.md docs/hyperpowers/specs/2026-12-16-interactions-backlog-design.md docs/hyperpowers/specs/2026-12-15-highlighting-interactions-design.md
git commit -m "Bind the in-place out write to the file that was classified"
```

### Task 3: Unit test gaps and the probe helper move

**Risk tier:** low — test-only changes and a test-helper move; no code under `skills/` or `src/` changes.

**Depends on:** Task 2

**Files:**
- Modify: `tests/unit/test_interactions_adapter.py` (missing-atom test near `:1754`)
- Modify: `tests/unit/test_interactions_sigma_pi.py` (`anion_contact` near `:449`, new test)
- Modify: `tests/unit/test_interactions_aromatic.py` (`indole` near `:253`)
- Modify: `tests/support/pymol_script.py`, `tests/live/test_live_interactions.py` (`probe`, `_printed` near `:81-99`)
- Create: `tests/unit/test_pymol_script_probe.py`

**Interfaces:**
- Produces: `probe_script(script: str, tmp_path: Path, timeout: float = 120) -> Any` in `tests/support/pymol_script.py`, raising `AssertionError` with the output on a timeout or invalid result JSON. The live module's `probe(tmp_path: Path, body: str, timeout: float = 120) -> Any` becomes `return probe_script(PRELUDE + body, tmp_path, timeout)`.

- [ ] **Step 1: Missing-atom unit test (spec 2.4, first bullet)**

Rewrite `test_atom_setting_names_a_missing_atom`: set `stub.get_unused_name = lambda prefix: "_atom_setting01"` and a `create` that records the call and adds `objects[args[0]] = "object:molecule"`; keep the `iterate` returning no atoms. Assert the `CmdException` message `^no atom with index 7 in m$`, that the recorded `create` call's first argument is `"_atom_setting01"`, and that exactly one `delete` call was made, with first argument `"_atom_setting01"`.

- [ ] **Step 2: Cationic thiazolium anion-pi pin (spec 2.5)**

Generalize `anion_contact` so the ring may have five atoms: add `ring_charges: dict[int, int] | None = None` (each index's `formal_charge` set on the ring atom), and compute the carboxylate and CB indices from `len(ring)` instead of the fixed 6-9; update its docstring ("ring (5 or 6)"). Existing calls must behave as before. Then:

```python
def test_anion_pi_skips_an_n_protonated_thiazolium():
    thiazole = ("S", "C", "N", "C", "C")
    assert len(_anion_rows(ring_elems=thiazole)) == 1
    assert _anion_rows(ring_elems=thiazole, ring_charges={2: 1}) == []
```

If the neutral control gives no row, stop and report it: diagnose the fixture (ring radius, bond orders, centroid distance) rather than switching to a six-membered ring (spec 2.5).

The spec's chalcogen bullet in 2.5 is already met by `test_chalcogen_ignores_a_positively_charged_ring_n` (`tests/unit/test_interactions_sigma_pi.py:183-186`), which uses the same thiazole fixture with `n_charge=1` and a neutral control. Do not add a duplicate; add one sentence to the spec's section 2.5 saying so, as `Correction (2026-12-17, backlog 3, plan):`.

- [ ] **Step 3: Style leftovers (spec 2.6)**

In `indole`, load the script once at the top (`m = load_script()`, as `benzene` does) and call `_unit(m, mid)`. In `test_stage_failure_keeps_old_output` (`tests/unit/test_interactions_adapter.py`), rename the generator variable in `not any(n.startswith("_hp_") for n in stub.objects)` to `obj`.

- [ ] **Step 4: Move the probe body and test its re-raise branches (spec 2.7)**

Move the body of `probe` and `_printed` from `tests/live/test_live_interactions.py` to `tests/support/pymol_script.py` as `probe_script` and `_printed`, with the same messages (`PyMOL timed out after {timeout} s:\n{printed}` and `the {RESULT_MARK} line is not valid JSON ({exc}):\n{output}`). The live module's `probe` calls it. Create `tests/unit/test_pymol_script_probe.py`, with no `live` marker:

```python
def test_probe_script_timeout_carries_the_printed_output(monkeypatch, tmp_path):
    (tmp_path / "probe.out").write_text("partial output", encoding="utf-8")

    def time_out(script, path, timeout):
        raise subprocess.TimeoutExpired("pymol", timeout)

    monkeypatch.setattr(pymol_script, "run_pymol", time_out)
    with pytest.raises(AssertionError, match="timed out") as caught:
        pymol_script.probe_script("x", tmp_path, 5)
    assert "partial output" in str(caught.value)


def test_probe_script_bad_json_carries_the_output(monkeypatch, tmp_path):
    output = f"before\n{pymol_script.RESULT_MARK}{{not json\n"
    monkeypatch.setattr(pymol_script, "run_pymol", lambda script, path, timeout: output)
    with pytest.raises(AssertionError, match="is not valid JSON") as caught:
        pymol_script.probe_script("x", tmp_path, 5)
    assert output in str(caught.value)
```

Import as `from support import pymol_script`. If `result_json` raises something other than `json.JSONDecodeError` for that line, adjust the bad line until it reaches the JSON decode (read `result_json` first).

- [ ] **Step 5: Run the unit suite, ruff and mypy**

Run: `uv run pytest tests/unit -q && uv run ruff format --check && uv run ruff check && uv run mypy`
Expected: all pass; the two probe tests run without PyMOL.

- [ ] **Step 6: Run the live module once to check the probe move**

Run (unsandboxed): `uv run pytest -m live -q tests/live/test_live_interactions.py`
Expected: all pass.

- [ ] **Step 7: Commit**

```bash
git add tests/unit/test_interactions_adapter.py tests/unit/test_interactions_sigma_pi.py tests/unit/test_interactions_aromatic.py tests/support/pymol_script.py tests/live/test_live_interactions.py tests/unit/test_pymol_script_probe.py docs/hyperpowers/specs/2026-12-17-interactions-backlog-3-design.md
git commit -m "Close the unit test gaps and test the probe's error branches"
```

### Task 4: Live test gaps and the backlog

**Risk tier:** high — it deletes `BACKLOG.md` with `git rm` (the rubric's git-operation row); otherwise live-test-only.

**Depends on:** Task 3

**Files:**
- Modify: `tests/live/test_live_interactions.py` (`test_1hsg_recreated_hydrogen_is_left_alone` near `:907`, `test_restore_on_a_large_object_is_fast` near `:973`, new test)
- Delete: `BACKLOG.md`

**Interfaces:**
- Consumes: `probe(tmp_path, body, timeout=120)` (the live module's, from Task 3); `atom_setting(cmd, setting, obj, index) -> int | None`.

- [ ] **Step 1: Re-created H discriminates (spec 2.1)**

In `test_1hsg_recreated_hydrogen_is_left_alone`, after reading `before_clear`, run `cmd.set("cartoon_side_chain_helper", 1, hydrogen)` before `interactions_clear`, emit `"hydrogen_after": own_helper(hydrogen)` after the clear, and assert `list(out["hydrogen_after"].values()) == [1]`. Keep the existing assertions.

- [ ] **Step 2: Count the atoms the restore touches (spec 2.2)**

In `test_restore_on_a_large_object_is_fast`, just before `start = time.perf_counter()`, wrap `cmd.iterate`, `cmd.alter`, `cmd.set` and `cmd.unset` on the `cmd` module so each call adds `cmd.count_atoms(sel)` to a `touched` list before calling the original. `sel` is the `selection` keyword when given, else positional argument 0 for `iterate` and `alter`, 1 for `unset`, 2 for `set`. Restore the originals right after `restore_overrides` returns (in a `finally`). Emit `"touched": sum(touched)`, and assert `out["touched"] <= 5 * out["claimed"]` beside the existing assertions, keeping `out["elapsed"] < 2.0`.

- [ ] **Step 3: Live missing-atom path (spec 2.4, second bullet)**

A headless PyMOL 3.2.0 probe on 2026-12-17 confirmed the path: `atom_setting(cmd, "cartoon_side_chain_helper", "hsg", 999999)` raises `pymol.CmdException`, which prints as ` Error: no atom with index 999999 in hsg`, and leaves no `_atom_setting*` object. No classifier change is expected; if the test disagrees, stop and report it.

```python
def test_atom_setting_names_a_missing_atom_live(tmp_path: Path) -> None:
    body = f"""
cmd.load({str(DATA / "1hsg.cif")!r}, "hsg")
g = interactions.__globals__
try:
    g["atom_setting"](cmd, "cartoon_side_chain_helper", "hsg", 999999)
    raised = ""
except Exception as error:
    raised = f"{{type(error).__name__}}: {{error}}"
emit({{"raised": raised, "left": [n for n in cmd.get_names("all") if n.startswith("_atom_setting")]}})
"""
    out = probe(tmp_path, body)
    # PyMOL's CmdException prints as " Error: <message>".
    assert out["raised"].startswith("CmdException:")
    assert out["raised"].endswith("no atom with index 999999 in hsg")
    assert out["left"] == []
```

Match the prelude the other live tests use for loading `1hsg` (read the module's existing tests before writing this one).

- [ ] **Step 4: Run the live module**

Run (unsandboxed): `uv run pytest -m live -q tests/live/test_live_interactions.py`
Expected: all pass.

Then run: `uv run ruff format --check && uv run ruff check && uv run mypy`
Expected: no issues.

- [ ] **Step 5: Delete the backlog and commit**

```bash
git rm -q BACKLOG.md
git add tests/live/test_live_interactions.py
git commit -m "Close the live test gaps and clear the backlog"
```
