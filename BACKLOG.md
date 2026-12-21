# 2026-12-20: Strict-mypy errors in tests/support/interactions.py

`uv run --locked mypy tests/support/interactions.py` reports six errors. Three predate the sibling-import cleanup: `exact_cos_sin` indexes its `int`-keyed table with a `float` (line 81), and the nested `place` in `amide_contact` is unannotated (lines 147, 154). The cleanup added three more. `vec_add` returns `tuple[float, ...]` and is passed as the coordinate argument of `atom`, which takes `tuple[float, float, float]` (line 460). `unit_vector` and `tilted_unit` return the `Any` of `m.scale`/`m.add` from functions declared to return `Vec` (lines 292, 300). Nothing checks the file today, since `[tool.mypy] files` covers only `src` and the two skill scripts. These matter only if `tests/support` joins the mypy run.

Source: final review of the sibling-test-imports branch (plan `docs/hyperpowers/plans/2026-12-20-sibling-test-imports.md`)
