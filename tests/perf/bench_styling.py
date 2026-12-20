"""Time the two styling paths the backlog flagged as possibly slow.

Run from the repository root; not collected by pytest (no ``test_`` prefix)::

    pymol -cqk tests/perf/bench_styling.py
"""

import importlib
import statistics
import time
from collections.abc import Callable
from typing import Any

from pymol import cmd

RUNS = 5
COPIES = 200

# cmd.run accepts only named namespaces; "main" puts the module's names in __main__.
cmd.run("skills/styling-core/scripts/pymol_styling.py", "main")
styling: Any = importlib.import_module("__main__")
Transaction = styling.Transaction
style_reset = styling.style_reset
style_chains = styling.style_chains
copied_atom_records = styling.copied_atom_records
read_record = styling.read_record


def median_seconds(work: Callable[[], object], setup: Callable[[], object] | None = None) -> float:
    """Return the median time of ``work`` over ``RUNS`` runs after one untimed warm-up."""
    samples = []
    for i in range(RUNS + 1):
        if setup is not None:
            setup()
        start = time.perf_counter()
        work()
        elapsed = time.perf_counter() - start
        if i:  # run 0 is the warm-up
            samples.append(elapsed)
    return statistics.median(samples)


def bench_set_bonds() -> None:
    cmd.load("tests/data/5t35.cif.gz", "big")
    n_bonds = len(cmd.get_model("big and polymer").bond)

    def work() -> None:
        with Transaction(cmd) as tx:
            tx.set_bonds("stick_radius", 0.15, "big and polymer")
        # The reset is part of the timed work, as the brief specifies, and it
        # returns each run to the same starting state.
        style_reset(quiet="1")

    seconds = median_seconds(work)
    print(f"set_bonds: median {seconds:.3f} s over {RUNS} runs ({n_bonds} bonds)")


def bench_copied_atom_records() -> None:
    cmd.delete("all")
    cmd.load("tests/data/1ubq.cif.gz", "u")
    style_chains("u", quiet="1")
    for i in range(COPIES):
        cmd.create(f"c{i}", "u")
    seconds = median_seconds(lambda: copied_atom_records(cmd, read_record(cmd)))
    print(f"copied_atom_records: median {seconds:.3f} s over {RUNS} runs ({COPIES} copies)")


bench_set_bonds()
bench_copied_atom_records()
