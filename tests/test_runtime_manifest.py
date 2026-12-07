"""Pins the runtime dependency manifest against the real import graph.

``EXT-014`` found six distributions declared as runtime dependencies that no
module under ``src/`` imports: ``plotly``, ``httpx``, ``requests``, ``asgiref``,
``pyjwt`` and ``tenacity``. Each one forced an install in production images that
``uv sync --frozen --no-dev`` only pays for because the manifest says so.

The dispositions pinned here:

- The six are gone from ``[project].dependencies``.
- ``httpx`` is a **test-tier** contract: tests import it directly and it is not a
  ``testcontainers`` transitive, so it moved to the dev group.
- ``requests`` stays reachable transitively through
  ``dev testcontainers -> docker -> requests``; it is not declared in ``dev``.
- ``python-jose`` stays: ``jose`` is the JWT library the application imports.

The import scan is intentionally a line-start regex with a fixed import-name
list, not a general distribution-to-import resolver: it mirrors the audit that
produced the finding, so a re-added distribution with a real importer fails here
instead of silently re-entering the runtime inventory.
"""

import re
import tomllib
from pathlib import Path
from typing import Any

_REPO_ROOT = Path(__file__).resolve().parents[1]
_PYPROJECT_PATH = _REPO_ROOT / "pyproject.toml"
_SRC_DIR = _REPO_ROOT / "src"

# The six runtime declarations ``EXT-014`` removed.
_REMOVED_DISTRIBUTIONS = (
    "asgiref",
    "httpx",
    "plotly",
    "pyjwt",
    "requests",
    "tenacity",
)

# The module names those distributions would supply if anything imported them.
# ``jwt`` is PyJWT's import name; ``jose`` (python-jose) stays in the runtime set.
_REMOVED_IMPORT_NAMES = (
    "httpx",
    "requests",
    "asgiref",
    "jwt",
    "plotly",
    "tenacity",
)

_FORBIDDEN_IMPORT_PATTERN = re.compile(
    r"^\s*(?:import|from)\s+(?:" + "|".join(_REMOVED_IMPORT_NAMES) + r")\b",
    re.MULTILINE,
)

_DISTRIBUTION_NAME_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")


def _load_pyproject() -> dict[str, Any]:
    """Parse the repository ``pyproject.toml``."""
    return tomllib.loads(_PYPROJECT_PATH.read_text(encoding="utf-8"))


def _distribution_name(requirement: str) -> str:
    """Return the normalized distribution name of a PEP 508 requirement."""
    match = _DISTRIBUTION_NAME_PATTERN.search(requirement)
    if match is None:  # pragma: no cover - malformed manifest entry
        raise ValueError(f"not a requirement string: {requirement!r}")
    return match.group(0).lower().replace("_", "-")


def _runtime_distributions() -> set[str]:
    """Return the normalized names declared in ``[project].dependencies``."""
    pyproject = _load_pyproject()
    return {_distribution_name(entry) for entry in pyproject["project"]["dependencies"]}


def _dev_distributions() -> set[str]:
    """Return the normalized names declared in ``[dependency-groups].dev``."""
    pyproject = _load_pyproject()
    return {
        _distribution_name(entry)
        for entry in pyproject["dependency-groups"]["dev"]
    }


class TestRuntimeManifest:
    """The runtime manifest declares only what ``src/`` actually imports."""

    def test_removed_distributions_are_absent_from_runtime_dependencies(self) -> None:
        declared = _runtime_distributions()
        offenders = sorted(set(_REMOVED_DISTRIBUTIONS) & declared)
        assert offenders == [], (
            "These distributions must stay out of [project].dependencies; they "
            f"have no src/ importer: {offenders}"
        )

    def test_used_jwt_library_is_retained(self) -> None:
        # ``mkobi.core.security`` imports ``jose``; python-jose stays runtime.
        assert "python-jose" in _runtime_distributions()

    def test_httpx_is_a_dev_dependency(self) -> None:
        # Tests import ``httpx`` directly and no dev tool brings it transitively.
        assert "httpx" in _dev_distributions()

    def test_no_src_module_imports_a_removed_distribution(self) -> None:
        offenders: list[str] = []
        for path in sorted(_SRC_DIR.rglob("*.py")):
            source = path.read_text(encoding="utf-8")
            for match in _FORBIDDEN_IMPORT_PATTERN.finditer(source):
                location = path.relative_to(_SRC_DIR).as_posix()
                offenders.append(f"{location}: {match.group(0).strip()}")

        assert offenders == [], (
            "src/ must not import a removed runtime distribution; re-add the "
            f"declaration instead of leaving the import unsatisfied: {offenders}"
        )
