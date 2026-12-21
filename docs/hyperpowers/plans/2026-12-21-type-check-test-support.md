# Type-check tests/support Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use hyperpowers:subagent-driven-development (recommended) or hyperpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking. A correction added during execution that alters one of the spec's decisions names it: `Correction (<date>), decision <N> (<title>):`.

**Spec:** none

**Goal:** Make `tests/support` pass strict mypy and add it to the project's mypy run, so the test helpers stay type-checked.

**Architecture:** `uv run --locked mypy --strict tests/support` reports 280 errors in two files, `fake_pymol.py` (84) and `styling.py` (196); the other nine support modules are already clean. Almost all are missing annotations (`no-untyped-def`, `no-untyped-call`). Annotate the two files without changing behaviour, one task each, then add `"tests/support"` to `[tool.mypy] files` in `pyproject.toml` in a separate task.

**Tech Stack:** Python 3.12 (mypy `python_version`), mypy strict, pytest, ruff.

## Global Constraints

- Annotations only. No behaviour change, no renames, no moved code. The only non-annotation edits allowed are the ones this plan names for the errors that annotations alone cannot clear.
- No `# type: ignore` comments. Use `Any` where the stand-in plays a loosely typed PyMOL API (`cmd` arguments, PyMOL's return values) and precise types where the code fixes them.
- `**kwargs` and `*args` that are accepted and ignored are annotated `Any`.
- The test files (`tests/unit`, `tests/live`) stay outside the mypy run; do not edit them.
- Run commands from the repository root with `uv run --locked`.
- **Merge-expected files:** none

## Review Focus

- A fake method whose return annotation is narrower than what it really returns on some branch (for example `fetch` returns `-1` or an object name); mypy accepts it only if the annotation covers every branch, so the reviewer checks the branches, not the first return.
- An annotation that silently changes runtime behaviour: `from __future__ import annotations` is already in `fake_pymol.py` but not in `styling.py`, so a forward reference added to `styling.py` without it raises `NameError` at import. The unit suite importing every support module covers this.
- `AtomProperties.__getattr__` in `styling.py` returns `None` for an unset property; annotating it `-> None` would make mypy treat every attribute as `None`. It must be `-> Any`.
- The nested `act`/`read`/`pick` closures inside `StubCmd` methods each need their own annotation; missing one leaves a `no-untyped-call` error at its caller.

## Grounding

- Naming and annotation style: `tests/support/interactions.py:70-74` (`bond(structure_atoms: list[Atom], i: int, j: int, order: int = 1) -> None`), fully annotated support helper.
- `Any` for a type the tests cannot import statically: `tests/support/interactions.py:16-18` (`Atom = Any` with its reason).
- Partially annotated precedent in the target file: `tests/support/fake_pymol.py:356` (`install_fake_pymol(monkeypatch, fake: FakeCmd) -> None`).
- Error handling: none: annotation-only work adds no error handling.
- Test shape: none: the deliverable is a clean mypy run; the existing unit and live suites prove behaviour is unchanged.

---

### Task 1: Annotate tests/support/fake_pymol.py

**Risk tier:** low — test-only, mechanical annotations of a test stand-in

**Depends on:** none

**Files:**
- Modify: `tests/support/fake_pymol.py`

**Interfaces:**
- Consumes: none
- Produces: `install_fake_pymol(monkeypatch: pytest.MonkeyPatch, fake: FakeCmd) -> None`; every function and method in the module annotated.

- [ ] **Step 1: Record the failing check**

Run: `uv run --locked mypy --strict tests/support/fake_pymol.py`
Expected: FAIL, `Found 84 errors in 1 file`.

- [ ] **Step 2: Annotate every function and method in `fake_pymol.py`**

Parameters and returns as the bodies fix them; `Any` for PyMOL-shaped arguments the fake passes through. Two errors need more than a signature:
- `FakeCmd.fetch` (line 300, `result = -1` then `result = obj`): declare `result: int | str = -1` and return `int | str`.
- `install_fake_pymol` (lines 356-369) sets attributes on `types.ModuleType` objects, which mypy rejects (`attr-defined`). Annotate the three locals as `Any` (`pymol_module: Any = types.ModuleType("pymol")`, likewise `parser_module`, `parsing_module`); do not switch to `setattr` (ruff B010). Annotate `monkeypatch` as `pytest.MonkeyPatch`, importing `pytest`.

- [ ] **Step 3: Verify the file is clean**

Run: `uv run --locked mypy --strict tests/support/fake_pymol.py`
Expected: `Success: no issues found in 1 source file`

Run: `uv run --locked pytest tests/unit -q`
Expected: all pass (1906 passed at plan time).

Run: `uv run --locked ruff check tests && uv run --locked ruff format --check tests`
Expected: clean.

- [ ] **Step 4: Commit**

```bash
git add tests/support/fake_pymol.py
git commit -m "Annotate the fake PyMOL test stand-in for strict mypy"
```

### Task 2: Annotate tests/support/styling.py

**Risk tier:** low — test-only, mechanical annotations of a test stub

**Depends on:** none

**Files:**
- Modify: `tests/support/styling.py`

**Interfaces:**
- Consumes: none
- Produces: every function, method and nested closure in `styling.py` annotated.

- [ ] **Step 1: Record the failing check**

Run: `uv run --locked mypy --strict tests/support/styling.py`
Expected: FAIL, `Found 196 errors in 1 file`.

- [ ] **Step 2: Annotate every function, method and nested closure in `styling.py`**

Add `from __future__ import annotations` if a forward reference is needed. Two items need more than a signature:
- `AtomProperties.__getattr__` (line 33) returns `Any`, not `None` (see Review Focus).
- `per_model` (line 360, `var-annotated`): give it the dict type its uses fix.

- [ ] **Step 3: Verify the file is clean**

Run: `uv run --locked mypy --strict tests/support/styling.py`
Expected: `Success: no issues found in 1 source file`

Run: `uv run --locked pytest tests/unit -q`
Expected: all pass.

Run: `uv run --locked ruff check tests && uv run --locked ruff format --check tests`
Expected: clean.

- [ ] **Step 4: Commit**

```bash
git add tests/support/styling.py
git commit -m "Annotate the styling test stub for strict mypy"
```

### Task 3: Add tests/support to the mypy run

**Risk tier:** standard — changes the project-wide mypy target, integrating Tasks 1 and 2

**Depends on:** Task 1, Task 2

**Files:**
- Modify: `pyproject.toml` (`[tool.mypy] files`, lines 80-84)

**Interfaces:**
- Consumes: Task 1's and Task 2's strict-clean `fake_pymol.py` and `styling.py`.
- Produces: `[tool.mypy] files` lists `"tests/support"`, so `uv run --locked mypy` (the README's check command) covers every support module.

- [ ] **Step 1: Record the current scope**

Run: `uv run --locked mypy`
Expected: `Success: no issues found in 21 source files`

- [ ] **Step 2: Add `"tests/support"` to `[tool.mypy] files` in `pyproject.toml`**, after the two skill scripts.

- [ ] **Step 3: Verify**

Run: `uv run --locked mypy`
Expected: `Success: no issues found in 32 source files` (21 before plus the 11 support modules).

Run: `uv run --locked pytest tests/unit -q`
Expected: all pass.

Run: `uv run --locked pytest -m live -q`
Expected: all pass, 1 skipped (`--run-network`).

Run: `uv run --locked ruff check src tests skills && uv run --locked ruff format --check src tests skills`
Expected: clean.

- [ ] **Step 4: Commit**

```bash
git add pyproject.toml
git commit -m "Add tests/support to the mypy run"
```
