"""Pure-AST architecture hygiene census and exception-manifest enforcement.

This module is the callable hygiene gate for signals that existing lint and
tests do not cover. It imports no ``mkobi`` module and parses source text with
``ast`` and ``tomllib`` only, so it runs on the bounded host path:

* unimported-module census over ``src/mkobi`` (static imports plus dynamic
  string references and documented entrypoints);
* zero-reference top-level symbol census over ``src/mkobi`` (top-level
  functions/classes not decorated, counted by AST identifier occurrences across
  source, tests, alembic and tools);
* declared-dependency census over ``pyproject.toml`` ``[project].dependencies``
  with an explicit distribution-to-module map and owned implicit-use
  exceptions.

Every finding and every documented boundary is compared with the single
committed manifest ``tests/fixtures/static_quality_exceptions.json``. The gate
fails on unlisted violations, stale or unmatched entries, malformed entries,
missing metadata and expired re-entry. The manifest schema and expiry for every
gate are validated here; backend layer matching is enforced by
``tests/test_api_layering.py`` and frontend tool outcomes are compared by the
canonical static-quality command that runs knip and jscpd.
"""

from __future__ import annotations

import ast
import json
import re
import tomllib
from collections import Counter
from collections.abc import Iterable, Sequence
from datetime import date
from pathlib import Path
from typing import Any, cast

_REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
_SOURCE_ROOT = _REPOSITORY_ROOT / "src"
_MANIFEST_PATH = (
    Path(__file__).resolve().parent / "fixtures" / "static_quality_exceptions.json"
)
_SCAN_DIRECTORIES = ("src", "tests", "alembic", ".ai/tools")

#: Modules loaded by an external process without a repository import statement.
_ENTRYPOINT_MODULES = frozenset({
    "mkobi.main",
    "mkobi.app",
    "mkobi.startup",
    "mkobi.queue_exporter",
    "mkobi.rq_worker_wrapper",
    "mkobi.dashboard_packages.__main__",
})

_MIN_SOURCE_MODULES = 150
_MIN_DECLARED_DEPENDENCIES = 10

_WORD = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_MODULE_OR_DISTRIBUTION = re.compile(r"[A-Za-z0-9_][A-Za-z0-9._-]*\Z")
_DISTRIBUTION = re.compile(r"^\s*([A-Za-z0-9][A-Za-z0-9._-]*)")
_FINGERPRINT = re.compile(r"[0-9a-f]{16}")
_DOTTED_MKOBI_REFERENCE = re.compile(r"\bmkobi(?:\.[A-Za-z_][A-Za-z0-9_]*)+\b")
_FROM_MKOBI_IMPORT = re.compile(
    r"^\s*from\s+(mkobi(?:\.[A-Za-z_][A-Za-z0-9_]*)*)\s+import\b", re.MULTILINE
)
_IMPORT_MKOBI = re.compile(
    r"^\s*import\s+"
    r"((?:mkobi(?:\.[A-Za-z_][A-Za-z0-9_]*)?)(?:\s*,\s*mkobi(?:\.[A-Za-z_][A-Za-z0-9_]*)?)*)",
    re.MULTILINE,
)

_LAYER_GATE = "backend-layering"
_HYGIENE_GATE = "architecture-hygiene"
_DEPENDENCY_GATE = "dependency-declaration-census"
_FRONTEND_GATE = "frontend-static-quality"

_ALLOWED_RULES: dict[str, frozenset[str]] = {
    _LAYER_GATE: frozenset({"route-imports-db", "documented-boundary"}),
    _HYGIENE_GATE: frozenset({"unimported-module", "zero-reference-symbol"}),
    _DEPENDENCY_GATE: frozenset({"unused-python-dependency"}),
    _FRONTEND_GATE: frozenset({"knip-unused-file", "jscpd-clone-pair"}),
}

_REQUIRED_TARGET_FIELDS: dict[tuple[str, str], tuple[str, ...]] = {
    (_LAYER_GATE, "route-imports-db"): ("path", "target"),
    (_LAYER_GATE, "documented-boundary"): ("path", "target"),
    (_HYGIENE_GATE, "unimported-module"): ("path", "module"),
    (_HYGIENE_GATE, "zero-reference-symbol"): ("path", "target"),
    (_DEPENDENCY_GATE, "unused-python-dependency"): ("module",),
    (_FRONTEND_GATE, "knip-unused-file"): ("path",),
    (_FRONTEND_GATE, "jscpd-clone-pair"): ("fingerprint", "paths"),
}

#: Explicit distribution -> import-name mapping for differing names. Any
#: distribution not listed falls back to its normalized name with hyphens
#: replaced by underscores.
_DISTRIBUTION_MODULES: dict[str, tuple[str, ...]] = {
    "email-validator": ("email_validator",),
    "pydantic-settings": ("pydantic_settings",),
    "python-jose": ("jose",),
    "python-magic": ("magic",),
    "python-multipart": ("multipart",),
}


# ---------------------------------------------------------------------------
# Source discovery and AST helpers
# ---------------------------------------------------------------------------


def _python_files(root: Path) -> list[Path]:
    """Return every Python module under ``root``, excluding bytecode caches."""
    if not root.exists():
        return []
    return sorted(
        path for path in root.rglob("*.py") if "__pycache__" not in path.parts
    )


def _is_relative_to(path: Path, root: Path) -> bool:
    """Return whether ``path`` is inside ``root``."""
    try:
        path.resolve().relative_to(root.resolve())
    except ValueError:
        return False
    return True


def _scan_files(repository_root: Path) -> list[Path]:
    """Return every Python file in the census scan roots."""
    files: set[Path] = set()
    for name in _SCAN_DIRECTORIES:
        files.update(_python_files(repository_root / name))
    return sorted(files, key=lambda path: path.as_posix())


def _parse(path: Path) -> ast.Module | None:
    """Parse one Python module, returning None when it cannot be read as Python."""
    try:
        return ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    except (SyntaxError, UnicodeDecodeError):
        return None


def _module_name(path: Path, base: Path) -> str | None:
    """Derive the dotted module name for a file relative to ``base``."""
    try:
        relative = path.resolve().relative_to(base.resolve())
    except ValueError:
        return None
    parts = list(relative.with_suffix("").parts)
    if parts and parts[-1] == "__init__":
        parts.pop()
    return ".".join(parts)


def _imported_names(tree: ast.Module, path: Path, module: str | None) -> set[str]:
    """Return every module/member name named by a module's import statements."""
    names: set[str] = set()
    package_parts: list[str] = []
    if module:
        package_parts = (
            module.split(".") if path.name == "__init__.py" else module.split(".")[:-1]
        )
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                names.add(alias.name)
        elif isinstance(node, ast.ImportFrom):
            base = node.module or ""
            if node.level:
                keep = len(package_parts) - (node.level - 1)
                prefix = package_parts[:keep] if keep > 0 else []
                parts = [*prefix, *(base.split(".") if base else [])]
                base = ".".join(part for part in parts if part)
            if base:
                names.add(base)
            for alias in node.names:
                if alias.name != "*":
                    names.add(f"{base}.{alias.name}" if base else alias.name)
    return names


def _import_prefixes(names: Iterable[str]) -> set[str]:
    """Return every dotted prefix of the given import names."""
    prefixes: set[str] = set()
    for name in names:
        parts = name.split(".")
        for index in range(1, len(parts) + 1):
            prefixes.add(".".join(parts[:index]))
    return prefixes


def _regex_first_party_imports(text: str) -> set[str]:
    """Extract first-party import targets from a reference-corpus file's text.

    Only the reference corpus (tests, alembic, tools) is scanned this way: the
    production source is parsed with ``ast`` for definitions and imports. The
    scan is deliberately conservative and records both the base module and any
    member tokens of a ``from mkobi... import ...`` statement.
    """
    names: set[str] = set()
    for match in _FROM_MKOBI_IMPORT.finditer(text):
        base = match.group(1)
        names.add(base)
        cursor = match.end()
        depth = 0
        while cursor < len(text):
            character = text[cursor]
            if character == "(":
                depth += 1
            elif character == ")":
                if depth == 0:
                    break
                depth -= 1
            elif character == "\n" and depth == 0:
                break
            elif character == "#" and depth == 0:
                newline = text.find("\n", cursor)
                if newline == -1:
                    break
                cursor = newline
                continue
            cursor += 1
        statement = text[match.end() : cursor]
        for word in _WORD.findall(statement):
            if word not in {"import", "as"}:
                names.add(f"{base}.{word}")
    for match in _IMPORT_MKOBI.finditer(text):
        for part in match.group(1).split(","):
            candidate = part.strip()
            if candidate:
                names.add(candidate)
    return names


class _Corpus:
    """One parsed view of the census corpus, built once per check.

    Production source files are parsed with ``ast`` for definitions, imports and
    direct dependency bindings. Reference-corpus files (tests, alembic, tools)
    contribute identifier tokens and first-party import mentions through a
    textual scan, which keeps the bounded host check fast while still treating
    every test/tool reference as a use.
    """

    def __init__(self, repository_root: Path) -> None:
        self.repository_root = repository_root
        self.files = _scan_files(repository_root)
        self.source_trees: dict[Path, ast.Module] = {}
        self.imported_names: set[str] = set()
        self.dynamic_references: set[str] = set()
        self.identifier_counts: Counter[str] = Counter()
        self.source_imports: set[str] = set()
        source_root = repository_root / "src"
        for path in self.files:
            try:
                text = path.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                text = path.read_text(encoding="utf-8", errors="ignore")
            self.identifier_counts.update(_WORD.findall(text))
            self.dynamic_references.update(_DOTTED_MKOBI_REFERENCE.findall(text))
            if _is_relative_to(path, source_root):
                tree = _parse(path)
                if tree is None:
                    continue
                self.source_trees[path] = tree
                module = _module_name(path, source_root)
                self.imported_names.update(_imported_names(tree, path, module))
                self._collect_source_imports(tree)
            else:
                self.imported_names.update(_regex_first_party_imports(text))

    def _collect_source_imports(self, tree: ast.Module) -> None:
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    self.source_imports.add(alias.name.split(".")[0])
            elif isinstance(node, ast.ImportFrom) and not node.level:
                module = node.module or ""
                if module:
                    self.source_imports.add(module.split(".")[0])


def _unimported_module_candidates(
    repository_root: Path, corpus: _Corpus | None = None
) -> list[tuple[str, str]]:
    """Return ``(module, repo-relative path)`` for unimported source modules."""
    corpus = corpus or _Corpus(repository_root)
    source_root = repository_root / "src"
    modules: dict[str, Path] = {}
    for path in _python_files(source_root):
        name = _module_name(path, source_root)
        if name is not None:
            modules[name] = path
    imported = _import_prefixes(corpus.imported_names)
    dynamic = _import_prefixes(corpus.dynamic_references)
    candidates: list[tuple[str, str]] = []
    for name, path in sorted(modules.items()):
        if name in _ENTRYPOINT_MODULES or name in imported or name in dynamic:
            continue
        relative = path.resolve().relative_to(repository_root.resolve()).as_posix()
        candidates.append((name, relative))
    return candidates


def _zero_reference_symbols(
    repository_root: Path, corpus: _Corpus | None = None
) -> list[tuple[str, str]]:
    """Return ``(repo-relative path, symbol)`` for zero-reference top-level defs."""
    corpus = corpus or _Corpus(repository_root)
    candidates: list[tuple[str, str]] = []
    for path, tree in sorted(
        corpus.source_trees.items(), key=lambda item: item[0].as_posix()
    ):
        relative = path.resolve().relative_to(repository_root.resolve()).as_posix()
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                if node.decorator_list:
                    continue
                if corpus.identifier_counts[node.name] <= 1:
                    candidates.append((relative, node.name))
    return sorted(candidates)


def _normalize_distribution(name: str) -> str:
    """Normalize a distribution name with PEP 503 canonical spelling."""
    return re.sub(r"[-_.]+", "-", name).strip().lower()


def _module_candidates(distribution: str) -> tuple[str, ...]:
    """Map a canonical distribution name to its top-level import name(s)."""
    explicit = _DISTRIBUTION_MODULES.get(distribution)
    if explicit is not None:
        return explicit
    return (distribution.replace("-", "_"),)


def _declared_runtime_dependencies(repository_root: Path) -> list[str]:
    """Return canonical runtime dependency names declared in pyproject.toml."""
    document = tomllib.loads(
        (repository_root / "pyproject.toml").read_text(encoding="utf-8")
    )
    raw = document.get("project", {}).get("dependencies", [])
    declared: list[str] = []
    for requirement in raw:
        match = _DISTRIBUTION.match(str(requirement))
        if match:
            declared.append(_normalize_distribution(match.group(1)))
    return declared


def _unused_python_dependencies(
    repository_root: Path, corpus: _Corpus | None = None
) -> list[str]:
    """Return declared runtime distributions not statically imported by source."""
    corpus = corpus or _Corpus(repository_root)
    imported = corpus.source_imports
    unused: list[str] = []
    for distribution in _declared_runtime_dependencies(repository_root):
        modules = _module_candidates(distribution)
        if not any(module.split(".")[0] in imported for module in modules):
            unused.append(distribution)
    return sorted(unused)


# ---------------------------------------------------------------------------
# Manifest validation and matching
# ---------------------------------------------------------------------------


def _load_manifest(repository_root: Path) -> dict[str, Any]:
    """Load the committed static-quality exception manifest."""
    return cast(
        dict[str, Any],
        json.loads(
            (
                repository_root
                / "tests"
                / "fixtures"
                / "static_quality_exceptions.json"
            ).read_text(encoding="utf-8")
        ),
    )


def _manifest_entries(document: object) -> list[Any]:
    """Return the manifest entries list, or an empty list for malformed input."""
    if not isinstance(document, dict):
        return []
    entries = document.get("entries")
    return list(entries) if isinstance(entries, list) else []


MappingLike = dict[str, Any]


def _non_empty_text(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _safe_relative_path(value: str) -> bool:
    if not value or value.startswith("/") or value.startswith("\\"):
        return False
    parts = value.replace("\\", "/").split("/")
    return all(part not in {"", ".", ".."} for part in parts)


def _reentry_problems(entry: MappingLike, today: date, label: str) -> list[str]:
    reentry = entry.get("reentry")
    if not isinstance(reentry, dict):
        return [f"{label}: missing reentry metadata"]
    problems: list[str] = []
    if not _non_empty_text(reentry.get("condition")):
        problems.append(f"{label}: reentry.condition must be a non-empty string")
    expires = reentry.get("expires")
    if not _non_empty_text(expires):
        problems.append(f"{label}: reentry.expires must be an ISO date")
    else:
        try:
            expiry = date.fromisoformat(str(expires))
        except ValueError:
            problems.append(f"{label}: reentry.expires is not an ISO date: {expires!r}")
        else:
            if expiry < today:
                problems.append(
                    f"{label}: expired re-entry on {expires} (today {today.isoformat()})"
                )
    return problems


def _entry_identity(entry: MappingLike) -> tuple[object, ...]:
    paths = entry.get("paths")
    path_tuple = tuple(str(path) for path in paths) if isinstance(paths, list) else ()
    return (
        entry.get("gate"),
        entry.get("rule"),
        entry.get("path"),
        entry.get("module"),
        entry.get("target"),
        entry.get("fingerprint"),
        path_tuple,
    )


def _manifest_schema_problems(
    entries: Sequence[Any], repository_root: Path, today: date
) -> list[str]:
    """Validate every manifest entry's metadata, target, expiry and uniqueness."""
    problems: list[str] = []
    seen_identities: set[tuple[object, ...]] = set()
    for index, raw_entry in enumerate(entries):
        label = f"entry[{index}]"
        if not isinstance(raw_entry, dict):
            problems.append(f"{label}: must be a JSON object")
            continue
        entry: MappingLike = raw_entry
        for field in ("gate", "rule", "owner", "rationale", "reentry"):
            if field not in entry:
                problems.append(f"{label}: missing required field {field!r}")
        if not _non_empty_text(entry.get("owner")):
            problems.append(f"{label}: owner must be a non-empty string")
        if not _non_empty_text(entry.get("rationale")):
            problems.append(f"{label}: rationale must be a non-empty string")
        problems.extend(_reentry_problems(entry, today, label))

        gate = entry.get("gate")
        rule = entry.get("rule")
        if gate not in _ALLOWED_RULES:
            problems.append(f"{label}: unknown gate {gate!r}")
            continue
        if not isinstance(rule, str) or rule not in _ALLOWED_RULES[gate]:
            problems.append(f"{label}: unknown rule {rule!r} for gate {gate!r}")
            continue

        required_fields = _REQUIRED_TARGET_FIELDS[(gate, rule)]
        for field in required_fields:
            value = entry.get(field)
            if field == "paths":
                if (
                    not isinstance(value, list)
                    or not 1 <= len(value) <= 2
                    or not all(_non_empty_text(item) for item in value)
                ):
                    problems.append(
                        f"{label}: paths must list one or two non-empty relative paths"
                    )
                    continue
                for item in value:
                    if not _safe_relative_path(item):
                        problems.append(f"{label}: unsafe path {item!r}")
                    elif not (repository_root / item).is_file():
                        problems.append(f"{label}: path does not exist: {item}")
                continue
            if not _non_empty_text(value):
                problems.append(
                    f"{label}: {field} must be a non-empty string for {gate}/{rule}"
                )
                continue
            if field == "path":
                if not _safe_relative_path(str(value)):
                    problems.append(f"{label}: unsafe path {value!r}")
                elif not (repository_root / str(value)).is_file():
                    problems.append(f"{label}: path does not exist: {value}")
            if field == "fingerprint" and not _FINGERPRINT.fullmatch(str(value)):
                problems.append(
                    f"{label}: fingerprint must be 16 lowercase hex characters"
                )
            if field == "module" and not _MODULE_OR_DISTRIBUTION.fullmatch(str(value)):
                problems.append(
                    f"{label}: module must be a dotted/package name: {value!r}"
                )

        identity = _entry_identity(entry)
        if identity in seen_identities:
            problems.append(f"{label}: duplicate manifest entry {identity!r}")
        seen_identities.add(identity)
    return problems


def _exception_pairs(
    entries: Sequence[Any],
    *,
    gate: str,
    rule: str,
    fields: tuple[str, str],
) -> set[tuple[str, str]]:
    """Collect ``(field1, field2)`` identities for one gate/rule."""
    pairs: set[tuple[str, str]] = set()
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        if entry.get("gate") != gate or entry.get("rule") != rule:
            continue
        first = entry.get(fields[0])
        second = entry.get(fields[1])
        if isinstance(first, str) and isinstance(second, str):
            pairs.add((first, second))
    return pairs


def _census_manifest_problems(
    repository_root: Path,
    entries: Sequence[Any],
    today: date,
) -> list[str]:
    """Run every hygiene census and compare observed findings with the manifest."""
    problems = _manifest_schema_problems(entries, repository_root, today)
    corpus = _Corpus(repository_root)

    unimported = _exception_pairs(
        entries,
        gate=_HYGIENE_GATE,
        rule="unimported-module",
        fields=("module", "path"),
    )
    observed_unimported = set(_unimported_module_candidates(repository_root, corpus))
    for module, path in sorted(observed_unimported - unimported):
        problems.append(f"unlisted unimported module: {module} ({path})")
    for module, path in sorted(unimported - observed_unimported):
        problems.append(f"stale unimported-module exception: {module} ({path})")

    symbols = _exception_pairs(
        entries,
        gate=_HYGIENE_GATE,
        rule="zero-reference-symbol",
        fields=("path", "target"),
    )
    observed_symbols = set(_zero_reference_symbols(repository_root, corpus))
    for path, symbol in sorted(observed_symbols - symbols):
        problems.append(f"unlisted zero-reference symbol: {path} {symbol}")
    for path, symbol in sorted(symbols - observed_symbols):
        problems.append(f"stale zero-reference-symbol exception: {path} {symbol}")

    dependencies = {
        str(entry.get("module"))
        for entry in entries
        if isinstance(entry, dict)
        and entry.get("gate") == _DEPENDENCY_GATE
        and entry.get("rule") == "unused-python-dependency"
        and isinstance(entry.get("module"), str)
    }
    observed_dependencies = set(_unused_python_dependencies(repository_root, corpus))
    for module in sorted(observed_dependencies - dependencies):
        problems.append(f"unlisted unused Python dependency: {module}")
    for module in sorted(dependencies - observed_dependencies):
        problems.append(f"stale unused-python-dependency exception: {module}")
    return problems


# ---------------------------------------------------------------------------
# Production repository checks
# ---------------------------------------------------------------------------


class TestArchitectureHygieneRepository:
    """The committed repository is clean under its reviewed manifest."""

    def test_manifest_is_versioned_and_has_entries(self) -> None:
        document = _load_manifest(_REPOSITORY_ROOT)
        assert document.get("schema_version") == 1
        entries = _manifest_entries(document)
        assert entries
        assert all(isinstance(entry, dict) for entry in entries)

    def test_reviewed_jscpd_clone_identities_are_distinct_and_fingerprinted(
        self, tmp_path: Path
    ) -> None:
        document = _load_manifest(_REPOSITORY_ROOT)
        entries = _manifest_entries(document)
        clones = [
            entry
            for entry in entries
            if isinstance(entry, dict)
            and entry.get("gate") == _FRONTEND_GATE
            and entry.get("rule") == "jscpd-clone-pair"
        ]
        assert len(clones) == 3
        identities = {
            (entry["fingerprint"], tuple(sorted(entry["paths"]))) for entry in clones
        }
        assert len(identities) == 3
        assert {tuple(sorted(entry["paths"])) for entry in clones} == {
            (
                "frontend/src/features/admin/ui/RegistrationRequests.tsx",
                "frontend/src/features/admin/ui/UserManagement.tsx",
            ),
            ("src/mkobi/core/security.py",),
            ("src/mkobi/db/repositories/ingestion_batch_repo.py",),
        }
        assert all(_FINGERPRINT.fullmatch(entry["fingerprint"]) for entry in clones)

        # Two distinct reviewed fragments in the same pair are separate
        # identities; replaying the exact fingerprint/paths is a duplicate.
        first = _owned_entry(
            _FRONTEND_GATE,
            "jscpd-clone-pair",
            fingerprint="0123456789abcdef",
            paths=["src/mkobi/core/security.py"],
        )
        second = _owned_entry(
            _FRONTEND_GATE,
            "jscpd-clone-pair",
            fingerprint="fedcba9876543210",
            paths=["src/mkobi/core/security.py"],
        )
        today = date(2026, 12, 21)
        assert _manifest_schema_problems([first, second], _REPOSITORY_ROOT, today) == []
        duplicate = dict(first)
        assert any(
            "duplicate manifest entry" in problem
            for problem in _manifest_schema_problems(
                [first, duplicate], _REPOSITORY_ROOT, today
            )
        )

    def test_repository_hygiene_census_is_clean_under_the_manifest(self) -> None:
        document = _load_manifest(_REPOSITORY_ROOT)
        problems = _census_manifest_problems(
            _REPOSITORY_ROOT, _manifest_entries(document), date.today()
        )
        assert problems == [], problems

    def test_census_coverage_is_not_vacuous(self) -> None:
        source_modules = _python_files(_SOURCE_ROOT)
        assert len(source_modules) >= _MIN_SOURCE_MODULES, len(source_modules)
        declared = _declared_runtime_dependencies(_REPOSITORY_ROOT)
        assert len(declared) >= _MIN_DECLARED_DEPENDENCIES, declared
        scan_files = _scan_files(_REPOSITORY_ROOT)
        assert any("tests" in path.parts for path in scan_files)
        assert any(".ai" in path.parts and "tools" in path.parts for path in scan_files)
        assert len(list(_python_files(_REPOSITORY_ROOT / "tests"))) >= 80

    def test_reviewed_module_distribution_mapping_is_exercised(self) -> None:
        assert _module_candidates("python-jose") == ("jose",)
        assert _module_candidates("python-multipart") == ("multipart",)
        assert _module_candidates("python-magic") == ("magic",)
        assert _module_candidates("email-validator") == ("email_validator",)
        assert _module_candidates("pydantic-settings") == ("pydantic_settings",)
        assert _module_candidates("asyncpg") == ("asyncpg",)


# ---------------------------------------------------------------------------
# Negative-control fixtures (pure tmp_path mini-trees)
# ---------------------------------------------------------------------------


def _write_text(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def _minimal_pyproject(repository_root: Path, dependencies: Sequence[str]) -> None:
    lines = ["[project]", 'name = "fixture"', "dependencies = ["]
    lines.extend(f'    "{dependency}",' for dependency in dependencies)
    lines.extend(["]"])
    _write_text(repository_root / "pyproject.toml", "\n".join(lines) + "\n")


def _owned_entry(gate: str, rule: str, **fields: object) -> dict[str, Any]:
    return {
        "gate": gate,
        "rule": rule,
        **fields,
        "owner": "fixture-owner",
        "rationale": "negative-control fixture",
        "reentry": {"condition": "remove in fixture", "expires": "2099-01-01"},
    }


class TestArchitectureHygieneNegativeControls:
    """Temporary mini-trees prove each failure mechanism without touching source."""

    def test_unimported_module_census_fails_unlisted_and_stale_entries(
        self, tmp_path: Path
    ) -> None:
        _minimal_pyproject(tmp_path, [])
        _write_text(tmp_path / "src/mkobi/pkg/dead.py", '"""unused module"""\n')
        _write_text(tmp_path / "src/mkobi/pkg/live.py", "VALUE = 1\n")
        _write_text(
            tmp_path / "tests/test_live.py",
            "from mkobi.pkg import live\n\nassert live.VALUE == 1\n",
        )
        today = date(2026, 12, 21)
        assert _unimported_module_candidates(tmp_path) == [
            ("mkobi.pkg.dead", "src/mkobi/pkg/dead.py")
        ]
        problems = _census_manifest_problems(tmp_path, [], today)
        assert problems == [
            "unlisted unimported module: mkobi.pkg.dead (src/mkobi/pkg/dead.py)"
        ]

        owned = _owned_entry(
            _HYGIENE_GATE,
            "unimported-module",
            module="mkobi.pkg.dead",
            path="src/mkobi/pkg/dead.py",
        )
        assert _census_manifest_problems(tmp_path, [owned], today) == []

        # A new dead module is an unlisted violation, not absorbed by the entry.
        _write_text(tmp_path / "src/mkobi/pkg/second.py", '"""also unused"""\n')
        problems = _census_manifest_problems(tmp_path, [owned], today)
        assert problems == [
            "unlisted unimported module: mkobi.pkg.second (src/mkobi/pkg/second.py)"
        ]

        # Removing the original file leaves the owned entry stale.
        (tmp_path / "src/mkobi/pkg/dead.py").unlink()
        problems = _census_manifest_problems(tmp_path, [owned], today)
        assert "entry[0]: path does not exist: src/mkobi/pkg/dead.py" in problems
        assert (
            "stale unimported-module exception: mkobi.pkg.dead (src/mkobi/pkg/dead.py)"
            in problems
        )

    def test_zero_reference_symbol_census_negative_controls(
        self, tmp_path: Path
    ) -> None:
        _minimal_pyproject(tmp_path, [])
        module_path = "src/mkobi/pkg/symbols.py"
        _write_text(
            tmp_path / module_path,
            "def decorator(function):\n"
            "    return function\n\n\n"
            "@decorator\n"
            "def decorated_symbol():\n"
            "    return 1\n\n\n"
            "def used_symbol():\n"
            "    return 2\n\n\n"
            "def unused_symbol():\n"
            "    return 3\n",
        )
        _write_text(
            tmp_path / "tests/test_symbols.py",
            "from mkobi.pkg.symbols import used_symbol\n\nassert used_symbol() == 2\n",
        )
        today = date(2026, 12, 21)
        assert _zero_reference_symbols(tmp_path) == [(module_path, "unused_symbol")]

        problems = _census_manifest_problems(tmp_path, [], today)
        assert problems == [
            f"unlisted zero-reference symbol: {module_path} unused_symbol"
        ]
        owned = _owned_entry(
            _HYGIENE_GATE,
            "zero-reference-symbol",
            path=module_path,
            target="unused_symbol",
        )
        assert _census_manifest_problems(tmp_path, [owned], today) == []

        # Once the symbol is referenced, the old exception is stale.
        _write_text(
            tmp_path / "tests/test_symbols.py",
            "from mkobi.pkg.symbols import unused_symbol, used_symbol\n\n"
            "assert used_symbol() == 2\nassert unused_symbol() == 3\n",
        )
        assert _census_manifest_problems(tmp_path, [owned], today) == [
            f"stale zero-reference-symbol exception: {module_path} unused_symbol"
        ]

    def test_dependency_census_negative_controls(self, tmp_path: Path) -> None:
        _minimal_pyproject(
            tmp_path,
            [
                "used-dist>=1.0",
                "unused-dist>=1.0",
                "python-magic>=0.4",
                "email-validator>=2.0",
            ],
        )
        _write_text(
            tmp_path / "src/mkobi/pkg/mod.py",
            "import used_dist\nimport magic\n",
        )
        _write_text(
            tmp_path / "tests/test_mod.py",
            "from mkobi.pkg import mod\n\nassert mod is not None\n",
        )
        today = date(2026, 12, 21)
        assert _unused_python_dependencies(tmp_path) == [
            "email-validator",
            "unused-dist",
        ]
        implicit = _owned_entry(
            _DEPENDENCY_GATE,
            "unused-python-dependency",
            module="email-validator",
        )
        problems = _census_manifest_problems(tmp_path, [implicit], today)
        assert problems == ["unlisted unused Python dependency: unused-dist"]

        owned_unused = _owned_entry(
            _DEPENDENCY_GATE,
            "unused-python-dependency",
            module="unused-dist",
        )
        assert (
            _census_manifest_problems(tmp_path, [implicit, owned_unused], today) == []
        )

        # Adding the import makes the owned exception stale.
        _write_text(
            tmp_path / "src/mkobi/pkg/mod.py",
            "import used_dist\nimport magic\nimport unused_dist\n",
        )
        problems = _census_manifest_problems(tmp_path, [implicit, owned_unused], today)
        assert problems == ["stale unused-python-dependency exception: unused-dist"]

        # Recording an implicitly used distribution that is actually imported fails.
        stale_implicit = _owned_entry(
            _DEPENDENCY_GATE,
            "unused-python-dependency",
            module="python-magic",
        )
        problems = _census_manifest_problems(tmp_path, [stale_implicit], today)
        assert "stale unused-python-dependency exception: python-magic" in problems
        assert "stale unused-python-dependency exception: unused-dist" not in problems

    def test_manifest_metadata_expiry_and_duplicate_controls(
        self, tmp_path: Path
    ) -> None:
        _write_text(tmp_path / "src/mkobi/pkg/mod.py", "VALUE = 1\n")
        _write_text(tmp_path / "tests/test_mod.py", "VALUE = 1\n")
        today = date(2026, 12, 21)
        valid = _owned_entry(
            _HYGIENE_GATE,
            "zero-reference-symbol",
            path="src/mkobi/pkg/mod.py",
            target="VALUE",
        )
        assert _manifest_schema_problems([valid], tmp_path, today) == []

        for missing in ("gate", "rule", "owner", "rationale", "reentry"):
            entry = dict(valid)
            entry.pop(missing)
            problems = _manifest_schema_problems([entry], tmp_path, today)
            assert any(
                f"missing required field '{missing}'" in problem for problem in problems
            ), (
                missing,
                problems,
            )

        for field in ("path", "target"):
            entry = dict(valid)
            del entry[field]
            problems = _manifest_schema_problems([entry], tmp_path, today)
            assert any(
                f"{field} must be a non-empty string" in problem for problem in problems
            ), (field, problems)

        expired = dict(valid)
        expired["reentry"] = {"condition": "expired fixture", "expires": "2020-01-01"}
        problems = _manifest_schema_problems([expired], tmp_path, today)
        assert any("expired re-entry" in problem for problem in problems), problems

        wrong_date = dict(valid)
        wrong_date["reentry"] = {"condition": "bad date", "expires": "not-a-date"}
        problems = _manifest_schema_problems([wrong_date], tmp_path, today)
        assert any("not an ISO date" in problem for problem in problems), problems

        no_condition = dict(valid)
        no_condition["reentry"] = {"expires": "2099-01-01"}
        problems = _manifest_schema_problems([no_condition], tmp_path, today)
        assert any("condition" in problem for problem in problems), problems

        assert any(
            "duplicate manifest entry" in problem
            for problem in _manifest_schema_problems([valid, valid], tmp_path, today)
        )

        unknown_gate = dict(valid, gate="unknown-gate")
        assert any(
            "unknown gate" in problem
            for problem in _manifest_schema_problems([unknown_gate], tmp_path, today)
        )
        unknown_rule = dict(valid, rule="unknown-rule")
        assert any(
            "unknown rule" in problem
            for problem in _manifest_schema_problems([unknown_rule], tmp_path, today)
        )

        missing_file = dict(valid, path="src/mkobi/pkg/absent.py")
        assert any(
            "path does not exist" in problem
            for problem in _manifest_schema_problems([missing_file], tmp_path, today)
        )

        bad_clone = _owned_entry(
            _FRONTEND_GATE,
            "jscpd-clone-pair",
            fingerprint="not-a-fingerprint",
            paths=["src/mkobi/pkg/mod.py"],
        )
        problems = _manifest_schema_problems([bad_clone], tmp_path, today)
        assert any("fingerprint must be 16" in problem for problem in problems), (
            problems
        )
        _write_text(tmp_path / "frontend/src/a.tsx", "export const a = 1\n")
        good_clone = _owned_entry(
            _FRONTEND_GATE,
            "jscpd-clone-pair",
            fingerprint="0123456789abcdef",
            paths=["frontend/src/a.tsx", "frontend/src/a.tsx"],
        )
        assert _manifest_schema_problems([good_clone], tmp_path, today) == []
        too_many_paths = dict(good_clone, paths=["a", "b", "c"])
        assert any(
            "paths must list one or two" in problem
            for problem in _manifest_schema_problems([too_many_paths], tmp_path, today)
        )
