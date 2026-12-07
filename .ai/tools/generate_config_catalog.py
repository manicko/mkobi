"""Generate the configuration catalog and the maintained configuration reference.

The catalog is the machine-readable inventory required by the configuration
management standard (``docs/06-backend/configuration-management-standard.md``):
one record per addressable setting with its concept id, classification, owner,
type, default, unit, valid range, visibility, dependencies, restart requirement,
ENV key, consumers and provenance. It is generated from the owning definition,
never hand-edited, and never printed from a resolved ``Settings`` instance:

* the model graph is read through ``Settings.model_fields`` and the nested
  model classes, so nothing is resolved;
* metadata is read from ``json_schema_extra`` where the owner declares it;
* defaults come from the field (``default`` / ``default_factory``) and derived
  defaults are recorded as expressions, never evaluated;
* secret-bearing fields are redacted by classification, by the
  ``SECRET_FIELD_REGISTRY`` and by a name safety net, so no secret default or
  value can reach an artifact.

``Settings()`` is deliberately never constructed: construction reads ambient
ENV, resolves the installed distribution's version and creates the upload
directory (``config.py``), which would make two runs under different ambient
environments differ. The generator therefore imports ``mkobi.config`` only and
never ``mkobi.main``, so it runs on the Windows host without ``libmagic``.

Artifacts:

* ``.ai/context/config-catalog.json`` - the catalog;
* ``docs/99-reference/configuration-reference.md`` - generated blocks;
* ``docs/06-backend/configuration.md`` - the generated deployment-key matrix.

Determinism: records are sorted by concept, record keys follow a fixed order and
``generated_at`` is read from ``SOURCE_DATE_EPOCH`` when set, so repeated runs
are byte-identical. ``--check`` compares every artifact with what the current
definitions produce, reports the drifting concepts and writes nothing.

Exit codes: ``0`` artifacts current, ``1`` drift (or a missing generated block),
``2`` a required tracked input is unavailable, or the generator's own
environment cannot run it (for example a missing ``pydantic_settings`` outside
the locked venv). An environment failure is never reported as drift.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from collections.abc import Sequence
from datetime import UTC, datetime
from enum import Enum
from pathlib import Path
from types import UnionType
from typing import Any

import yaml

# The committed catalog, relative to the repository root.
_DEFAULT_CATALOG = Path(".ai/context/config-catalog.json")

# Maintained documents that carry generated blocks, keyed by repository-relative
# path with the block names each must declare.
_DOC_BLOCKS: dict[Path, tuple[str, ...]] = {
    Path("docs/99-reference/configuration-reference.md"): (
        "configuration-catalog",
        "configuration-coherence",
        "configuration-derived",
        "configuration-exclusions",
    ),
    Path("docs/06-backend/configuration.md"): ("configuration-deployment-matrix",),
}

# Compose files scanned for the ENV projection. The first three are the
# deployment projection; the hermetic test stack is scanned too but does not
# decide whether a key needs a service recreation.
_COMPOSE_DEPLOYMENT_FILES: tuple[Path, ...] = (
    Path("docker/docker-compose.yml"),
    Path("docker/docker-compose.override.yml"),
    Path("docker/docker-compose.b07.override.yml"),
)
_COMPOSE_TEST_FILE = Path("docker/docker-compose.test.yml")

# Fixed record key order, so a regeneration produces a stable diff.
_RECORD_KEYS: tuple[str, ...] = (
    "concept",
    "env",
    "classification",
    "reserved",
    "type",
    "unit",
    "default",
    "default_kind",
    "default_expression",
    "constraints",
    "valid_range",
    "visibility",
    "owner",
    "source",
    "restart",
    "sources",
    "dependencies",
    "consumers",
    "compose",
)

# loader channels in ``Settings.settings_customise_sources`` precedence order.
_SOURCE_ENVIRONMENT = "environment"
_SOURCE_SECRET_FILE = "docker_secret_file"
_SOURCE_DOTENV = ".env"
_SOURCE_YAML = "yaml"
_SOURCE_CONSTRUCTOR = "constructor"
_SOURCE_DEFAULT = "code_default"

_CONSTRAINT_KEYS: dict[str, str] = {
    "Gt": "gt",
    "Ge": "ge",
    "Lt": "lt",
    "Le": "le",
    "MinLen": "min_length",
    "MaxLen": "max_length",
    "MultipleOf": "multiple_of",
}

_REDACTED = "[redacted]"

# Reviewed concepts that are deliberately not addressable settings. Each entry
# names an owner and a tracked source, and the test suite asserts the symbol
# still exists there, so the exclusion table cannot rot silently.
_EXCLUSIONS: tuple[dict[str, str], ...] = (
    {
        "concept": "models.enums.CsvLoaderLimit.MAX_FILE_BYTES",
        "classification": "internal",
        "owner": "mkobi.models.enums",
        "source": "src/mkobi/models/enums.py",
        "symbol": "MAX_FILE_BYTES",
        "reason": (
            "Internal loader safety bound with no ENV override; "
            "upload.max_file_size_mb is validated against it."
        ),
    },
    {
        "concept": "models.ingestion_admission_limits.ADMISSION_JSON_CEILING_BYTES",
        "classification": "internal",
        "owner": "mkobi.models.ingestion_admission_limits",
        "source": "src/mkobi/models/ingestion_admission_limits.py",
        "symbol": "ADMISSION_JSON_CEILING_BYTES",
        "reason": "Admission request-envelope arithmetic for the transport guard.",
    },
    {
        "concept": "models.ingestion_admission_limits.DERIVED_MAX_DESCRIPTOR_COUNT",
        "classification": "derived",
        "owner": "mkobi.models.ingestion_admission_limits",
        "source": "src/mkobi/models/ingestion_admission_limits.py",
        "symbol": "DERIVED_MAX_DESCRIPTOR_COUNT",
        "reason": (
            "Computed from the envelope; it bounds managed_batch.max_members and "
            "is recorded in that record's dependencies instead of a setting."
        ),
    },
    {
        "concept": "core.task_queue.MANAGED_DELIVERY_GRACE_SECONDS",
        "classification": "internal",
        "owner": "mkobi.core.task_queue",
        "source": "src/mkobi/core/task_queue.py",
        "symbol": "MANAGED_DELIVERY_GRACE_SECONDS",
        "reason": (
            "Broker delivery grace. config.py cannot import task_queue (import "
            "cycle), so the bound is a constant, not a setting."
        ),
    },
    {
        "concept": "models.ingestion_batch.OBSERVATION_SETTLEMENT_ALLOWANCE_SECONDS",
        "classification": "internal",
        "owner": "mkobi.models.ingestion_batch",
        "source": "src/mkobi/models/ingestion_batch.py",
        "symbol": "OBSERVATION_SETTLEMENT_ALLOWANCE_SECONDS",
        "reason": (
            "Observation timing constant owned by the batch contract; "
            "deliberately not related to worker or broker timing."
        ),
    },
    {
        "concept": "config.LOGS_RETENTION_DAYS_DEFAULT",
        "classification": "internal",
        "owner": "mkobi.config",
        "source": "src/mkobi/config.py",
        "symbol": "LOGS_RETENTION_DAYS_DEFAULT",
        "reason": "Code default of logs_retention_days; the setting record is the authority.",
    },
    {
        "concept": "config.MAX_UPLOAD_SIZE_MB",
        "classification": "derived",
        "owner": "mkobi.config",
        "source": "src/mkobi/config.py",
        "symbol": "MAX_UPLOAD_SIZE_MB",
        "reason": "MAX_FILE_BYTES // (1024 * 1024); it bounds upload.max_file_size_mb.",
    },
    {
        "concept": "config credential validation vocabulary",
        "classification": "internal",
        "owner": "mkobi.config",
        "source": "src/mkobi/config.py",
        "symbol": "WEAK_PASSWORDS",
        "reason": (
            "WEAK_PASSWORDS, WEAK_USERNAMES, PLACEHOLDER_CREDENTIAL_PREFIX, "
            "ADMIN_PASSWORD_MIN_LENGTH and JWTSettings.WEAK_SECRETS are "
            "validation thresholds, not deployment controls."
        ),
    },
    {
        "concept": "config.SECRET_FIELD_REGISTRY",
        "classification": "internal",
        "owner": "mkobi.config",
        "source": "src/mkobi/config.py",
        "symbol": "SECRET_FIELD_REGISTRY",
        "reason": "Derivation registry behind the *_FILE allow-list.",
    },
    {
        "concept": "config.DISTRIBUTION_NAME",
        "classification": "internal",
        "owner": "mkobi.config",
        "source": "src/mkobi/config.py",
        "symbol": "DISTRIBUTION_NAME",
        "reason": "Names the installed distribution that supplies app.version.",
    },
    {
        "concept": "Settings field aliases (upload_temp_dir, lazy_threshold_mb, log_level, log_file)",
        "classification": "derived",
        "owner": "mkobi.config",
        "source": "src/mkobi/config.py",
        "symbol": "upload_temp_dir",
        "reason": (
            "Read-only aliases of upload.temp_dir, upload.lazy_threshold_mb and "
            "logging.level / logging.log_file; the field record is authoritative."
        ),
    },
    {
        "concept": "Settings DSN aliases (test_database_url, test_admin_database_url)",
        "classification": "derived",
        "owner": "mkobi.config",
        "source": "src/mkobi/config.py",
        "symbol": "test_database_url",
        "reason": "Lowercase aliases of TEST_DATABASE_URL / TEST_ADMIN_DATABASE_URL.",
    },
    {
        "concept": "Settings internal predicates (has_finite_lock_wait, requires_production_guards)",
        "classification": "internal",
        "owner": "mkobi.config",
        "source": "src/mkobi/config.py",
        "symbol": "has_finite_lock_wait",
        "reason": "Internal predicates over settings, not configuration concepts.",
    },
    {
        "concept": "api contract bounds (pagination, request bodies)",
        "classification": "contract",
        "owner": "mkobi.models.dashboard_package_catalog",
        "source": "src/mkobi/models/dashboard_package_catalog.py",
        "symbol": "DashboardPackageCatalogQuery",
        "reason": (
            "API contract values ship in the DTOs and OpenAPI and have no ENV "
            "switch; the configuration standard classifies them as contracts."
        ),
    },
    {
        "concept": "frontend chart palettes and design tokens",
        "classification": "design",
        "owner": "frontend chart palette module",
        "source": "frontend/src/features/dashboards/ui/charts/managedChartPalette.ts",
        "symbol": "CHART_PALETTES",
        "reason": (
            "Presentation tokens owned by the frontend theme; the backend "
            "charts.default_colors is the only server-side chart setting."
        ),
    },
    {
        "concept": "Compose container resources (WORKER_MEMORY_BYTES, DB_CPUS, ...)",
        "classification": "infrastructure",
        "owner": "docker/docker-compose.yml",
        "source": "docker/docker-compose.yml",
        "symbol": "WORKER_MEMORY_BYTES",
        "reason": (
            "Container limits are deployment definitions, documented in "
            "docs/11-guides/docker-capacity.md; Settings never reads them."
        ),
    },
    {
        "concept": (
            "Container-only variables (POSTGRES_*, MKOBI_APP_PASSWORD, "
            "NGINX_CLIENT_MAX_BODY_SIZE, UV_CACHE_DIR, MYPY_CACHE_DIR, "
            "RUFF_CACHE_DIR, WATCHFILES_*, CHOKIDAR_USEPOLLING, "
            "WATCHPACK_POLLING, TMPDIR, FORWARDED_ALLOW_IPS)"
        ),
        "classification": "infrastructure",
        "owner": "docker/docker-compose.yml",
        "source": "docker/docker-compose.yml",
        "symbol": "POSTGRES_PASSWORD",
        "reason": (
            "Consumed by PostgreSQL, nginx, the test harness or tooling; no "
            "Settings field addresses them."
        ),
    },
    {
        "concept": "alembic.ini script_location",
        "classification": "infrastructure",
        "owner": "alembic.ini",
        "source": "alembic.ini",
        "symbol": "script_location",
        "reason": "The migration tree location is resolved from the ini file; no setting carries it.",
    },
)


def _repo_root() -> Path:
    """Return the repository root that holds this script under ``.ai/tools``."""
    return Path(__file__).resolve().parents[2]


def _generated_at() -> str:
    """Return the document timestamp in ``...Z`` form.

    ``SOURCE_DATE_EPOCH`` pins the value for reproducible runs; otherwise the
    current UTC time is used.
    """
    source_epoch = os.environ.get("SOURCE_DATE_EPOCH")
    if source_epoch:
        moment = datetime.fromtimestamp(int(source_epoch), tz=UTC)
    else:
        moment = datetime.now(UTC)
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def _load_config_module(repo_root: Path) -> Any:
    """Import and return ``mkobi.config`` from ``repo_root`` without building Settings.

    Only the module is imported: class-level metadata is read from the models,
    and no ``Settings()`` instance (which would read ambient ENV, resolve the
    installed version and create the upload directory) is ever constructed.
    """
    source_root = repo_root / "src"
    if str(source_root) not in sys.path:
        sys.path.insert(0, str(source_root))
    import mkobi.config as config_module

    return config_module


class _ComposeLoader(yaml.SafeLoader):
    """SafeLoader that understands Compose's explicit merge tags.

    ``docker-compose.override.yml`` uses ``!override`` on the dev database's
    ``volumes`` so the PG 19 volume replaces the base list outright. PyYAML has
    no constructor for that Compose tag, so a plain ``yaml.safe_load`` of the
    override raises ``ConstructorError`` and the catalog cannot be generated.
    """


def _construct_override(loader: yaml.SafeLoader, node: yaml.Node):
    if isinstance(node, yaml.SequenceNode):
        return loader.construct_sequence(node, deep=True)
    if isinstance(node, yaml.MappingNode):
        return loader.construct_mapping(node, deep=True)
    return loader.construct_scalar(node)


_ComposeLoader.add_constructor("!override", _construct_override)
_ComposeLoader.add_constructor("!reset", lambda loader, node: None)


def _load_compose_document(path: Path) -> dict:
    """Parse a Compose file with the Compose-aware safe loader."""
    return yaml.load(path.read_text(encoding="utf-8"), Loader=_ComposeLoader) or {}


def _compose_projection(
    repo_root: Path,
) -> tuple[dict[str, list[str]], dict[str, set[str]], set[str]]:
    """Return ``ENV key -> services``, ``compose file -> keys`` and deployment keys.

    ``environment`` accepts both the mapping and the ``KEY=value`` list shape;
    both are handled so a key cannot hide by shape. Comments are stripped by the
    parser, so a commented-out key is not counted as forwarded.
    """
    files = (*_COMPOSE_DEPLOYMENT_FILES, _COMPOSE_TEST_FILE)
    services: dict[str, set[str]] = {}
    per_file: dict[str, set[str]] = {}
    deployment_keys: set[str] = set()
    for relative in files:
        path = repo_root / relative
        document = _load_compose_document(path)
        keys: set[str] = set()
        for service_name, service in (document.get("services") or {}).items():
            environment = service.get("environment") or {}
            if isinstance(environment, list):
                declared = {entry.split("=", 1)[0] for entry in environment}
            else:
                declared = set(environment)
            for key in declared:
                services.setdefault(key, set()).add(service_name)
                if relative in _COMPOSE_DEPLOYMENT_FILES:
                    deployment_keys.add(key)
            keys.update(declared)
        per_file[str(relative).replace("\\", "/")] = keys
    ordered = {key: sorted(names) for key, names in sorted(services.items())}
    return ordered, per_file, deployment_keys


def _yaml_paths(repo_root: Path) -> set[str]:
    """Return the lower-cased dotted paths the packaged YAML document declares.

    The packaged ``app.yaml`` is comment-only after the redundant-default
    removal, so this is normally empty; reading it keeps the provenance honest
    if an intentional override is ever added again.
    """
    path = repo_root / "src" / "mkobi" / "settings" / "app.yaml"
    document = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    paths: set[str] = set()

    def walk(mapping: dict[Any, Any], prefix: str) -> None:
        for key, value in mapping.items():
            dotted = f"{prefix}.{key}".lower() if prefix else str(key).lower()
            paths.add(dotted)
            if isinstance(value, dict):
                walk(value, dotted)

    if isinstance(document, dict):
        walk(document, "")
    return paths


def _group_layer(config_module: Any, model: Any, inherited: dict[str, Any]) -> dict[str, Any]:
    """Return one model's group layer: the inherited chain plus its own declaration.

    Group defaults compose down the model tree, so a nested model that declares
    nothing (``charts.yoy.current_year_style``) keeps its parent's classification
    and visibility instead of silently falling back to the module baseline.
    """
    layer: dict[str, Any] = dict(config_module.SETTING_METADATA_DEFAULTS)
    layer.update(inherited)
    declared = (model.model_config.get("json_schema_extra") or {}).get(
        config_module.SETTING_METADATA_KEY, {}
    )
    layer.update(declared)
    return layer


def _field_layers(
    config_module: Any, group_layer: dict[str, Any], field: Any
) -> dict[str, Any]:
    """Return the merged metadata for one field: group default plus exception."""
    merged = dict(group_layer)
    extra = getattr(field, "json_schema_extra", None) or {}
    merged.update(extra.get(config_module.SETTING_METADATA_KEY, {}))
    return merged


def _unwrap_optional(annotation: Any) -> tuple[Any, bool]:
    """Return ``(inner, optional)`` for a ``X | None`` annotation."""
    if isinstance(annotation, UnionType):
        args = [arg for arg in annotation.__args__ if arg is not type(None)]
        if len(args) == 1:
            return args[0], True
    return annotation, False


def _type_name(annotation: Any) -> str:
    """Render an annotation as a compact catalog type name."""
    inner, optional = _unwrap_optional(annotation)
    name = _type_name_of(inner)
    return f"{name} (optional)" if optional else name


def _type_name_of(annotation: Any) -> str:
    """Render a non-optional annotation as a compact catalog type name."""
    origin = getattr(annotation, "__origin__", None)
    args = getattr(annotation, "__args__", ())
    if origin in (list, tuple) and args:
        return f"array<{_type_name(args[0])}>"
    if origin is dict:
        return "object"
    if isinstance(annotation, type):
        if issubclass(annotation, bool):
            return "boolean"
        if issubclass(annotation, Enum):
            return "enum"
        if issubclass(annotation, int):
            return "integer"
        if issubclass(annotation, float):
            return "number"
        if issubclass(annotation, str):
            return "string"
        if issubclass(annotation, dict):
            return "object"
        if issubclass(annotation, Path):
            return "path"
        return annotation.__name__
    return str(annotation).replace("typing.", "")


def _constraints(field: Any) -> dict[str, Any]:
    """Return the machine-readable bounds declared on the field, key-sorted."""
    found: dict[str, Any] = {}
    for item in field.metadata:
        key = _CONSTRAINT_KEYS.get(type(item).__name__)
        if key:
            found[key] = getattr(item, key)
    return {key: found[key] for key in sorted(found)}


def _range_text(metadata: dict[str, Any], constraints: dict[str, Any]) -> str:
    """Render the valid range for the maintained tables."""
    if metadata.get("valid_range"):
        return str(metadata["valid_range"])
    if "ge" in constraints and "le" in constraints:
        return f"{constraints['ge']}..{constraints['le']}"
    parts: list[str] = []
    for key, symbol in (
        ("gt", ">"),
        ("ge", ">="),
        ("lt", "<"),
        ("le", "<="),
        ("min_length", "min length"),
        ("max_length", "max length"),
        ("multiple_of", "multiple of"),
    ):
        if key in constraints:
            parts.append(f"{symbol} {constraints[key]}")
    return ", ".join(parts) if parts else "—"


def _looks_secret(field_name: str) -> bool:
    """Return True when a field name denotes a credential.

    Deliberately narrow: it matches a credential itself, not a setting that is
    merely *about* credentials, so ``temp_password_ttl_seconds`` keeps its
    default while ``admin_password`` is redacted.
    """
    lowered = field_name.lower()
    return (
        lowered in {"password", "secret", "secret_key"}
        or lowered.endswith("_password")
        or lowered.startswith("secret_")
    )


def _is_secret(
    field_name: str,
    metadata: dict[str, Any],
    secret_env_names: frozenset[str],
    env_name: str,
) -> bool:
    """Return True when the field's default must be redacted."""
    return (
        _looks_secret(field_name)
        or env_name.lower() in secret_env_names
        or str(metadata.get("classification")) == "secret"
        or str(metadata.get("visibility")) == "secret"
    )


def _render_default(field: Any) -> tuple[str, Any, str]:
    """Return ``(default_kind, default, default_expression)`` for one field."""
    factory = getattr(field, "default_factory", None)
    if factory is not None:
        return "factory", None, f"{getattr(factory, '__name__', 'factory')}()"
    default = field.default
    if default is None or isinstance(default, (str, int, float, bool)):
        return "literal", default, ""
    if isinstance(default, Enum):
        return "literal", default.value, ""
    if isinstance(default, list):
        return "literal", [_plain(item) for item in default], ""
    if isinstance(default, dict):
        return "literal", {str(key): _plain(value) for key, value in default.items()}, ""
    return "literal", str(default), ""


def _plain(value: Any) -> Any:
    """Return a JSON-serialisable rendering of a default value."""
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, list):
        return [_plain(item) for item in value]
    if isinstance(value, dict):
        return {str(key): _plain(item) for key, item in value.items()}
    return value


def _sources(env_name: str, concept: str, secret_env_names: frozenset[str],
             yaml_paths: set[str]) -> list[str]:
    """Return the loader channels that can supply one setting, in priority order."""
    channels = [_SOURCE_ENVIRONMENT]
    if env_name.lower() in secret_env_names:
        channels.append(_SOURCE_SECRET_FILE)
    channels.append(_SOURCE_DOTENV)
    if concept.lower() in yaml_paths or env_name.lower() in yaml_paths:
        channels.append(_SOURCE_YAML)
    channels.extend([_SOURCE_CONSTRUCTOR, _SOURCE_DEFAULT])
    return channels


def _ordered(record: dict[str, Any]) -> dict[str, Any]:
    """Return the record with the fixed key order."""
    return {key: record[key] for key in _RECORD_KEYS if key in record}


def build_catalog(repo_root: Path | None = None) -> dict[str, Any]:
    """Build and return the catalog document.

    The returned mapping follows the committed file's top-level key order:
    ``schema_version``, ``generated_at``, ``generator``, ``source``,
    ``compose_files``, ``groups``, ``settings``, ``derived``, ``exclusions``.
    """
    root = repo_root or _repo_root()
    config_module = _load_config_module(root)
    compose_services, compose_files, _deployment_keys = _compose_projection(root)
    yaml_paths = _yaml_paths(root)
    secret_env_names = config_module._secret_field_env_names(config_module.Settings)

    settings: list[dict[str, Any]] = []
    groups: list[dict[str, Any]] = []

    def walk(
        model: Any,
        prefix: tuple[str, ...],
        env_prefix: tuple[str, ...],
        inherited: dict[str, Any],
    ) -> None:
        group_layer = _group_layer(config_module, model, inherited)
        if prefix:
            group_record = {
                "group": ".".join(prefix),
                "owner": f"mkobi.config.{model.__qualname__}",
                "classification": str(group_layer["classification"]),
                "unit": str(group_layer["unit"]),
                "visibility": str(group_layer["visibility"]),
                "restart": str(group_layer["restart"]),
                "consumers": list(group_layer.get("consumers", ())),
                "dependencies": list(group_layer.get("dependencies", ())),
            }
            if group_layer.get("reserved"):
                # A group marked reserved/unused in its owning metadata is
                # compatibility data, not a live operator control.
                group_record["reserved"] = True
            groups.append(group_record)
        for name, field in model.model_fields.items():
            annotation, _optional = _unwrap_optional(field.annotation)
            nested = (
                isinstance(annotation, type)
                and hasattr(annotation, "model_fields")
                and not issubclass(annotation, Enum)
            )
            env_segment = str(field.alias or name).upper()
            if nested:
                walk(annotation, (*prefix, name), (*env_prefix, env_segment), group_layer)
                continue
            settings.append(
                _record(
                    config_module=config_module,
                    model=model,
                    group_layer=group_layer,
                    name=name,
                    field=field,
                    prefix=prefix,
                    env_prefix=env_prefix,
                    env_segment=env_segment,
                    compose_services=compose_services,
                    compose_files=compose_files,
                    secret_env_names=secret_env_names,
                    yaml_paths=yaml_paths,
                )
            )

    walk(config_module.Settings, (), (), {})
    settings.sort(key=lambda record: record["concept"])
    groups.sort(key=lambda group: group["group"])

    derived = [
        {
            "concept": entry["concept"],
            "formula": entry["formula"],
            "unit": entry["unit"],
            "classification": str(entry["classification"]),
            "visibility": str(entry["visibility"]),
            "source_property": entry["source_property"],
        }
        for entry in config_module.DERIVED_SETTINGS
    ]
    derived.sort(key=lambda entry: entry["concept"])

    return {
        "schema_version": 1,
        "generated_at": _generated_at(),
        "generator": ".ai/tools/generate_config_catalog.py",
        "source": "src/mkobi/config.py",
        "compose_files": [
            str(path).replace("\\", "/")
            for path in (*_COMPOSE_DEPLOYMENT_FILES, _COMPOSE_TEST_FILE)
        ],
        "groups": groups,
        "settings": settings,
        "derived": derived,
        "exclusions": [dict(entry) for entry in sorted(_EXCLUSIONS, key=lambda e: e["concept"])],
    }


def _record(
    *,
    config_module: Any,
    model: Any,
    group_layer: dict[str, Any],
    name: str,
    field: Any,
    prefix: tuple[str, ...],
    env_prefix: tuple[str, ...],
    env_segment: str,
    compose_services: dict[str, list[str]],
    compose_files: dict[str, set[str]],
    secret_env_names: frozenset[str],
    yaml_paths: set[str],
) -> dict[str, Any]:
    """Build one catalog record for a leaf settings field."""
    metadata = _field_layers(config_module, group_layer, field)
    concept = ".".join((*prefix, name))
    env_name = "__".join((*env_prefix, env_segment))
    constraints = _constraints(field)
    default_kind, default, expression = _render_default(field)
    if metadata.get("default_expression"):
        default_kind = "derived"
        default = None
        expression = str(metadata["default_expression"])
    if _is_secret(name, metadata, secret_env_names, env_name):
        default_kind = "redacted"
        default = _REDACTED
        expression = ""
    record = {
        "concept": concept,
        "env": env_name,
        "classification": str(metadata["classification"]),
        "type": _type_name(field.annotation),
        "unit": str(metadata["unit"]),
        "default": default,
        "default_kind": default_kind,
        "default_expression": expression,
        "constraints": constraints,
        "valid_range": _range_text(metadata, constraints),
        "visibility": str(metadata["visibility"]),
        "owner": f"mkobi.config.{model.__qualname__}",
        "source": f"src/mkobi/config.py#{model.__qualname__}.{name}",
        "restart": str(metadata["restart"]),
        "sources": _sources(env_name, concept, secret_env_names, yaml_paths),
        "dependencies": list(metadata.get("dependencies", ())),
        "consumers": list(metadata.get("consumers", ())),
        "compose": {
            "services": list(compose_services.get(env_name, [])),
            "files": sorted(
                relative
                for relative, keys in compose_files.items()
                if env_name in keys
            ),
        },
    }
    if metadata.get("reserved"):
        # Compatibility-only setting: accepted so a legacy key still parses,
        # but no runtime consumer reads it.
        record["reserved"] = True
    return _ordered(record)


# --- rendering --------------------------------------------------------------


def _cell(value: str, limit: int = 0) -> str:
    """Escape a value for a markdown table cell, optionally truncating it."""
    text = value.replace("|", "\\|")
    if limit and len(text) > limit:
        return text[: limit - 1].rstrip() + "…"
    return text


def _render_table(headers: tuple[str, ...], rows: list[tuple[str, ...]]) -> str:
    """Render a markdown table with a fixed column order."""
    lines = [
        "| " + " | ".join(headers) + " |",
        "| " + " | ".join("---" for _ in headers) + " |",
    ]
    lines.extend("| " + " | ".join(row) + " |" for row in rows)
    return "\n".join(lines)


def _default_cell(record: dict[str, Any]) -> str:
    """Render a record's default column."""
    if record["default_kind"] == "redacted":
        return _REDACTED
    if record["default_kind"] in {"factory", "derived"}:
        return f"derived: `{record['default_expression']}`"
    if isinstance(record["default"], str):
        return f"`{record['default']}`" if record["default"] else "`\"\"`"
    return f"`{json.dumps(record['default'])}`"


def _matrix_default(record: dict[str, Any]) -> str:
    """Render the deployment matrix's default cell, naming a derived value only."""
    if record["default_kind"] in {"factory", "derived"}:
        return "derived (see the configuration reference)"
    return _default_cell(record)


def _class_cell(record: dict[str, Any]) -> str:
    """Render the classification, flagging a reserved/unused record.

    A reserved group is compatibility data, not a live operator control, so the
    maintained reference marks it rather than presenting it as effective.
    """
    if record.get("reserved"):
        return f"{record['classification']} (reserved, unused)"
    return record["classification"]


def _render_blocks(catalog: dict[str, Any]) -> dict[str, dict[str, str]]:
    """Return ``block name -> rendered body`` for every generated block."""
    settings = catalog["settings"]

    catalog_rows = [
        (
            f"`{record['concept']}`",
            f"`{record['env']}`",
            _class_cell(record),
            record["type"],
            record["unit"],
            _cell(_default_cell(record), 70),
            _cell(record["valid_range"], 130),
            record["visibility"],
            record["restart"],
            _cell(", ".join(record["compose"]["services"]) or "—", 60),
        )
        for record in settings
    ]
    coherence_rows = [
        (
            f"`{record['concept']}`",
            _cell(", ".join(f"`{item}`" for item in record["dependencies"]) or "—", 120),
            _cell(", ".join(f"`{item}`" for item in record["consumers"]) or "—", 120),
        )
        for record in settings
        if record["dependencies"] or record["consumers"]
    ]
    derived_rows = [
        (
            f"`{entry['concept']}`",
            _cell(f"`{entry['formula']}`", 160),
            entry["unit"],
            entry["classification"],
            entry["visibility"],
        )
        for entry in catalog["derived"]
    ]
    exclusion_rows = [
        (
            f"`{entry['concept']}`",
            entry["classification"],
            f"`{entry['owner']}`",
            f"`{entry['source']}`",
            _cell(entry["reason"]),
        )
        for entry in catalog["exclusions"]
    ]
    matrix_rows = [
        (
            f"`{record['env']}`",
            f"`{record['concept']}`",
            _cell(_matrix_default(record), 60),
            record["unit"],
            record["restart"],
            _cell(", ".join(record["compose"]["services"]) or "—", 60),
        )
        for record in settings
        if record["compose"]["services"]
    ]

    return {
        "configuration-catalog": _render_table(
            (
                "Setting",
                "Environment variable",
                "Class",
                "Type",
                "Unit",
                "Default",
                "Valid range",
                "Visibility",
                "Restart",
                "Compose",
            ),
            catalog_rows,
        ),
        "configuration-coherence": _render_table(
            ("Setting", "Constrained by", "Consumers"), coherence_rows
        ),
        "configuration-derived": _render_table(
            ("Derived value", "Formula", "Unit", "Class", "Visibility"), derived_rows
        ),
        "configuration-exclusions": _render_table(
            ("Concept", "Class", "Owner", "Source", "Reason"), exclusion_rows
        ),
        "configuration-deployment-matrix": _render_table(
            ("Variable", "Setting", "Default", "Unit", "Restart", "Forwarded to"),
            matrix_rows,
        ),
    }


def _block_note(block: str) -> str:
    """Return the do-not-edit note inside a generated block."""
    return (
        "<!-- Generated by .ai/tools/generate_config_catalog.py from "
        f"src/mkobi/config.py. Do not edit: {block}. -->"
    )


_BLOCK_PATTERN = r"<!-- BEGIN GENERATED: {} -->\n(.*?)<!-- END GENERATED: {} -->"


def _splice(text: str, block: str, body: str) -> str:
    """Replace the content of one generated block, or raise when it is missing."""
    pattern = re.compile(_BLOCK_PATTERN.format(re.escape(block), re.escape(block)), re.S)
    if not pattern.search(text):
        raise KeyError(block)
    return pattern.sub(lambda _: (
        f"<!-- BEGIN GENERATED: {block} -->\n{_block_note(block)}\n\n{body}\n"
        f"<!-- END GENERATED: {block} -->"
    ), text, count=1)


def render_documents(
    catalog: dict[str, Any], docs_root: Path
) -> dict[Path, str]:
    """Return ``document path -> expected text`` with every block spliced in."""
    blocks = _render_blocks(catalog)
    rendered: dict[Path, str] = {}
    for relative, names in _DOC_BLOCKS.items():
        path = docs_root / relative
        text = path.read_text(encoding="utf-8").replace("\r\n", "\n")
        for name in names:
            text = _splice(text, name, blocks[name])
        rendered[relative] = text
    return rendered


def _serialise(document: dict[str, Any]) -> str:
    """Return the canonical JSON text, with a trailing newline."""
    return json.dumps(document, indent=2) + "\n"


# --- drift reporting --------------------------------------------------------


def _records_by_concept(
    records: list[dict[str, Any]], key: str = "concept"
) -> dict[str, dict[str, Any]]:
    """Index records by their identifier key (``concept``, or ``group``)."""
    return {record[key]: record for record in records}


def _catalog_drift(expected: dict[str, Any], committed: dict[str, Any]) -> list[str]:
    """Return concept-level differences between two catalog documents."""
    problems: list[str] = []
    for section, key in (
        ("groups", "group"),
        ("settings", "concept"),
        ("derived", "concept"),
        ("exclusions", "concept"),
    ):
        expected_records = _records_by_concept(expected.get(section, []), key)
        committed_records = _records_by_concept(committed.get(section, []), key)
        for concept in sorted(expected_records.keys() - committed_records.keys()):
            problems.append(f"{section}.{concept}: missing from the committed catalog")
        for concept in sorted(committed_records.keys() - expected_records.keys()):
            problems.append(f"{section}.{concept}: present only in the committed catalog")
        for concept in sorted(expected_records.keys() & committed_records.keys()):
            wanted = expected_records[concept]
            have = committed_records[concept]
            for name in wanted:
                if wanted[name] != have.get(name):
                    problems.append(
                        f"{section}.{concept}.{name}: "
                        f"generated {wanted[name]!r} != committed {have.get(name)!r}"
                    )
    if expected.get("compose_files") != committed.get("compose_files"):
        problems.append("compose_files: the scanned Compose set changed")
    return problems


def _table_rows(text: str) -> list[str]:
    """Return the data rows (not headers) of the first table in ``text``."""
    return [line for line in text.splitlines() if line.startswith("| `")]


def _document_drift(expected: str, actual: str, block: str) -> list[str]:
    """Return row-level differences for one generated block."""
    pattern = re.compile(_BLOCK_PATTERN.format(re.escape(block), re.escape(block)), re.S)
    expected_match = pattern.search(expected)
    actual_match = pattern.search(actual)
    if expected_match is None or actual_match is None:
        return [f"{block}: generated block missing from the document"]
    if expected_match.group(1) == actual_match.group(1):
        return []
    wanted = _table_rows(expected_match.group(1))
    have = _table_rows(actual_match.group(1))
    problems = [
        f"{block}: missing row {row.split('|')[1].strip()}"
        for row in wanted
        if row not in have
    ]
    problems.extend(
        f"{block}: stale row {row.split('|')[1].strip()}"
        for row in have
        if row not in wanted
    )
    return problems[:20] or [f"{block}: block body differs outside the table"]


# --- command line -----------------------------------------------------------


def _check(catalog_path: Path, docs_root: Path) -> int:
    """Compare every artifact with the live definitions; write nothing."""
    problems: list[str] = []
    catalog = build_catalog()
    if catalog_path.is_file():
        committed_text = catalog_path.read_text(encoding="utf-8").replace("\r\n", "\n")
        committed = json.loads(committed_text)
        catalog["generated_at"] = committed.get("generated_at")
        problems.extend(
            f"{catalog_path}: {problem}"
            for problem in _catalog_drift(catalog, committed)
        )
    else:
        problems.append(f"{catalog_path}: catalog file not found")

    for relative, expected_text in render_documents(catalog, docs_root).items():
        path = docs_root / relative
        if not path.is_file():
            problems.append(f"{relative}: document not found")
            continue
        actual_text = path.read_text(encoding="utf-8").replace("\r\n", "\n")
        if actual_text == expected_text:
            continue
        block_problems: list[str] = []
        for block in _DOC_BLOCKS[relative]:
            block_problems.extend(
                _document_drift(expected_text, actual_text, block)
            )
        problems.extend(
            f"{relative}: {problem}" for problem in block_problems
        )
        if not block_problems:
            problems.append(
                f"{relative}: document text outside the generated blocks differs"
            )

    if not problems:
        sys.stdout.write(
            f"Configuration catalog is current: {catalog_path} and "
            f"{len(_DOC_BLOCKS)} document(s)\n"
        )
        return 0
    sys.stderr.write("Configuration catalog is out of date:\n")
    for problem in problems:
        sys.stderr.write(f"  {problem}\n")
    sys.stderr.write(
        "Run 'uv run --no-sync python .ai/tools/generate_config_catalog.py' "
        "and commit the result.\n"
    )
    return 1


def _write(catalog_path: Path, docs_root: Path) -> int:
    """Regenerate every artifact."""
    catalog = build_catalog()
    catalog_path.parent.mkdir(parents=True, exist_ok=True)
    catalog_path.write_text(_serialise(catalog), encoding="utf-8", newline="\n")
    sys.stdout.write(f"Wrote configuration catalog to {catalog_path}\n")
    for relative, text in render_documents(catalog, docs_root).items():
        (docs_root / relative).write_text(text, encoding="utf-8", newline="\n")
        sys.stdout.write(f"Updated generated blocks in {relative}\n")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    """Run the generator CLI and return its process exit code.

    Any failure that is not a declared result - a missing dependency
    (``ImportError``/``ModuleNotFoundError``), an unimportable settings module,
    an unwritable artifact - means the check could not be performed, so it is
    ``2`` (unavailable) and never ``1`` (drift) via a traceback.
    """
    try:
        return _run(argv)
    except ImportError as exc:
        return _unavailable(exc)
    except Exception as exc:  # noqa: BLE001 - an unperformed check is never drift
        return _unavailable(exc)


def _unavailable(exc: BaseException) -> int:
    """Report ``exc`` as an environment failure and return exit code ``2``."""
    sys.stderr.write(
        "Configuration catalog environment is unavailable: "
        f"{type(exc).__name__}: {exc}\n"
    )
    return 2


def _run(argv: Sequence[str] | None) -> int:
    """Parse the arguments and dispatch to ``--check`` or regeneration."""
    parser = argparse.ArgumentParser(
        description="Generate or check the configuration catalog and reference blocks."
    )
    parser.add_argument(
        "--catalog",
        type=Path,
        default=None,
        help="Catalog path to write or check (default: .ai/context/config-catalog.json).",
    )
    parser.add_argument(
        "--docs-root",
        type=Path,
        default=None,
        help="Root the maintained documents are resolved under (default: the repository root).",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Compare the committed artifacts with the live definitions; write nothing.",
    )
    args = parser.parse_args(argv)

    root = _repo_root()
    catalog_path = args.catalog or (root / _DEFAULT_CATALOG)
    docs_root = args.docs_root or root
    if not catalog_path.is_absolute():
        catalog_path = root / catalog_path
    if not docs_root.is_absolute():
        docs_root = root / docs_root

    missing = [
        path
        for path in (*_COMPOSE_DEPLOYMENT_FILES, _COMPOSE_TEST_FILE)
        if not (root / path).is_file()
    ]
    missing.extend(
        str(relative)
        for relative in _DOC_BLOCKS
        if not (docs_root / relative).is_file()
    )
    if missing:
        sys.stderr.write(
            "Configuration catalog inputs are unavailable: "
            + ", ".join(str(path) for path in missing)
            + "\n"
        )
        return 2

    if args.check:
        try:
            return _check(catalog_path, docs_root)
        except KeyError as exc:
            sys.stderr.write(
                f"Generated block marker missing from a maintained document: {exc}\n"
            )
            return 1
    return _write(catalog_path, docs_root)


if __name__ == "__main__":
    raise SystemExit(main())
