"""Guard: a test module must not import another test module.

A test module is not a library. Importing one couples the two modules' fixtures and collection, so
shared helpers belong in ``tests/support/``.
"""

import ast
from pathlib import Path

# The set only shrinks; it is empty once every shared helper lives in ``tests/support/``.
PENDING_SIBLING_IMPORTS = {
    ("unit/test_interactions_core.py", "test_interactions_polar"),
    ("unit/test_interactions_water_clash.py", "test_interactions_aromatic"),
    ("unit/test_interactions_water_clash.py", "test_interactions_hydrogens"),
    ("unit/test_interactions_water_clash.py", "test_interactions_metal"),
    ("unit/test_interactions_water_clash.py", "test_interactions_polar"),
    ("unit/test_interactions_water_clash.py", "test_interactions_sigma_pi"),
    ("unit/test_interactions_water_clash.py", "test_interactions_weak"),
    ("live/test_live_pymol_api.py", "test_live_interactions"),
}


def is_test_module(dotted):
    return dotted.rsplit(".", 1)[-1].startswith("test_")


def sibling_imports(root):
    """Every ``(file, module)`` pair where a ``test_*.py`` file under ``root`` imports a test module.

    :param root: Directory searched recursively for ``test_*.py`` files.
    :returns: Paths relative to ``root`` (POSIX form) paired with the imported module name.
    """
    found = set()
    for path in sorted(root.rglob("test_*.py")):
        rel = path.relative_to(root).as_posix()
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Import):
                found.update((rel, a.name) for a in node.names if is_test_module(a.name))
            elif isinstance(node, ast.ImportFrom):
                prefix = "." * node.level + (node.module or "")
                if node.module and is_test_module(node.module):
                    found.add((rel, prefix))
                else:
                    sep = "." if node.module else ""
                    found.update((rel, prefix + sep + a.name) for a in node.names if a.name.startswith("test_"))
    return found


def test_sibling_imports_finds_every_import_form(tmp_path):
    (tmp_path / "unit").mkdir()
    (tmp_path / "unit" / "test_fake.py").write_text(
        "import pytest\n"
        "import test_b\n"
        "from test_a import x\n"
        "from unit.test_c import y\n"
        "from unit import test_e\n"
        "from . import test_f\n"
        "from support.interactions import atom\n",
        encoding="utf-8",
    )
    (tmp_path / "unit" / "helper.py").write_text("from test_d import z\n", encoding="utf-8")
    assert sibling_imports(tmp_path) == {
        ("unit/test_fake.py", "test_a"),
        ("unit/test_fake.py", "test_b"),
        ("unit/test_fake.py", "unit.test_c"),
        ("unit/test_fake.py", "unit.test_e"),
        ("unit/test_fake.py", ".test_f"),
    }


def test_no_test_module_imports_a_sibling_test_module():
    assert sibling_imports(Path(__file__).resolve().parents[1]) == PENDING_SIBLING_IMPORTS
