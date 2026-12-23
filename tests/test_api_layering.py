"""Layering meta-tests: backend direct import direction and route SQL boundary.

AGENTS.md section 4 states API -> Service -> Repository, with no business logic
in routes. This pure-AST module pins both halves of that contract without
importing any ``mkobi`` module, so the bounded host checks run without the
application's ``libmagic`` dependency:

* route modules hold no raw SQL (no ``select``/``text``/``insert`` constructors,
  no ``.execute(...)``, no SQLAlchemy constructor imports);
* direct backend layer direction (direct imports only, never transitive):
  routes must not import ``mkobi.db``, services must not directly import
  ``mkobi.api`` or ``fastapi``, and repositories must not directly import
  ``mkobi.services`` or ``mkobi.api``;
* documented legitimate boundaries (the two route-to-repository debt edges, the
  ``api/deps.py`` DI composition root and the lazy enqueue/seeding imports) are
  recorded in ``tests/fixtures/static_quality_exceptions.json`` and matched
  against the observed edges, so an unlisted edge fails and a stale entry fails.

The one transaction pattern that is allowed and expected is the documented
request-boundary ``await db.commit()`` (SPEC3.17). It is not business logic: the
route opens the boundary, delegates the work to a service, and commits what the
service produced. ``test_commit_boundary_pattern_is_present`` asserts the pattern
is actually in the tree, so the allowance cannot silently become a dead branch
that shields a future raw-SQL import.
"""

from __future__ import annotations

import ast
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

_REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
_SOURCE_ROOT = _REPOSITORY_ROOT / "src"
_ROUTES_DIR = _SOURCE_ROOT / "mkobi" / "api" / "routes"
_SERVICES_DIR = _SOURCE_ROOT / "mkobi" / "services"
_REPOSITORIES_DIR = _SOURCE_ROOT / "mkobi" / "db" / "repositories"
_MANIFEST_PATH = (
    Path(__file__).resolve().parent / "fixtures" / ("static_quality_exceptions.json")
)

# Raw-SQL call names a route must never invoke directly. Attribute calls such as
# ``graph_repo.update(...)`` / ``graph_repo.delete(...)`` are repository calls,
# not SQL constructors, and are not in this set.
_FORBIDDEN_CALLS = frozenset({"select", "text", "insert", "execute"})

# Raw-SQL names a route must never import from SQLAlchemy.
_FORBIDDEN_SQL_IMPORTS = frozenset({"select", "text", "insert"})

_LAYER_GATE = "backend-layering"
_ROUTE_DB_RULE = "route-imports-db"
_DOCUMENTED_BOUNDARY_RULE = "documented-boundary"


@dataclass(frozen=True)
class _LayerRule:
    """One direct-only layer-direction rule over a source directory."""

    name: str
    directory: tuple[str, ...]
    forbidden_prefixes: tuple[str, ...]


_LAYER_RULES = (
    _LayerRule(
        name=_ROUTE_DB_RULE,
        directory=("mkobi", "api", "routes"),
        forbidden_prefixes=("mkobi.db",),
    ),
    _LayerRule(
        name="service-imports-api-or-fastapi",
        directory=("mkobi", "services"),
        forbidden_prefixes=("mkobi.api", "fastapi"),
    ),
    _LayerRule(
        name="repository-imports-services-or-api",
        directory=("mkobi", "db", "repositories"),
        forbidden_prefixes=("mkobi.services", "mkobi.api"),
    ),
)


@dataclass(frozen=True)
class _Edge:
    """One observed direct import edge that violates a layer rule."""

    rule: str
    path: str
    target: str


def _route_modules() -> list[Path]:
    """Return every route module under ``src/mkobi/api/routes``."""
    return sorted(p for p in _ROUTES_DIR.glob("*.py") if p.name != "__init__.py")


def _python_files(directory: Path) -> list[Path]:
    """Return every Python module under a directory, excluding bytecode caches."""
    if not directory.exists():
        return []
    return sorted(
        path for path in directory.rglob("*.py") if "__pycache__" not in path.parts
    )


def _module_name(path: Path, source_root: Path) -> str | None:
    """Resolve one file path to its dotted module name under ``source_root``."""
    try:
        relative = path.resolve().relative_to(source_root.resolve())
    except ValueError:
        return None
    parts = list(relative.with_suffix("").parts)
    if parts and parts[-1] == "__init__":
        parts.pop()
    return ".".join(parts)


def _package_parts(path: Path, module: str | None) -> list[str]:
    """Return the import package context for resolving relative imports."""
    if module is None:
        return []
    parts = module.split(".")
    if path.name == "__init__.py":
        return parts
    return parts[:-1]


def _resolved_from_base(node: ast.ImportFrom, package_parts: list[str]) -> str:
    """Resolve an ``ImportFrom`` base module, including relative imports."""
    base = node.module or ""
    if not node.level:
        return base
    keep = len(package_parts) - (node.level - 1)
    prefix = package_parts[:keep] if keep > 0 else []
    parts = [*prefix, *(base.split(".") if base else [])]
    return ".".join(part for part in parts if part)


def _matches_prefix(name: str, prefixes: tuple[str, ...]) -> bool:
    """Return True when ``name`` equals or descends from one forbidden prefix."""
    return any(name == prefix or name.startswith(f"{prefix}.") for prefix in prefixes)


def _direct_import_targets(path: Path, source_root: Path) -> set[str]:
    """Return every module/member target named by a module's direct imports."""
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    module = _module_name(path, source_root)
    package_parts = _package_parts(path, module)
    targets: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                targets.add(alias.name)
        elif isinstance(node, ast.ImportFrom):
            base = _resolved_from_base(node, package_parts)
            if base:
                targets.add(base)
            for alias in node.names:
                if alias.name != "*":
                    targets.add(f"{base}.{alias.name}" if base else alias.name)
    return targets


def _rule_edges(rule: _LayerRule, path: Path, source_root: Path) -> set[str]:
    """Return the direct import targets of one module that violate ``rule``."""
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    module = _module_name(path, source_root)
    package_parts = _package_parts(path, module)
    matched: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if _matches_prefix(alias.name, rule.forbidden_prefixes):
                    matched.add(alias.name)
        elif isinstance(node, ast.ImportFrom):
            base = _resolved_from_base(node, package_parts)
            if base and _matches_prefix(base, rule.forbidden_prefixes):
                matched.add(base)
                continue
            for alias in node.names:
                if alias.name == "*":
                    continue
                candidate = f"{base}.{alias.name}" if base else alias.name
                if _matches_prefix(candidate, rule.forbidden_prefixes):
                    matched.add(candidate)
    return matched


def _layer_violations(source_root: Path, repository_root: Path) -> set[_Edge]:
    """Return every direct forbidden import edge under the configured layers."""
    violations: set[_Edge] = set()
    for rule in _LAYER_RULES:
        directory = source_root.joinpath(*rule.directory)
        for path in _python_files(directory):
            relative = path.resolve().relative_to(repository_root.resolve()).as_posix()
            for target in _rule_edges(rule, path, source_root):
                violations.add(_Edge(rule=rule.name, path=relative, target=target))
    return violations


def _is_target_within(name: str, target: str) -> bool:
    """Return True when ``name`` equals or descends from the declared target."""
    return name == target or name.startswith(f"{target}.")


def _layer_manifest_problems(
    repository_root: Path,
    source_root: Path,
    entries: Sequence[Mapping[str, Any]],
) -> list[str]:
    """Compare observed layer edges with the manifest's backend-layering entries.

    Violations absent from the manifest fail, manifest exception entries that do
    not match an observed violation fail as stale, and every documented boundary
    entry must still name a real direct import edge.
    """
    violations = _layer_violations(source_root, repository_root)
    gate_entries = [entry for entry in entries if entry.get("gate") == _LAYER_GATE]
    problems: list[str] = []
    exception_entries: list[Mapping[str, Any]] = []
    boundary_entries: list[Mapping[str, Any]] = []
    for entry in gate_entries:
        rule = entry.get("rule")
        path = entry.get("path")
        target = entry.get("target")
        if not all(isinstance(value, str) and value for value in (rule, path, target)):
            problems.append(f"malformed backend-layering entry: {entry!r}")
            continue
        if rule == _DOCUMENTED_BOUNDARY_RULE:
            boundary_entries.append(entry)
        else:
            exception_entries.append(entry)

    for edge in sorted(
        violations, key=lambda item: (item.rule, item.path, item.target)
    ):
        matched = any(
            entry.get("rule") == edge.rule
            and entry.get("path") == edge.path
            and isinstance(entry.get("target"), str)
            and _is_target_within(edge.target, str(entry["target"]))
            for entry in exception_entries
        )
        if not matched:
            problems.append(
                "unlisted backend-layering violation: "
                f"{edge.rule} {edge.path} -> {edge.target}"
            )

    for entry in exception_entries:
        rule = str(entry["rule"])
        path = str(entry["path"])
        target = str(entry["target"])
        matched = any(
            edge.rule == rule
            and edge.path == path
            and _is_target_within(edge.target, target)
            for edge in violations
        )
        if not matched:
            problems.append(
                f"stale backend-layering exception: {rule} {path} -> {target}"
            )

    for entry in boundary_entries:
        path = str(entry["path"])
        target = str(entry["target"])
        boundary_path = repository_root / path
        if not boundary_path.is_file():
            problems.append(
                f"stale documented boundary: {path} does not exist (target {target})"
            )
            continue
        imports = _direct_import_targets(boundary_path, source_root)
        if not any(_is_target_within(name, target) for name in imports):
            problems.append(
                f"stale documented boundary: {path} no longer imports {target}"
            )
    return problems


def _load_manifest_entries() -> list[dict[str, Any]]:
    """Load the raw entries of the committed static-quality exception manifest."""
    document = json.loads(_MANIFEST_PATH.read_text(encoding="utf-8"))
    entries = document["entries"]
    assert isinstance(entries, list)
    return entries


class TestRoutesHoldNoRawSql:
    """No route module builds or runs raw SQL."""

    def test_no_route_module_calls_raw_sql(self) -> None:
        """Assert the layering rule: routes never build or execute raw SQL."""
        offenders: list[str] = []
        for path in _route_modules():
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            for node in ast.walk(tree):
                if isinstance(node, ast.Call):
                    name = _call_name(node.func)
                    if name in _FORBIDDEN_CALLS:
                        offenders.append(f"{path.name}:{node.lineno}: {name}(...)")

        assert offenders == [], (
            "Route modules must not build or execute raw SQL; that belongs in "
            f"the repository layer. Offenders: {offenders}"
        )

    def test_no_route_module_imports_raw_sql_constructors(self) -> None:
        """A route must not import ``select``/``text``/``insert`` from SQLAlchemy."""
        offenders: list[str] = []
        for path in _route_modules():
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            for node in ast.walk(tree):
                if isinstance(node, ast.ImportFrom):
                    module = node.module or ""
                    if not module.startswith("sqlalchemy"):
                        continue
                    for alias in node.names:
                        if alias.name in _FORBIDDEN_SQL_IMPORTS:
                            offenders.append(
                                f"{path.name}: from {module} import {alias.name}"
                            )

        assert offenders == [], (
            "Route modules must not import SQL constructors; use a repository. "
            f"Offenders: {offenders}"
        )

    def test_the_census_covers_every_route_module(self) -> None:
        """Anti-vacuity: fail if the route set ever comes back empty."""
        modules = _route_modules()
        assert len(modules) >= 10, f"route census went empty: {modules}"
        assert any(p.name == "dashboards_crud.py" for p in modules)
        assert any(p.name == "ingestion_batches.py" for p in modules)


class TestBackendLayerDirection:
    """Direct-only backend layer direction and its owned exceptions."""

    def test_layer_direction_rules_are_clean_under_the_manifest(self) -> None:
        """The repository satisfies every direct layer rule plus documented debts."""
        problems = _layer_manifest_problems(
            _REPOSITORY_ROOT, _SOURCE_ROOT, _load_manifest_entries()
        )
        assert problems == [], problems

    def test_the_layer_census_is_not_vacuous(self) -> None:
        """Anti-vacuity floors for every scanned layer directory."""
        routes = _route_modules()
        services = _python_files(_SERVICES_DIR)
        repositories = _python_files(_REPOSITORIES_DIR)
        assert len(routes) >= 10, routes
        assert len(services) >= 10, services
        assert len(repositories) >= 10, repositories
        assert any(path.name == "file_processing.py" for path in services)
        assert any(path.name == "dashboard_query_repo.py" for path in repositories)

    def test_manifest_records_the_two_reviewed_route_debt_edges(self) -> None:
        """The two accepted route-to-repository debts stay explicit in the manifest."""
        route_entries = {
            (entry.get("path"), entry.get("target"))
            for entry in _load_manifest_entries()
            if entry.get("gate") == _LAYER_GATE and entry.get("rule") == _ROUTE_DB_RULE
        }
        assert route_entries == {
            (
                "src/mkobi/api/routes/admin.py",
                "mkobi.db.repositories.registration_request_repo",
            ),
            (
                "src/mkobi/api/routes/auth.py",
                "mkobi.db.repositories.user_repo",
            ),
        }

    def test_injected_direct_imports_fail_without_manifest_entries(
        self, tmp_path: Path
    ) -> None:
        """Negative control: each direct forbidden edge fails on a temp mini-tree."""
        source_root = tmp_path / "src"
        _write_module(
            tmp_path,
            "src/mkobi/api/routes/bad_route.py",
            "from mkobi.db.repositories.user_repo import UserRepository\n",
        )
        _write_module(
            tmp_path,
            "src/mkobi/services/bad_service.py",
            "import fastapi\nfrom mkobi.api import deps\n",
        )
        _write_module(
            tmp_path,
            "src/mkobi/db/repositories/bad_repo.py",
            "from mkobi.services import auth_service\nfrom mkobi.api.routes import auth\n",
        )
        violations = _layer_violations(source_root, tmp_path)
        assert {(edge.rule, edge.path, edge.target) for edge in violations} == {
            (
                "route-imports-db",
                "src/mkobi/api/routes/bad_route.py",
                "mkobi.db.repositories.user_repo",
            ),
            (
                "service-imports-api-or-fastapi",
                "src/mkobi/services/bad_service.py",
                "fastapi",
            ),
            (
                "service-imports-api-or-fastapi",
                "src/mkobi/services/bad_service.py",
                "mkobi.api",
            ),
            (
                "repository-imports-services-or-api",
                "src/mkobi/db/repositories/bad_repo.py",
                "mkobi.services",
            ),
            (
                "repository-imports-services-or-api",
                "src/mkobi/db/repositories/bad_repo.py",
                "mkobi.api.routes",
            ),
        }
        problems = _layer_manifest_problems(tmp_path, source_root, [])
        assert len(problems) == 5
        assert all(
            problem.startswith("unlisted backend-layering violation")
            for problem in problems
        )

    def test_matching_manifest_entries_accept_edges_and_stale_entries_fail(
        self, tmp_path: Path
    ) -> None:
        """Negative control: an observed edge can be owned; removing it makes the entry stale."""
        source_root = tmp_path / "src"
        route_rel = "src/mkobi/api/routes/owned.py"
        _write_module(
            tmp_path,
            route_rel,
            "from mkobi.db.repositories.user_repo import UserRepository\n",
        )
        entries = [
            {
                "gate": _LAYER_GATE,
                "rule": _ROUTE_DB_RULE,
                "path": route_rel,
                "target": "mkobi.db.repositories.user_repo",
                "owner": "test",
                "rationale": "fixture",
                "reentry": {"condition": "remove", "expires": "2099-01-01"},
            }
        ]
        assert _layer_manifest_problems(tmp_path, source_root, entries) == []

        # The exception is now stale once the observed edge disappears.
        _write_module(tmp_path, route_rel, "from mkobi.api import deps\n")
        problems = _layer_manifest_problems(tmp_path, source_root, entries)
        assert problems == [
            "stale backend-layering exception: "
            f"{_ROUTE_DB_RULE} {route_rel} -> mkobi.db.repositories.user_repo"
        ]

    def test_documented_boundary_must_still_name_a_real_edge(
        self, tmp_path: Path
    ) -> None:
        """Negative control: a documented boundary entry is stale when its import is gone."""
        source_root = tmp_path / "src"
        _write_module(
            tmp_path,
            "src/mkobi/services/worker_call.py",
            "def enqueue():\n    from mkobi.workers.data_worker import run\n",
        )
        entries = [
            {
                "gate": _LAYER_GATE,
                "rule": _DOCUMENTED_BOUNDARY_RULE,
                "path": "src/mkobi/services/worker_call.py",
                "target": "mkobi.workers.data_worker",
                "owner": "test",
                "rationale": "fixture",
                "reentry": {"condition": "remove", "expires": "2099-01-01"},
            }
        ]
        assert _layer_manifest_problems(tmp_path, source_root, entries) == []

        _write_module(tmp_path, "src/mkobi/services/worker_call.py", "pass\n")
        assert _layer_manifest_problems(tmp_path, source_root, entries) == [
            "stale documented boundary: "
            "src/mkobi/services/worker_call.py no longer imports mkobi.workers.data_worker"
        ]

        _write_module(tmp_path, "src/mkobi/services/worker_call.py", "pass\n")
        missing_entries = [
            {
                **entries[0],
                "path": "src/mkobi/services/missing.py",
            }
        ]
        assert _layer_manifest_problems(tmp_path, source_root, missing_entries) == [
            "stale documented boundary: "
            "src/mkobi/services/missing.py does not exist "
            "(target mkobi.workers.data_worker)"
        ]

    def test_direct_only_rules_ignore_transitive_imports(self, tmp_path: Path) -> None:
        """Negative control: indirect paths through DI and utils are not violations."""
        source_root = tmp_path / "src"
        _write_module(
            tmp_path,
            "src/mkobi/api/routes/good_route.py",
            "from mkobi.api import deps\n",
        )
        _write_module(
            tmp_path,
            "src/mkobi/api/deps.py",
            "from mkobi.db.repositories.user_repo import UserRepository\n"
            "from mkobi.services import auth_service\n",
        )
        _write_module(
            tmp_path,
            "src/mkobi/services/good_service.py",
            "from mkobi.utils import helper\n",
        )
        _write_module(
            tmp_path,
            "src/mkobi/utils/helper.py",
            "import fastapi\nfrom mkobi.db import models\n",
        )
        assert _layer_violations(source_root, tmp_path) == set()
        assert _layer_manifest_problems(tmp_path, source_root, []) == []


class TestRequestBoundaryCommitIsAllowed:
    """``await db.commit()`` is the documented request-boundary pattern."""

    def test_commit_boundary_pattern_is_present(self) -> None:
        """The allowed pattern exists, so the allowance is not a dead branch.

        If routes stopped committing, the exemption above would protect nothing
        and a later raw-SQL import could hide behind it. Asserting at least one
        route still commits keeps the allowance load-bearing.
        """
        committing = [
            path.name
            for path in _route_modules()
            if any(
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr == "commit"
                for node in ast.walk(
                    ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
                )
            )
        ]
        assert committing, "no route commits at the request boundary (SPEC3.17)"


def _write_module(repository_root: Path, relative: str, source: str) -> Path:
    """Create one temporary Python module for a negative-control fixture."""
    path = repository_root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(source, encoding="utf-8")
    return path


def _call_name(func: ast.expr) -> str | None:
    """Return the terminal name of a call target, or None for complex targets.

    ``select(...)`` yields ``select``; ``db.execute(...)`` yields ``execute``;
    ``graph_repo.update(...)`` yields ``update`` (a repository call, not SQL).
    """
    if isinstance(func, ast.Name):
        return func.id
    if isinstance(func, ast.Attribute):
        return func.attr
    return None
