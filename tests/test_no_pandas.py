"""Census meta-test: no test module imports ``pandas``.

The project's data-processing stack is Polars only; ``pandas`` is forbidden
(AGENTS.md section 3). ``pandas-stubs`` was already dropped as a dependency
(commit ``bfa093f``), but nothing held the rule itself, so a stray
``import pandas`` in a test would have gone unnoticed. This module is that
census.

It is deliberately separate from the access-control sweep module
(``test_api_layering.py``), which is the walker this census is modelled on: one
module, one rule, the same non-vacuity floor.
"""

from __future__ import annotations

import ast
from pathlib import Path

_TESTS_DIR = Path(__file__).resolve().parent

# Anti-vacuity floor. The suite currently holds 91 ``.py`` files under
# ``tests/`` (88 root test modules, one each in ``tests/api/`` and
# ``tests/core/``, plus ``conftest.py``). The floor is set just below that so an
# empty or badly-scoped walk fails instead of passing silently, while ordinary
# growth never trips it.
_MIN_MODULES = 85


def _modules() -> list[Path]:
    """Return every ``.py`` file under ``tests/``, excluding ``__pycache__``."""
    return sorted(
        path
        for path in _TESTS_DIR.rglob("*.py")
        if "__pycache__" not in path.parts
    )


def _imports_pandas(path: Path) -> list[str]:
    """Return the offending import statements of one module, if any.

    Covers both ``import pandas`` / ``import pandas as pd`` and
    ``from pandas import ...`` / ``from pandas.something import ...`` by
    matching the first dotted segment of the imported name.
    """
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    offenders: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.split(".")[0] == "pandas":
                    offenders.append(f"{path.name}: import {alias.name}")
        elif isinstance(node, ast.ImportFrom):
            if (node.module or "").split(".")[0] == "pandas":
                offenders.append(f"{path.name}: from {node.module} import ...")
    return offenders


class TestNoPandasImports:
    """No test module may import pandas."""

    def test_no_test_module_imports_pandas(self) -> None:
        """Assert the rule: pandas is not imported anywhere under ``tests/``."""
        offenders: list[str] = []
        for path in _modules():
            offenders.extend(_imports_pandas(path))

        assert offenders == [], f"pandas is forbidden in tests: {offenders}"

    def test_the_census_covers_the_suite(self) -> None:
        """Anti-vacuity: fail if the walk ever comes back empty."""
        modules = _modules()
        assert len(modules) >= _MIN_MODULES, f"test census went empty: {modules}"
        assert any(path.name == "conftest.py" for path in modules)
