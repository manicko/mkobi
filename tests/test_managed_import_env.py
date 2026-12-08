r"""Env-driven managed-import capacity and container resource wiring.

Compose is the delivery path for operators: a project ``--env-file`` supplies
interpolation inputs, and only explicit ``${KEY:-default}`` entries reach a
container. The application already validates the ``MANAGED_BATCH__*`` keys
through ``Settings().managed_batch``; this module proves the Compose side
forwards each supported key only to the services that read it, that the shared
API/worker policy is byte-identical, and that the six container resource
variables bind ``mem_limit``/``memswap_limit``/CPU identically.

The render tests invoke the real Docker CLI (``config --format json``; nothing is
started) and are skipped where the CLI is absent — notably ``test-app``, whose
image ships no docker client. The settings/template/fixture checks run in both
modes. Rendered configuration contains interpolated credentials, so it is parsed
only and never persisted or printed.

The environment oracle is ``Settings(_env_file=None)``, never
``ManagedBatchSettings()``: the latter is a plain pydantic model and ignores
environment variables, so it would silently assert defaults forever.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import types
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest
import yaml

_REPO_ROOT = Path(__file__).resolve().parents[1]
_DOCKER_DIR = _REPO_ROOT / "docker"
_BASE_COMPOSE = _DOCKER_DIR / "docker-compose.yml"
_DEV_OVERRIDE = _DOCKER_DIR / "docker-compose.override.yml"
_TEST_COMPOSE = _DOCKER_DIR / "docker-compose.test.yml"
_B07_OVERLAY = _DOCKER_DIR / "docker-compose.b07.override.yml"
_APPROVED_MANIFEST = _REPO_ROOT / ".ai/plans/codex/29-theiss-b07-approved-bounds.json"
_ENV_TEMPLATE = _REPO_ROOT / ".env.example"
_DOCKER_ENV_EXAMPLE = _DOCKER_DIR / ".env.example"
_DEVELOPMENT_TEMPLATE = _DOCKER_DIR / ".env.development"
_PRODUCTION_TEMPLATE = _DOCKER_DIR / ".env.production.example"
_TEMPLATES = (
    _ENV_TEMPLATE,
    _DOCKER_ENV_EXAMPLE,
    _DEVELOPMENT_TEMPLATE,
    _PRODUCTION_TEMPLATE,
)

# Frozen acceptance fixtures: an edit to either invalidates the baseline.
_OVERLAY_SHA256 = "267d9ea4d3a729e0e1d1d171fdfc1dff2e0b7bfae09972d4cebe5a4fe3f9eae0"
_MANIFEST_SHA256 = "0dd51b11ab7f633f0dd3d68260d90f0a4c1d8fd4703e56cc506fb522ffcd5b5d"

# The nine capacity keys, the pydantic field each addresses, and the shipped
# conservative default (the single literal source is src/mkobi/config.py; the
# Compose defaults duplicate it, which the parity test below pins).
_CAPACITY_FIELDS = {
    "MANAGED_BATCH__MAX_MEMBERS": "max_members",
    "MANAGED_BATCH__MAX_MEMBER_COMPRESSED_BYTES": "max_member_compressed_bytes",
    "MANAGED_BATCH__MAX_TOTAL_COMPRESSED_BYTES": "max_total_compressed_bytes",
    "MANAGED_BATCH__MAX_MEMBER_EXPANDED_BYTES": "max_member_expanded_bytes",
    "MANAGED_BATCH__MAX_TOTAL_EXPANDED_BYTES": "max_total_expanded_bytes",
    "MANAGED_BATCH__MAX_INTERMEDIATE_BYTES": "max_intermediate_bytes",
    "MANAGED_BATCH__MAX_AGGREGATE_ROWS": "max_aggregate_rows",
    "MANAGED_BATCH__CHUNK_ROWS": "chunk_rows",
    "MANAGED_BATCH__JOB_TIMEOUT_SECONDS": "job_timeout_seconds",
}

# Operational timing/retry controls. They form one coherent policy: the worker
# reads the lease/heartbeat/statement/lock values at runtime, the API reads the
# admission/recovery/lifetime values, and coherent_limits validates the whole
# relation at startup in both processes. They are therefore forwarded verbatim to
# app and rq-worker.
_OPERATIONAL_FIELDS = {
    "MANAGED_BATCH__ADMISSION_TIMEOUT_SECONDS": "admission_timeout_seconds",
    "MANAGED_BATCH__EXECUTION_LEASE_SECONDS": "execution_lease_seconds",
    "MANAGED_BATCH__HEARTBEAT_SECONDS": "heartbeat_seconds",
    "MANAGED_BATCH__LIFETIME_SECONDS": "lifetime_seconds",
    "MANAGED_BATCH__MAX_ATTEMPTS": "max_attempts",
    "MANAGED_BATCH__DB_STATEMENT_TIMEOUT_SECONDS": "db_statement_timeout_seconds",
    "MANAGED_BATCH__DB_LOCK_TIMEOUT_SECONDS": "db_lock_timeout_seconds",
    "MANAGED_BATCH__LEASE_SAFETY_MARGIN_SECONDS": "lease_safety_margin_seconds",
}

# Connection controls read by db/session.py (engine pool and application_name) and
# db/advisory_lock.py (rebuild lock wait) in every process that builds the engine.
_DATABASE_FIELDS = {
    "DATABASE__LOCK_TIMEOUT_MS": "lock_timeout_ms",
    "DATABASE__POOL_SIZE": "pool_size",
    "DATABASE__MAX_OVERFLOW": "max_overflow",
    "DATABASE__POOL_TIMEOUT": "pool_timeout",
    "DATABASE__POOL_RECYCLE": "pool_recycle",
    "DATABASE__APPLICATION_NAME": "application_name",
}

# Read-side controls. The API reads the query-budget/teardown keys;
# DATA__MAX_FILTER_DIM_VALUES is read by the worker's aggregate rebuild and
# managed preparation.
_DATA_FIELDS = {
    "DATA__MAX_ROWS_PER_GRAPH": "max_rows_per_graph",
    "DATA__MAX_ROWS_TOTAL": "max_rows_total",
    "DATA__MAX_FILTER_DIM_VALUES": "max_filter_dim_values",
    "DATA__MANAGED_QUERY_TIMEOUT_SECONDS": "managed_query_timeout_seconds",
    "DATA__MANAGED_QUERY_TEARDOWN_GRACE_SECONDS": "managed_query_teardown_grace_seconds",
}

# Legacy upload admission controls. The API reads the extension list; the worker
# reads the loader threshold when it materialises a CSV.
_UPLOAD_FIELDS = {
    "UPLOAD__ALLOWED_EXTENSIONS": "allowed_extensions",
    "UPLOAD__LAZY_THRESHOLD_MB": "lazy_threshold_mb",
}

_RESOURCE_NAMES = (
    "WORKER_MEMORY_BYTES",
    "WORKER_MEMORY_SWAP_BYTES",
    "WORKER_CPUS",
    "DB_MEMORY_BYTES",
    "DB_MEMORY_SWAP_BYTES",
    "DB_CPUS",
)

_NEW_ENV_NAMES = (
    *_OPERATIONAL_FIELDS,
    *_DATABASE_FIELDS,
    *_DATA_FIELDS,
    *_UPLOAD_FIELDS,
)

# Keys whose runtime reader exists in each service. Everything else must be
# absent from that service's environment (the negative half of the projection).
_SERVICE_NEW_KEYS = {
    "app": frozenset(_OPERATIONAL_FIELDS)
    | frozenset(_DATABASE_FIELDS)
    | frozenset({
        "DATA__MAX_ROWS_PER_GRAPH",
        "DATA__MAX_ROWS_TOTAL",
        "DATA__MANAGED_QUERY_TIMEOUT_SECONDS",
        "DATA__MANAGED_QUERY_TEARDOWN_GRACE_SECONDS",
        "UPLOAD__ALLOWED_EXTENSIONS",
    }),
    "rq-worker": frozenset(_OPERATIONAL_FIELDS)
    | frozenset(_DATABASE_FIELDS)
    | frozenset({
        "DATA__MAX_FILTER_DIM_VALUES",
        "UPLOAD__LAZY_THRESHOLD_MB",
    }),
}

_ALL_ENV_NAMES = (*_CAPACITY_FIELDS, *_RESOURCE_NAMES, *_NEW_ENV_NAMES)

_DEFAULTS = {
    "MANAGED_BATCH__MAX_MEMBERS": "64",
    "MANAGED_BATCH__MAX_MEMBER_COMPRESSED_BYTES": "104857600",
    "MANAGED_BATCH__MAX_TOTAL_COMPRESSED_BYTES": "536870912",
    "MANAGED_BATCH__MAX_MEMBER_EXPANDED_BYTES": "104857600",
    "MANAGED_BATCH__MAX_TOTAL_EXPANDED_BYTES": "104857600",
    "MANAGED_BATCH__MAX_INTERMEDIATE_BYTES": "134217728",
    "MANAGED_BATCH__MAX_AGGREGATE_ROWS": "250000",
    "MANAGED_BATCH__CHUNK_ROWS": "2000",
    "MANAGED_BATCH__JOB_TIMEOUT_SECONDS": "900",
    "WORKER_MEMORY_BYTES": "536870912",
    "WORKER_MEMORY_SWAP_BYTES": "1073741824",
    "WORKER_CPUS": "0.5",
    "DB_MEMORY_BYTES": "1073741824",
    "DB_MEMORY_SWAP_BYTES": "2147483648",
    "DB_CPUS": "1.0",
}

# Deliberately different from both the defaults and the approved B07 envelope,
# proving this is true configurability rather than a two-way preset.
_CUSTOM = {
    "MANAGED_BATCH__MAX_MEMBERS": "12",
    "MANAGED_BATCH__MAX_MEMBER_COMPRESSED_BYTES": "8388608",
    "MANAGED_BATCH__MAX_TOTAL_COMPRESSED_BYTES": "67108864",
    "MANAGED_BATCH__MAX_MEMBER_EXPANDED_BYTES": "67108864",
    "MANAGED_BATCH__MAX_TOTAL_EXPANDED_BYTES": "268435456",
    "MANAGED_BATCH__MAX_INTERMEDIATE_BYTES": "536870912",
    "MANAGED_BATCH__MAX_AGGREGATE_ROWS": "5000000",
    "MANAGED_BATCH__CHUNK_ROWS": "1500",
    "MANAGED_BATCH__JOB_TIMEOUT_SECONDS": "1800",
    "WORKER_MEMORY_BYTES": "2147483648",
    "WORKER_MEMORY_SWAP_BYTES": "3221225472",
    "WORKER_CPUS": "2.5",
    "DB_MEMORY_BYTES": "1610612736",
    "DB_MEMORY_SWAP_BYTES": "1610612736",
    "DB_CPUS": "1.5",
}

# Approved B07 envelope from plan 76 and the frozen sizing manifest.
_APPROVED = {
    "MANAGED_BATCH__MAX_MEMBERS": "35",
    "MANAGED_BATCH__MAX_MEMBER_COMPRESSED_BYTES": "16777216",
    "MANAGED_BATCH__MAX_TOTAL_COMPRESSED_BYTES": "402653184",
    "MANAGED_BATCH__MAX_MEMBER_EXPANDED_BYTES": "268435456",
    "MANAGED_BATCH__MAX_TOTAL_EXPANDED_BYTES": "5368709120",
    "MANAGED_BATCH__MAX_INTERMEDIATE_BYTES": "2147483648",
    "MANAGED_BATCH__MAX_AGGREGATE_ROWS": "20000000",
    "MANAGED_BATCH__CHUNK_ROWS": "2000",
    "MANAGED_BATCH__JOB_TIMEOUT_SECONDS": "2400",
    "WORKER_MEMORY_BYTES": "5368709120",
    "WORKER_MEMORY_SWAP_BYTES": "5368709120",
    "WORKER_CPUS": "4.0",
    "DB_MEMORY_BYTES": "2147483648",
    "DB_MEMORY_SWAP_BYTES": "2147483648",
    "DB_CPUS": "2.0",
}

# Shipped defaults of the newly forwarded controls, mirrored by the Compose
# `${KEY:-default}` text and the commented template entries.
_NEW_DEFAULTS = {
    "MANAGED_BATCH__ADMISSION_TIMEOUT_SECONDS": "120",
    "MANAGED_BATCH__EXECUTION_LEASE_SECONDS": "120",
    "MANAGED_BATCH__HEARTBEAT_SECONDS": "20",
    "MANAGED_BATCH__LIFETIME_SECONDS": "86400",
    "MANAGED_BATCH__MAX_ATTEMPTS": "3",
    "MANAGED_BATCH__DB_STATEMENT_TIMEOUT_SECONDS": "30",
    "MANAGED_BATCH__DB_LOCK_TIMEOUT_SECONDS": "5",
    "MANAGED_BATCH__LEASE_SAFETY_MARGIN_SECONDS": "10",
    "DATABASE__LOCK_TIMEOUT_MS": "180000",
    "DATABASE__POOL_SIZE": "10",
    "DATABASE__MAX_OVERFLOW": "20",
    "DATABASE__POOL_TIMEOUT": "30",
    "DATABASE__POOL_RECYCLE": "-1",
    "DATABASE__APPLICATION_NAME": "mkobi-app",
    "DATA__MAX_ROWS_PER_GRAPH": "2000",
    "DATA__MAX_ROWS_TOTAL": "20000",
    "DATA__MAX_FILTER_DIM_VALUES": "10000",
    "DATA__MANAGED_QUERY_TIMEOUT_SECONDS": "30",
    "DATA__MANAGED_QUERY_TEARDOWN_GRACE_SECONDS": "3.0",
    "UPLOAD__ALLOWED_EXTENSIONS": '["csv.gz", "csv"]',
    "UPLOAD__LAZY_THRESHOLD_MB": "10.0",
}

# Coherent non-default values for the newly forwarded controls. Kept within the
# startup validator's relations (heartbeat < lease < lifetime, job < lifetime,
# lock <= statement, statement/heartbeat + margin < lease).
_CUSTOM_NEW = {
    "MANAGED_BATCH__ADMISSION_TIMEOUT_SECONDS": "90",
    "MANAGED_BATCH__EXECUTION_LEASE_SECONDS": "300",
    "MANAGED_BATCH__HEARTBEAT_SECONDS": "15",
    "MANAGED_BATCH__LIFETIME_SECONDS": "7200",
    "MANAGED_BATCH__MAX_ATTEMPTS": "5",
    "MANAGED_BATCH__DB_STATEMENT_TIMEOUT_SECONDS": "40",
    "MANAGED_BATCH__DB_LOCK_TIMEOUT_SECONDS": "4",
    "MANAGED_BATCH__LEASE_SAFETY_MARGIN_SECONDS": "12",
    "DATABASE__LOCK_TIMEOUT_MS": "240000",
    "DATABASE__POOL_SIZE": "15",
    "DATABASE__MAX_OVERFLOW": "30",
    "DATABASE__POOL_TIMEOUT": "45",
    "DATABASE__POOL_RECYCLE": "600",
    "DATABASE__APPLICATION_NAME": "mkobi-probe",
    "DATA__MAX_ROWS_PER_GRAPH": "3000",
    "DATA__MAX_ROWS_TOTAL": "30000",
    "DATA__MAX_FILTER_DIM_VALUES": "15000",
    "DATA__MANAGED_QUERY_TIMEOUT_SECONDS": "45",
    "DATA__MANAGED_QUERY_TEARDOWN_GRACE_SECONDS": "4.0",
    "UPLOAD__ALLOWED_EXTENSIONS": '["csv"]',
    "UPLOAD__LAZY_THRESHOLD_MB": "7.5",
}

# Synthetic, non-secret interpolation inputs. The base file requires the five
# `${VAR:?}` credentials; the dev override also needs DATABASE__ADMIN_PASSWORD.
_SYNTHETIC_CREDENTIALS = {
    "DATABASE__PASSWORD": "synthetic-db-password",
    "MKOBI_APP_PASSWORD": "synthetic-app-password",
    "JWT__SECRET_KEY": "synthetic-jwt-secret",
    "ADMIN_USERNAME": "probe@example.invalid",
    "ADMIN_PASSWORD": "synthetic-admin-password",
    "DATABASE__ADMIN_PASSWORD": "synthetic-admin-password-2",
}

_EXAMPLE_BLOCK = re.compile(r"^#\s*([A-Z][A-Z0-9_]*)=(.+)$")

_requires_docker = pytest.mark.skipif(
    shutil.which("docker") is None,
    reason="the Docker CLI is required to render real Compose configuration",
)
_requires_repo_root_files = pytest.mark.skipif(
    not _ENV_TEMPLATE.is_file() or not _APPROVED_MANIFEST.is_file(),
    reason="root templates and the .ai manifest are not mounted into the test image",
)
# The frozen overlay (docker/) and manifest (.ai/) are mounted into the test
# image, so the fixture guard runs in the container lane; only the root
# templates are absent there.
_requires_frozen_fixtures = pytest.mark.skipif(
    not _B07_OVERLAY.is_file() or not _APPROVED_MANIFEST.is_file(),
    reason="the frozen overlay and manifest are not available in the test image",
)


def _render(
    tmp_path: Path, form: str, overrides: dict[str, str] | None = None
) -> tuple[dict[str, Any], list[str]]:
    """Render one Compose form with a synthetic env file; start nothing.

    ``base`` is the production form (``--profile production``), ``dev`` is
    base+development override, ``dev-ci`` adds the ``ci`` profile so the
    ``tools`` service is present for the isolation assertion, and ``b07`` applies
    the frozen B07 overlay as the **last** ``-f`` file to prove precedence.
    Capacity/resource/timing variables are scrubbed from the process environment
    so a developer shell cannot pollute a case; all values arrive through
    ``--env-file``.
    """
    assert form in {"base", "dev", "dev-ci", "b07"}, form
    pairs = dict(_SYNTHETIC_CREDENTIALS)
    pairs.update({key: str(value) for key, value in (overrides or {}).items()})
    env_file = tmp_path / f"{form}.env"
    env_file.write_text(
        "".join(f"{key}={value}\n" for key, value in pairs.items()), encoding="utf-8"
    )
    argv = [
        "docker",
        "compose",
        "-p",
        "mkobi-204-render",
        "--env-file",
        str(env_file),
        "-f",
        str(_BASE_COMPOSE),
    ]
    if form in {"dev", "dev-ci"}:
        argv.extend(["-f", str(_DEV_OVERRIDE)])
    if form == "b07":
        # The overlay is deliberately last: its literals must beat base entries.
        argv.extend(["-f", str(_B07_OVERLAY)])
    if form in {"base", "b07"}:
        argv.extend(["--profile", "production"])
    if form == "dev-ci":
        argv.extend(["--profile", "ci"])
    argv.extend(["config", "--format", "json"])
    if form != "b07":
        assert str(_B07_OVERLAY) not in argv, (
            "the env workflow must not use the overlay"
        )

    env = {
        key: value
        for key, value in os.environ.items()
        if key not in _ALL_ENV_NAMES
        and key not in _SYNTHETIC_CREDENTIALS
        and not key.startswith("COMPOSE_")
    }
    completed = subprocess.run(  # noqa: S603 - fixed argv built by this module
        argv,
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
    )
    # Never echo the body: resolved configuration contains interpolated secrets.
    if completed.returncode != 0:
        pytest.fail(f"docker compose config failed with exit {completed.returncode}")
    return json.loads(completed.stdout), argv


def _managed(rendered: dict[str, Any], service: str) -> dict[str, str]:
    """Return the nine managed capacity values a rendered service receives."""
    environment = rendered["services"][service]["environment"]
    return {name: str(environment[name]) for name in _CAPACITY_FIELDS}


def _environment(rendered: dict[str, Any], service: str) -> dict[str, str]:
    """Return one service's rendered environment as strings (empty if absent)."""
    environment = rendered["services"].get(service, {}).get("environment") or {}
    return {str(name): str(value) for name, value in environment.items()}


def _new_projection(rendered: dict[str, Any], service: str) -> dict[str, str]:
    """Return the newly forwarded controls present on one rendered service."""
    environment = _environment(rendered, service)
    return {name: environment[name] for name in _NEW_ENV_NAMES if name in environment}


def _settings_from_values(monkeypatch: pytest.MonkeyPatch, values: dict[str, str]):
    """Build ``Settings`` from explicit values, isolated from ambient controls."""
    for name in _ALL_ENV_NAMES:
        monkeypatch.delenv(name, raising=False)
    for name, value in values.items():
        monkeypatch.setenv(name, str(value))
    from mkobi.config import Settings

    return Settings(_env_file=None)


def _assert_resources(
    rendered: dict[str, Any],
    *,
    worker: tuple[int, int, float],
    database: tuple[int, int, float],
) -> None:
    """Assert the six-variable bindings and unchanged reservations."""
    services = rendered["services"]
    for name, expected in (("rq-worker", worker), ("db", database)):
        memory, swap, cpus = expected
        service = services[name]
        assert int(service["mem_limit"]) == memory, name
        assert int(service["memswap_limit"]) == swap, name
        assert int(swap) >= int(memory), name
        limits = service["deploy"]["resources"]["limits"]
        # Compose requires identical values for these two attributes.
        assert limits["memory"] == service["mem_limit"], name
        assert float(limits["cpus"]) == cpus, name

    assert services["rq-worker"]["deploy"]["resources"]["reservations"]["memory"] == (
        "268435456"
    )
    assert (
        services["db"]["deploy"]["resources"]["reservations"]["memory"] == "536870912"
    )
    app_limits = services["app"]["deploy"]["resources"]["limits"]
    assert app_limits["memory"] == "1073741824"
    assert float(app_limits["cpus"]) == 1.0
    assert (
        services["app"]["deploy"]["resources"]["reservations"]["memory"] == "536870912"
    )


def _template_example(path: Path) -> dict[str, str]:
    """Parse the delimited approved full-import example from a template."""
    text = path.read_text(encoding="utf-8")
    start_marker = "# BEGIN approved full-import example"
    end_marker = "# END approved full-import example"
    start = text.find(start_marker)
    end = text.find(end_marker)
    assert start >= 0 and end > start, f"example block markers missing in {path.name}"
    values: dict[str, str] = {}
    for line in text[start:end].splitlines():
        match = _EXAMPLE_BLOCK.match(line.strip())
        if match:
            values[match.group(1)] = match.group(2).strip()
    return values


@_requires_docker
def test_unset_render_matches_application_defaults(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Unset capacity renders the shipped defaults and today's runtime limits."""
    default_batch = _settings_from_values(monkeypatch, {}).managed_batch
    expected = {
        name: str(getattr(default_batch, field))
        for name, field in _CAPACITY_FIELDS.items()
    }
    assert expected == {name: _DEFAULTS[name] for name in _CAPACITY_FIELDS}

    for form in ("base", "dev"):
        rendered, _ = _render(tmp_path, form)
        assert _managed(rendered, "app") == expected, form
        assert _managed(rendered, "rq-worker") == expected, form
        _assert_resources(
            rendered,
            worker=(536870912, 1073741824, 0.5),
            database=(1073741824, 2147483648, 1.0),
        )


@_requires_docker
def test_coherent_custom_capacity_is_configurable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A non-default, non-B07 configuration renders and passes the real validator."""
    assert (
        len({frozenset(item.items()) for item in (_DEFAULTS, _CUSTOM, _APPROVED)}) == 3
    )

    rendered, _ = _render(tmp_path, "dev", _CUSTOM)
    expected = {name: _CUSTOM[name] for name in _CAPACITY_FIELDS}
    assert _managed(rendered, "app") == expected
    assert _managed(rendered, "rq-worker") == expected

    settings = _settings_from_values(monkeypatch, _managed(rendered, "rq-worker"))
    batch = settings.managed_batch
    for name, field in _CAPACITY_FIELDS.items():
        assert getattr(batch, field) == int(_CUSTOM[name]), name

    _assert_resources(
        rendered,
        worker=(2147483648, 3221225472, 2.5),
        database=(1610612736, 1610612736, 1.5),
    )


@_requires_docker
def test_approved_example_matches_templates_and_render(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The documented example cannot drift from the approved mapping or render."""
    example = _template_example(_ENV_TEMPLATE)
    production_example = _template_example(_PRODUCTION_TEMPLATE)
    assert example == _APPROVED
    assert production_example == _APPROVED

    rendered, _ = _render(tmp_path, "dev", example)
    expected_capacity = {name: _APPROVED[name] for name in _CAPACITY_FIELDS}
    assert _managed(rendered, "app") == expected_capacity
    assert _managed(rendered, "rq-worker") == expected_capacity

    _assert_resources(
        rendered,
        worker=(5368709120, 5368709120, 4.0),
        database=(2147483648, 2147483648, 2.0),
    )

    settings = _settings_from_values(monkeypatch, _managed(rendered, "rq-worker"))
    batch = settings.managed_batch
    assert batch.max_members == 35
    assert batch.max_member_compressed_bytes == 16 * 1024**2
    assert batch.max_total_compressed_bytes == 384 * 1024**2
    assert batch.max_member_expanded_bytes == 256 * 1024**2
    assert batch.max_total_expanded_bytes == 5 * 1024**3
    assert batch.max_intermediate_bytes == 2 * 1024**3
    assert batch.max_aggregate_rows == 20_000_000
    assert batch.chunk_rows == 2000
    assert batch.job_timeout_seconds == 2400


@_requires_docker
def test_base_production_and_dev_render_the_same_capacity(tmp_path: Path) -> None:
    """Base and base+dev agree; the override inherit-merges without masking."""
    base, _ = _render(tmp_path, "base", _CUSTOM)
    dev, _ = _render(tmp_path, "dev", _CUSTOM)

    for name in _CAPACITY_FIELDS:
        values = {
            str(base["services"]["app"]["environment"][name]),
            str(base["services"]["rq-worker"]["environment"][name]),
            str(dev["services"]["app"]["environment"][name]),
            str(dev["services"]["rq-worker"]["environment"][name]),
        }
        assert values == {_CUSTOM[name]}, name

    assert "nginx" in base["services"]
    assert "nginx" not in dev["services"]
    assert not any(
        key.startswith("MANAGED_BATCH__")
        for key in base["services"]["nginx"].get("environment", {})
    )


@_requires_docker
def test_new_controls_render_only_to_their_consumers(tmp_path: Path) -> None:
    """Each forwarded key reaches its real service and nobody else."""
    base, _ = _render(tmp_path, "base", _CUSTOM_NEW)
    services = base["services"]

    for service, expected in _SERVICE_NEW_KEYS.items():
        environment = _environment(base, service)
        missing = sorted(key for key in expected if key not in environment)
        assert missing == [], (service, missing)
        unexpected = sorted(
            key for key in _NEW_ENV_NAMES if key not in expected and key in environment
        )
        assert unexpected == [], (service, unexpected)

    # Shared admission/timing policy is byte-identical in the API and the worker.
    for key in _OPERATIONAL_FIELDS:
        assert _environment(base, "app")[key] == _CUSTOM_NEW[key], key
        assert _environment(base, "rq-worker")[key] == _CUSTOM_NEW[key], key

    # Explicit negative: read-side and upload keys are not sprayed everywhere.
    worker = _environment(base, "rq-worker")
    assert "DATA__MAX_ROWS_TOTAL" not in worker
    assert "DATA__MANAGED_QUERY_TIMEOUT_SECONDS" not in worker
    assert "UPLOAD__ALLOWED_EXTENSIONS" not in worker
    app = _environment(base, "app")
    assert "DATA__MAX_FILTER_DIM_VALUES" not in app
    assert "UPLOAD__LAZY_THRESHOLD_MB" not in app

    for service in set(services) - {"app", "rq-worker"}:
        leaked = sorted(
            key for key in _NEW_ENV_NAMES if key in _environment(base, service)
        )
        assert leaked == [], (service, leaked)


@_requires_docker
def test_new_controls_preserve_python_defaults(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Unset Compose entries equal the owning settings defaults exactly."""
    settings = _settings_from_values(monkeypatch, {})
    batch = settings.managed_batch
    database = settings.database
    data = settings.data
    upload = settings.upload

    for key, field in _OPERATIONAL_FIELDS.items():
        assert _NEW_DEFAULTS[key] == str(getattr(batch, field)), key
    for key, field in _DATABASE_FIELDS.items():
        assert _NEW_DEFAULTS[key] == str(getattr(database, field)), key
    for key, field in _DATA_FIELDS.items():
        assert _NEW_DEFAULTS[key] == str(getattr(data, field)), key
    assert json.loads(_NEW_DEFAULTS["UPLOAD__ALLOWED_EXTENSIONS"]) == [
        extension.value for extension in upload.allowed_extensions
    ]
    assert float(_NEW_DEFAULTS["UPLOAD__LAZY_THRESHOLD_MB"]) == upload.lazy_threshold_mb

    for form in ("base", "dev"):
        rendered, _ = _render(tmp_path, form)
        for service, expected in _SERVICE_NEW_KEYS.items():
            environment = _environment(rendered, service)
            for key in expected:
                if key == "UPLOAD__ALLOWED_EXTENSIONS":
                    assert json.loads(environment[key]) == json.loads(
                        _NEW_DEFAULTS[key]
                    ), (form, service, key)
                elif key in {
                    "UPLOAD__LAZY_THRESHOLD_MB",
                    "DATA__MANAGED_QUERY_TEARDOWN_GRACE_SECONDS",
                }:
                    assert float(environment[key]) == float(_NEW_DEFAULTS[key]), (
                        form,
                        service,
                        key,
                    )
                else:
                    assert environment[key] == _NEW_DEFAULTS[key], (form, service, key)


@_requires_docker
def test_b07_overlay_still_wins_when_applied_last(tmp_path: Path) -> None:
    """The frozen overlay beats env defaults and leaves timing keys configurable."""
    rendered, argv = _render(tmp_path, "b07", _CUSTOM_NEW)
    assert str(_B07_OVERLAY) in argv

    for service in ("app", "rq-worker"):
        environment = _environment(rendered, service)
        assert environment["MANAGED_BATCH__MAX_MEMBERS"] == "35", service
        assert environment["MANAGED_BATCH__JOB_TIMEOUT_SECONDS"] == "2400", service
        for key in _OPERATIONAL_FIELDS:
            assert environment[key] == _CUSTOM_NEW[key], (service, key)


@_requires_docker
def test_b07_spool_target_is_bound_to_tmpdir(tmp_path: Path) -> None:
    """OPS-017: the B07 overlay spools on the approved tmpdir, self-consistently.

    The approved deviation for large managed imports spools request bodies on
    the artifact volume instead of the base tmpfs. The declared spool dir must
    equal ``TMPDIR`` so the startup capacity check grades the directory
    Starlette writes to, and the base tmpfs mount stays declared (unused under
    the overlay) so the base topology is not silently rewritten.
    """
    rendered, _ = _render(tmp_path, "b07")
    app = _environment(rendered, "app")

    assert app["TMPDIR"] == app["UPLOAD__SPOOL_DIR"] == "/app/data/tmp_uploads"
    assert int(app["UPLOAD__SPOOL_CAPACITY_BYTES"]) == 53687091200

    tmpfs = rendered["services"]["app"].get("tmpfs") or []
    targets = [str(entry).split(":", 1)[0] for entry in tmpfs]
    assert "/run/mkobi-upload-spool" in targets, tmpfs
    # The declared 50 GiB capacity must not resize the inherited base tmpfs.
    spool = next(
        entry for entry in tmpfs if str(entry).startswith("/run/mkobi-upload-spool:")
    )
    assert "size=268435456" in str(spool), spool


def test_b07_spool_binding_is_enforced_statically() -> None:
    """The B07 spool binding is provable from the source YAML alone.

    A static parse of the deployment files the container lane mounts, so the
    acceptance evidence runs in ``test-app``/CI without the Docker CLI or the
    root templates. The overlay's app spool target must equal ``TMPDIR`` so the
    startup capacity check grades the directory Starlette writes to; the
    declared capacity is the approved 50 GiB artifact-volume budget; and the
    base app still declares the isolated ``/run/mkobi-upload-spool`` tmpfs.
    """
    base = yaml.safe_load(_BASE_COMPOSE.read_text(encoding="utf-8"))
    overlay = yaml.safe_load(_B07_OVERLAY.read_text(encoding="utf-8"))

    overlay_app = overlay["services"]["app"]["environment"]
    assert (
        overlay_app["TMPDIR"]
        == overlay_app["UPLOAD__SPOOL_DIR"]
        == "/app/data/tmp_uploads"
    )
    assert int(overlay_app["UPLOAD__SPOOL_CAPACITY_BYTES"]) == 53687091200

    base_tmpfs = base["services"]["app"].get("tmpfs") or []
    targets = [str(entry).split(":", 1)[0] for entry in base_tmpfs]
    assert "/run/mkobi-upload-spool" in targets, base_tmpfs


@_requires_docker
def test_capacity_stays_out_of_unrelated_services(tmp_path: Path) -> None:
    """No supported key leaks, and no service opts into an env_file."""
    rendered, _ = _render(tmp_path, "dev-ci", _CUSTOM_NEW)
    services = rendered["services"]
    assert {"tools", "frontend", "migrate", "redis", "app", "rq-worker"} <= set(
        services
    )

    for name, service in services.items():
        assert "env_file" not in service, name
        if name not in {"app", "rq-worker"}:
            environment = service.get("environment") or {}
            leaked = [
                key
                for key in (*_CAPACITY_FIELDS, *_NEW_ENV_NAMES)
                if key in environment
            ]
            assert leaked == [], (name, leaked)
        if name not in {"rq-worker", "db"}:
            assert "mem_limit" not in service, name
            assert "memswap_limit" not in service, name

    for service, expected in _SERVICE_NEW_KEYS.items():
        environment = _environment(rendered, service)
        assert sorted(key for key in expected if key in environment) == sorted(expected)
        assert (
            sorted(
                key
                for key in _NEW_ENV_NAMES
                if key not in expected and key in environment
            )
            == []
        )


def test_member_capacity_is_bounded_by_the_derived_envelope(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """80 is now valid; the derived 657 ceiling still refuses 658.

    The former 64-member deployment cap is gone, so a count that used to be
    refused (80) must now be accepted and only a value above the 2 MiB request
    envelope's derived maximum is rejected. Nothing clamps or falls back.
    """
    from pydantic import ValidationError

    from mkobi.models.ingestion_admission_limits import (
        DERIVED_MAX_DESCRIPTOR_COUNT,
    )

    assert DERIVED_MAX_DESCRIPTOR_COUNT == 657
    accepted = _settings_from_values(monkeypatch, {"MANAGED_BATCH__MAX_MEMBERS": "80"})
    assert accepted.managed_batch.max_members == 80
    with pytest.raises(ValidationError):
        _settings_from_values(
            monkeypatch,
            {"MANAGED_BATCH__MAX_MEMBERS": str(DERIVED_MAX_DESCRIPTOR_COUNT + 1)},
        )
    with pytest.raises(ValidationError):
        _settings_from_values(
            monkeypatch,
            {
                "MANAGED_BATCH__MAX_MEMBER_EXPANDED_BYTES": str(300 * 1024**2),
                "MANAGED_BATCH__MAX_TOTAL_EXPANDED_BYTES": str(100 * 1024**2),
            },
        )


def _sha256_lf(path: Path) -> str:
    """Return the SHA-256 of a file with CRLF normalized to LF.

    Git may check a text file out with CRLF (Windows ``core.autocrlf``) while
    the pinned hash is of the LF repository blob. Normalizing before hashing
    makes the guard deterministic on any checkout instead of passing only on
    LF and failing on CRLF.
    """
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


@_requires_frozen_fixtures
def test_frozen_acceptance_fixtures_are_unchanged() -> None:
    """The overlay and sizing manifest stay byte-identical to the LF baseline."""
    for path, expected in (
        (_B07_OVERLAY, _OVERLAY_SHA256),
        (_APPROVED_MANIFEST, _MANIFEST_SHA256),
    ):
        assert _sha256_lf(path) == expected, path.name


def test_hermetic_test_stack_declares_no_capacity() -> None:
    """The test compose stays a separate, env-free document."""
    document = yaml.safe_load(_TEST_COMPOSE.read_text(encoding="utf-8"))
    assert "include" not in document
    for name, service in document["services"].items():
        assert "env_file" not in service, name
        environment = service.get("environment") or {}
        keys = (
            set(environment)
            if isinstance(environment, dict)
            else {entry.split("=", 1)[0] for entry in environment}
        )
        assert keys.isdisjoint(_ALL_ENV_NAMES), name


@_requires_repo_root_files
def test_templates_keep_capacity_entries_commented() -> None:
    """Every supported capacity/resource/timing line is documentation, not a default."""
    for path in _TEMPLATES:
        for line in path.read_text(encoding="utf-8").splitlines():
            if any(name in line for name in _ALL_ENV_NAMES):
                assert line.lstrip().startswith("#"), (path.name, line)


@_requires_repo_root_files
def test_templates_document_every_new_control() -> None:
    """Each template names every newly forwarded key, commented with its default."""
    for path in _TEMPLATES:
        text = path.read_text(encoding="utf-8")
        for key, default in _NEW_DEFAULTS.items():
            matching = [
                line
                for line in text.splitlines()
                if line.lstrip().startswith("#") and f"{key}=" in line
            ]
            assert matching, (path.name, key)
            rendered_default = matching[0].split("=", 1)[1].strip()
            assert rendered_default.strip("'\"") == default.strip("'\""), (
                path.name,
                key,
            )


@_requires_repo_root_files
def test_templates_are_valid_dotenv_and_hold_no_secret_value() -> None:
    """All four templates parse as dotenv and carry only placeholder secrets."""
    from dotenv import dotenv_values

    secret_names = {
        "DATABASE__PASSWORD",
        "DATABASE__ADMIN_PASSWORD",
        "JWT__SECRET_KEY",
        "ADMIN_PASSWORD",
        "MKOBI_APP_PASSWORD",
    }
    for path in _TEMPLATES:
        values = dotenv_values(path)
        assert values is not None, path.name
        for name in secret_names & set(values):
            value = values[name] or ""
            assert value == "" or value.startswith("CHANGE_ME"), (path.name, name)
        for key in _NEW_ENV_NAMES:
            assert key not in values, (path.name, key)


@_requires_repo_root_files
def test_shipped_capacity_values_fit_the_loader_ceiling() -> None:
    """Every shipped per-member value is supported; the batch total stays uncapped."""
    from mkobi.config import ManagedBatchSettings
    from mkobi.models.enums import CsvLoaderLimit

    ceiling = CsvLoaderLimit.MAX_FILE_BYTES
    member_values: list[int] = []
    total_values: list[int] = []
    for path in (_ENV_TEMPLATE, _PRODUCTION_TEMPLATE):
        text = path.read_text(encoding="utf-8")
        member_values += [
            int(value)
            for value in re.findall(
                r"MANAGED_BATCH__MAX_MEMBER_EXPANDED_BYTES\s*=\s*(\d+)", text
            )
        ]
        total_values += [
            int(value)
            for value in re.findall(
                r"MANAGED_BATCH__MAX_TOTAL_EXPANDED_BYTES\s*=\s*(\d+)", text
            )
        ]

    compose = _BASE_COMPOSE.read_text(encoding="utf-8")
    member_values += [
        int(value)
        for value in re.findall(
            r"MANAGED_BATCH__MAX_MEMBER_EXPANDED_BYTES:-(\d+)", compose
        )
    ]
    total_values += [
        int(value)
        for value in re.findall(
            r"MANAGED_BATCH__MAX_TOTAL_EXPANDED_BYTES:-(\d+)", compose
        )
    ]

    assert member_values and total_values
    assert max(member_values) <= ceiling
    # The approved 5 GiB total proves the total is not implicitly capped at 1 GiB.
    assert max(total_values) > ceiling
    ManagedBatchSettings(
        max_member_expanded_bytes=ceiling,
        max_total_expanded_bytes=max(total_values),
    )


# --- deployment configuration verification (task 230) -----------------------
#
# ``.ai/tools/verify_deployment_config.py`` has four modes whose exit codes are
# the product: ``local``, ``rendered``, ``guarded`` and ``runtime``. The offline
# cases below inject one process seam (the same
# ``(argv, env=..., cwd=...) -> (code, stdout, stderr)`` shape the scan wrapper
# uses), so rendering, guarded settings resolution and runtime inspection are
# distinguished without a Docker daemon. ``guarded`` runs the real settings
# object and application factory in a subprocess, so its offline cases answer
# the probe with synthetic payloads; the real matrix runs in CI (and in the
# ``test-app`` image where libmagic is present). The one real-CLI case is
# skipped where ``docker`` is absent, and a skip is never counted as a pass.

_VERIFIER_PATH = _REPO_ROOT / ".ai" / "tools" / "verify_deployment_config.py"


def _load_verifier() -> types.ModuleType:
    """Load the tracked deployment verifier from ``.ai/tools`` in-process."""
    spec = importlib.util.spec_from_file_location(
        "verify_deployment_config", _VERIFIER_PATH
    )
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load the deployment verifier at {_VERIFIER_PATH}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture()
def verifier() -> types.ModuleType:
    """Return the loaded verifier module."""
    return _load_verifier()


def _clear_policy_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    """Remove ambient capacity/timing controls so a case is reproducible."""
    for name in _ALL_ENV_NAMES:
        monkeypatch.delenv(name, raising=False)


def _policy_environment(**overrides: str) -> dict[str, str]:
    """Return the default shared policy an owned render would project."""
    values = {name: _DEFAULTS[name] for name in _CAPACITY_FIELDS}
    values.update(_NEW_DEFAULTS)
    values.update(overrides)
    return values


def _rendered_document(
    *,
    worker_overrides: dict[str, str] | None = None,
    app_overrides: dict[str, str] | None = None,
    worker_memory: int = 536870912,
) -> dict[str, Any]:
    """Return a synthetic parsed Compose document with the real service names."""
    app = _policy_environment(**(app_overrides or {}))
    worker = dict(app)
    worker.update(worker_overrides or {})
    db_memory = 1073741824
    return {
        "services": {
            "app": {"environment": dict(app)},
            "rq-worker": {
                "environment": worker,
                "mem_limit": str(worker_memory),
                "memswap_limit": str(worker_memory * 2),
                "deploy": {
                    "resources": {
                        "limits": {"memory": str(worker_memory), "cpus": "0.5"}
                    }
                },
            },
            "db": {
                "environment": {},
                "command": [
                    "postgres",
                    "-c",
                    "max_connections=100",
                    "-c",
                    "superuser_reserved_connections=3",
                ],
                "mem_limit": str(db_memory),
                "memswap_limit": str(db_memory * 2),
                "deploy": {
                    "resources": {"limits": {"memory": str(db_memory), "cpus": "1.0"}}
                },
            },
            "nginx": {"environment": {}},
        }
    }


class _RenderRunner:
    """Answer Compose renders and ``git rev-parse`` from a fixed mapping."""

    def __init__(self, documents: dict[str, dict[str, Any]]) -> None:
        self.documents = documents
        self.calls: list[list[str]] = []
        self.environments: list[dict[str, str]] = []

    def __call__(
        self,
        argv: Sequence[str],
        *,
        env: dict[str, str] | None = None,
        cwd: Path | None = None,
    ) -> tuple[int, str, str]:
        arguments = list(argv)
        self.calls.append(arguments)
        self.environments.append(dict(env or {}))
        if arguments[0] == "git":
            return 0, "test-revision\n", ""
        form = "base"
        if str(_DEV_OVERRIDE) in arguments:
            form = "base+dev"
        elif "--profile" in arguments:
            form = "base+production"
        document = self.documents.get(form, self.documents["base"])
        return 0, json.dumps(document), ""


def _git_runner(
    argv: Sequence[str],
    *,
    env: dict[str, str] | None = None,
    cwd: Path | None = None,
) -> tuple[int, str, str]:
    """Answer ``git rev-parse`` only; any other call is unexpected."""
    if list(argv)[0] == "git":
        return 0, "test-revision\n", ""
    raise AssertionError(f"unexpected command: {argv}")


def _container_record(
    service: str,
    *,
    memory: int,
    swap: int,
    cpus: float,
    image: str = "postgres:19-bookworm",
    environment: dict[str, str] | None = None,
    status: str = "running",
) -> dict[str, Any]:
    """Return one ``docker inspect`` record for an owned disposable container."""
    return {
        "Id": f"probe-{service}",
        "Name": f"/mkobi-config-verify-probe-{service}-1",
        "State": {"Status": status},
        "Config": {
            "Image": image,
            "Env": [f"{name}={value}" for name, value in (environment or {}).items()],
            "Labels": {
                "com.docker.compose.project": "mkobi-config-verify-probe",
                "com.docker.compose.service": service,
            },
        },
        "HostConfig": {
            "Memory": memory,
            "MemorySwap": swap,
            "NanoCpus": int(cpus * 1_000_000_000),
        },
    }


def _runtime_runner(records: list[dict[str, Any]], *, max_connections: str = "100"):
    """Answer the read-only Docker commands runtime mode issues."""

    def run(
        argv: Sequence[str],
        *,
        env: dict[str, str] | None = None,
        cwd: Path | None = None,
    ) -> tuple[int, str, str]:
        arguments = list(argv)
        if arguments[0] == "git":
            return 0, "test-revision\n", ""
        if arguments[:2] == ["docker", "version"]:
            return 0, "29.9.2\n", ""
        if arguments[:2] == ["docker", "ps"]:
            lines = "\n".join(json.dumps({"ID": record["Id"]}) for record in records)
            return 0, (lines + "\n") if lines else "", ""
        if arguments[:2] == ["docker", "inspect"]:
            return 0, json.dumps(records), ""
        if arguments[:2] == ["docker", "exec"]:
            query = " ".join(str(part) for part in arguments)
            if "superuser_reserved_connections" in query:
                return 0, "3\n", ""
            return 0, max_connections + "\n", ""
        return 1, "", f"unexpected command: {arguments}"

    return run


def _report(capsys: pytest.CaptureFixture[str]) -> dict[str, Any]:
    """Return the sanitized JSON report printed by one run."""
    return json.loads(capsys.readouterr().out)


def _statuses(report: dict[str, Any]) -> dict[str, str]:
    """Return ``check id -> status`` for one report."""
    return {check["id"]: check["status"] for check in report["checks"]}


def test_verifier_rendered_reports_effective_agreement_without_deployed_claims(
    verifier: types.ModuleType,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Agreement across roles and forms is clean, and no render is deployed proof."""
    documents = {"base": _rendered_document()}
    documents["base+dev"] = _rendered_document()
    documents["base+production"] = _rendered_document()
    runner = _RenderRunner(documents)

    assert verifier.main(["rendered"], process_runner=runner, repo_root=_REPO_ROOT) == 0

    report = _report(capsys)
    statuses = _statuses(report)
    assert report["verdict"] == "clean"
    assert statuses["rendered.policy.roles.base"] == "pass"
    assert statuses["rendered.policy.forms"] == "pass"
    assert statuses["rendered.member_envelope"] == "pass"
    assert statuses["rendered.migration_head"] == "pass"
    assert statuses["rendered.check_integrity"] == "pass"
    assert "is not evidence of what a deployment is running" in report["scope"]
    assert report["evidence"]["forms"] == ["base", "base+dev", "base+production"]
    # The render body is never recorded: only the sanitized policy is.
    assert "environment" not in report["evidence"]
    assert set(report["evidence"]["shared_policy"]) == {"app", "rq-worker"}


def test_verifier_rendered_detects_a_deliberate_role_mismatch(
    verifier: types.ModuleType,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A policy that differs between the API and the worker is a finding."""
    documents = {
        form: _rendered_document(
            worker_overrides={"MANAGED_BATCH__DB_STATEMENT_TIMEOUT_SECONDS": "40"}
        )
        for form in ("base", "base+dev", "base+production")
    }
    runner = _RenderRunner(documents)

    assert verifier.main(["rendered"], process_runner=runner, repo_root=_REPO_ROOT) == 1

    report = _report(capsys)
    statuses = _statuses(report)
    assert report["verdict"] == "findings"
    assert statuses["rendered.policy.roles.base"] == "fail"
    mismatch = next(
        check
        for check in report["checks"]
        if check["id"] == "rendered.policy.roles.base"
    )
    assert "role mismatch" in mismatch["detail"]
    assert "MANAGED_BATCH__DB_STATEMENT_TIMEOUT_SECONDS" in mismatch["detail"]


def test_verifier_rendered_detects_a_member_count_above_the_envelope(
    verifier: types.ModuleType,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A member count past the derived ceiling is a finding, not a clamp."""
    documents = {
        form: _rendered_document(
            app_overrides={"MANAGED_BATCH__MAX_MEMBERS": "658"},
        )
        for form in ("base", "base+dev", "base+production")
    }
    runner = _RenderRunner(documents)

    assert verifier.main(["rendered"], process_runner=runner, repo_root=_REPO_ROOT) == 1
    report = _report(capsys)
    assert _statuses(report)["rendered.member_envelope"] == "fail"


def test_verifier_rendered_scrubs_secrets_from_the_render_environment(
    verifier: types.ModuleType,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """No caller secret reaches the child process or the report."""
    monkeypatch.setenv("DATABASE__PASSWORD", "caller-db-secret-value")
    monkeypatch.setenv("JWT__SECRET_KEY", "caller-jwt-secret-value")
    documents = {
        form: _rendered_document() for form in ("base", "base+dev", "base+production")
    }
    runner = _RenderRunner(documents)

    assert verifier.main(["rendered"], process_runner=runner, repo_root=_REPO_ROOT) == 0

    printed = capsys.readouterr().out
    assert "caller-db-secret-value" not in printed
    assert "caller-jwt-secret-value" not in printed
    for arguments, environment in zip(runner.calls, runner.environments, strict=True):
        if arguments[:2] != ["docker", "compose"]:
            continue
        assert environment["DATABASE__PASSWORD"] == "config-verify-placeholder"
        assert environment["JWT__SECRET_KEY"] != "caller-jwt-secret-value"
    assert "DATABASE__PASSWORD" not in printed
    sanitized = verifier._sanitize_environment({
        "DATABASE__PASSWORD": "x",
        "MANAGED_BATCH__MAX_MEMBERS": "64",
    })
    assert sanitized == {"MANAGED_BATCH__MAX_MEMBERS": "64"}


def test_verifier_local_reports_invalid_selected_values_as_findings(
    verifier: types.ModuleType,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """An incoherent selected policy is a finding, not a crash or a pass."""
    _clear_policy_environment(monkeypatch)
    monkeypatch.setenv("MANAGED_BATCH__CHUNK_ROWS", "3000")
    monkeypatch.setenv("MANAGED_BATCH__MAX_AGGREGATE_ROWS", "1000")

    exit_code = verifier.main(
        ["local"], process_runner=_git_runner, repo_root=_REPO_ROOT
    )

    report = _report(capsys)
    assert exit_code == 1
    assert _statuses(report)["local.settings.managed_batch"] == "fail"
    assert _statuses(report)["local.migration_head"] == "pass"


def test_verifier_local_detects_a_stale_schema_target(
    verifier: types.ModuleType,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A head that no longer matches the pinned release target is a finding."""
    _clear_policy_environment(monkeypatch)
    root = tmp_path / "repo"
    (root / "alembic" / "versions").mkdir(parents=True)
    (root / "src" / "mkobi" / "db" / "models").mkdir(parents=True)
    (root / "tests" / "dashboard_packages").mkdir(parents=True)
    shutil.copy(
        _REPO_ROOT
        / "alembic/versions/000000000006_relax_managed_batch_inventory_constraints.py",
        root
        / "alembic"
        / "versions"
        / "000000000006_relax_managed_batch_inventory_constraints.py",
    )
    shutil.copy(
        _REPO_ROOT / "src/mkobi/db/models/ingestion_batch.py",
        root / "src" / "mkobi" / "db" / "models" / "ingestion_batch.py",
    )
    (
        root / "tests" / "dashboard_packages" / "theiss_installed_release_check.py"
    ).write_text('PINNED_MIGRATION_HEAD = "000000000005"\n', encoding="utf-8")

    exit_code = verifier.main(["local"], process_runner=_git_runner, repo_root=root)

    report = _report(capsys)
    assert exit_code == 1
    statuses = _statuses(report)
    assert statuses["local.migration_head"] == "fail"
    assert statuses["local.check_integrity"] == "pass"
    stale = next(
        check for check in report["checks"] if check["id"] == "local.migration_head"
    )
    assert "stale schema target" in stale["detail"]


def _trust_host_runtime(verifier: types.ModuleType) -> None:
    """Treat the injecting test process as the host, not the tools container.

    The real guard refuses runtime mode inside a container without a Docker
    socket, which is exactly where the container lane runs. The seam under test
    is the Docker process runner, so the environment guard is bypassed here and
    covered by its own predicate test.
    """
    verifier._host_runtime_guard = lambda: None


def test_verifier_refuses_runtime_inside_the_credential_free_container(
    verifier: types.ModuleType,
) -> None:
    """The host-only rule is enforced by a pure predicate over the environment."""
    refuses = verifier._refuses_as_tools_container
    assert refuses(in_container=True, socket_present=False, docker_host=None) is True
    assert refuses(in_container=True, socket_present=True, docker_host=None) is False
    assert (
        refuses(in_container=True, socket_present=False, docker_host="tcp://host:2375")
        is False
    )
    assert refuses(in_container=False, socket_present=False, docker_host=None) is False


def test_verifier_runtime_unavailable_is_never_clean(
    verifier: types.ModuleType,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """An owned project with no containers is unavailable, never a pass."""
    _trust_host_runtime(verifier)
    runner = _runtime_runner([])

    exit_code = verifier.main(
        [
            "runtime",
            "-Project",
            "mkobi-config-verify-probe",
            "-ExpectedMemoryBytes",
            "1",
        ],
        process_runner=runner,
        repo_root=_REPO_ROOT,
    )

    report = _report(capsys)
    assert exit_code == 2
    assert report["verdict"] == "unavailable"
    assert _statuses(report)["runtime.project"] == "unavailable"


def test_verifier_runtime_distinguishes_mismatch_from_agreement(
    verifier: types.ModuleType,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The same owned probe is a finding when it drifts and clean when it agrees."""
    _trust_host_runtime(verifier)
    records = [_container_record("db", memory=536870912, swap=1073741824, cpus=0.5)]
    runner = _runtime_runner(records)

    mismatched = verifier.main(
        [
            "runtime",
            "-Project",
            "mkobi-config-verify-probe",
            "-ExpectedMemoryBytes",
            "268435456",
        ],
        process_runner=runner,
        repo_root=_REPO_ROOT,
    )
    mismatch_report = _report(capsys)
    assert mismatched == 1
    assert _statuses(mismatch_report)["runtime.resources"] == "fail"
    detail = next(
        check
        for check in mismatch_report["checks"]
        if check["id"] == "runtime.resources"
    )["detail"]
    assert "268435456" in detail and "536870912" in detail

    agreeing = verifier.main(
        [
            "runtime",
            "-Project",
            "mkobi-config-verify-probe",
            "-ExpectedMemoryBytes",
            "536870912",
            "-ExpectedMemorySwapBytes",
            "1073741824",
            "-ExpectedCpus",
            "0.5",
        ],
        process_runner=runner,
        repo_root=_REPO_ROOT,
    )
    agreement_report = _report(capsys)
    assert agreeing == 0
    assert _statuses(agreement_report)["runtime.resources"] == "pass"
    assert agreement_report["verdict"] == "clean"


def test_verifier_runtime_relates_replica_pool_to_store_capacity(
    verifier: types.ModuleType,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Known replica/process inputs either fit the store or are a finding."""
    _trust_host_runtime(verifier)
    records = [
        _container_record(
            "db",
            memory=536870912,
            swap=1073741824,
            cpus=0.5,
            environment={"DATABASE__POOL_SIZE": "10", "DATABASE__MAX_OVERFLOW": "20"},
        )
    ]
    runner = _runtime_runner(records, max_connections="100")

    fitting = verifier.main(
        [
            "runtime",
            "-Project",
            "mkobi-config-verify-probe",
            "-AppReplicas",
            "1",
            "-WorkerReplicas",
            "1",
            "-PoolSize",
            "10",
            "-MaxOverflow",
            "20",
        ],
        process_runner=runner,
        repo_root=_REPO_ROOT,
    )
    fitting_report = _report(capsys)
    assert fitting == 0
    assert _statuses(fitting_report)["runtime.postgres_capacity"] == "pass"

    oversubscribed = verifier.main(
        [
            "runtime",
            "-Project",
            "mkobi-config-verify-probe",
            "-AppReplicas",
            "4",
            "-WorkerReplicas",
            "4",
            "-PoolSize",
            "10",
            "-MaxOverflow",
            "20",
        ],
        process_runner=runner,
        repo_root=_REPO_ROOT,
    )
    oversubscribed_report = _report(capsys)
    assert oversubscribed == 1
    assert _statuses(oversubscribed_report)["runtime.postgres_capacity"] == "fail"


def test_verifier_rejects_the_shared_projects_and_unspecified_expectations(
    verifier: types.ModuleType,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Reserved project names and empty runtime expectations are usage errors."""
    called: list[Sequence[str]] = []

    def runner(
        argv: Sequence[str],
        *,
        env: dict[str, str] | None = None,
        cwd: Path | None = None,
    ) -> tuple[int, str, str]:
        called.append(argv)
        return 0, "", ""

    for project in ("mkobi", "mkobi-test"):
        assert (
            verifier.main(
                ["runtime", "-Project", project, "-ExpectedMemoryBytes", "1"],
                process_runner=runner,
                repo_root=_REPO_ROOT,
            )
            == 3
        )
    assert (
        verifier.main(
            ["runtime", "-Project", "mkobi-config-verify-probe"],
            process_runner=runner,
            repo_root=_REPO_ROOT,
        )
        == 3
    )
    assert called == []
    assert capsys.readouterr().out == ""


@_requires_docker
def test_verifier_rendered_uses_the_real_compose_cli() -> None:
    """The real CLI renders every form without a daemon and reports clean."""
    verifier = _load_verifier()

    assert verifier.main(["rendered"], repo_root=_REPO_ROOT) == 0


class _GuardedRunner:
    """Answer the guarded probe from the sanitized per-case environment.

    It reproduces the contract of the real subprocess: a strong sanitized
    environment with a positive reserve is accepted; an empty origin list, a
    weak database password, a shipped placeholder secret or a zero reserve is
    refused. ``unavailable`` simulates the missing libmagic import the host
    reports, so the unavailable path is exercised without the dependency.
    """

    def __init__(
        self, *, unavailable: bool = False, accept_everything: bool = False
    ) -> None:
        self.unavailable = unavailable
        self.accept_everything = accept_everything
        self.arguments: list[list[str]] = []
        self.calls: list[dict[str, str]] = []
        self.directories: list[Path] = []

    def __call__(
        self,
        argv: Sequence[str],
        *,
        env: dict[str, str] | None = None,
        cwd: Path | None = None,
    ) -> tuple[int, str, str]:
        environment = dict(env or {})
        self.arguments.append(list(argv))
        self.calls.append(environment)
        self.directories.append(Path(cwd) if cwd is not None else Path())
        tier = str(environment.get("ENV", ""))
        if self.unavailable:
            payload: dict[str, Any] = {
                "outcome": "unavailable",
                "stage": "import",
                "error_type": "ImportError",
                "detail": "failed to find libmagic",
            }
        elif self.accept_everything or self._accepted(environment):
            payload = {
                "outcome": "accepted",
                "stage": "factory",
                "environment": tier,
                "requires_production_guards": True,
                "cors_origins": 2,
            }
        else:
            payload = {
                "outcome": "refused",
                "stage": self._stage(environment),
                "environment": tier,
                "requires_production_guards": True,
                "error_type": "ValidationError",
                "detail": "the sanitized value was refused",
            }
        line = f"MKOBI_GUARDED_PROBE={json.dumps(payload)}\n"
        return 0, line, ""

    @staticmethod
    def _accepted(environment: dict[str, str]) -> bool:
        jwt = str(environment.get("JWT__SECRET_KEY", "")).lower()
        admin = str(environment.get("ADMIN_PASSWORD", "")).lower()
        reserve = str(environment.get("UPLOAD__DATA_VOLUME_RESERVE_BYTES", ""))
        return (
            environment.get("CORS_ORIGINS") != "[]"
            and environment.get("DATABASE__PASSWORD") != "postgres"
            and not jwt.startswith("change_me")
            and not admin.startswith("change_me")
            and reserve not in {"", "0"}
        )

    @staticmethod
    def _stage(environment: dict[str, str]) -> str:
        if environment.get("CORS_ORIGINS") == "[]":
            return "factory"
        return "settings"


def test_verifier_guarded_runs_the_matrix_in_clean_per_case_environments(
    verifier: types.ModuleType,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Both guarded tiers are accepted and every intentional negative refused."""
    runner = _GuardedRunner()

    exit_code = verifier.main(["guarded"], process_runner=runner, repo_root=_REPO_ROOT)

    report = _report(capsys)
    assert exit_code == 0
    assert report["verdict"] == "clean"
    statuses = _statuses(report)
    assert statuses["guarded.production.accept-explicit-origins"] == "pass"
    assert statuses["guarded.staging.accept-explicit-origins"] == "pass"
    assert statuses["guarded.production.refuse-zero-reserve"] == "pass"
    assert statuses["guarded.staging.refuse-zero-reserve"] == "pass"
    assert statuses["guarded.production.refuse-empty-origins"] == "pass"
    assert statuses["guarded.staging.refuse-empty-origins"] == "pass"
    assert statuses["guarded.production.refuse-weak-database-password"] == "pass"
    probe_indices = [
        index
        for index, arguments in enumerate(runner.arguments)
        if arguments[0] == sys.executable
    ]
    assert len(probe_indices) == len(verifier._GUARDED_CASES)
    for index in probe_indices:
        environment = runner.calls[index]
        directory = runner.directories[index]
        assert environment["ENV"] in {"production", "staging"}
        assert environment["UPLOAD__TEMP_DIR"] == str(directory / "uploads")
        assert set(environment) >= {"CORS_ORIGINS", "DEBUG"}


def test_verifier_guarded_injects_the_upload_reserve_per_case(
    verifier: types.ModuleType,
) -> None:
    """Accept cases carry a positive reserve; refusal cases overlay zero."""
    runner = _GuardedRunner()

    exit_code = verifier.main(["guarded"], process_runner=runner, repo_root=_REPO_ROOT)

    assert exit_code == 0
    ordered = [
        environment
        for arguments, environment in zip(runner.arguments, runner.calls, strict=True)
        if arguments[0] == sys.executable
    ]
    assert len(ordered) == len(verifier._GUARDED_CASES)
    by_id = dict(zip(verifier._GUARDED_CASE_IDS, ordered, strict=True))
    assert (
        by_id["production.accept-explicit-origins"][
            "UPLOAD__DATA_VOLUME_RESERVE_BYTES"
        ]
        == "4294967296"
    )
    assert (
        by_id["staging.accept-explicit-origins"]["UPLOAD__DATA_VOLUME_RESERVE_BYTES"]
        == "4294967296"
    )
    assert (
        by_id["production.refuse-zero-reserve"]["UPLOAD__DATA_VOLUME_RESERVE_BYTES"]
        == "0"
    )
    assert (
        by_id["staging.refuse-zero-reserve"]["UPLOAD__DATA_VOLUME_RESERVE_BYTES"]
        == "0"
    )


def test_verifier_guarded_scrubs_ambient_configuration_and_secrets(
    verifier: types.ModuleType,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """No caller configuration or secret reaches a case subprocess or the report."""
    monkeypatch.setenv("ENV", "development")
    monkeypatch.setenv("DATABASE__PASSWORD", "caller-db-secret-value")
    monkeypatch.setenv("JWT__SECRET_KEY", "caller-jwt-secret-value")
    monkeypatch.setenv("ADMIN_PASSWORD", "caller-admin-secret-value")
    runner = _GuardedRunner()

    exit_code = verifier.main(
        ["guarded", "-Tier", "production"],
        process_runner=runner,
        repo_root=_REPO_ROOT,
    )

    printed = capsys.readouterr().out
    assert exit_code == 0
    assert "caller-db-secret-value" not in printed
    assert "caller-jwt-secret-value" not in printed
    assert "caller-admin-secret-value" not in printed
    synthetic = verifier._GUARDED_SYNTHETIC_CREDENTIALS
    probe_environments = [
        environment
        for arguments, environment in zip(runner.arguments, runner.calls, strict=True)
        if arguments[0] == sys.executable
    ]
    # Each negative case is allowed to overlay exactly its own credential.
    deliberate_overlays = {
        "DATABASE__PASSWORD": "postgres",
        "JWT__SECRET_KEY": "change_me_use_openssl_rand_hex_32",
        "ADMIN_PASSWORD": "CHANGE_ME_ADMIN_PASSWORD",
    }
    assert probe_environments
    for environment in probe_environments:
        assert environment["ENV"] == "production"
        for key, value in synthetic.items():
            assert environment[key] in {value, deliberate_overlays.get(key)}, key


def test_verifier_guarded_a_wrongly_accepted_negative_case_is_a_finding(
    verifier: types.ModuleType,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A negative case the factory accepts is a finding, not a pass."""
    runner = _GuardedRunner(accept_everything=True)

    exit_code = verifier.main(
        ["guarded", "-Case", "production.refuse-empty-origins"],
        process_runner=runner,
        repo_root=_REPO_ROOT,
    )

    report = _report(capsys)
    assert exit_code == 1
    assert report["verdict"] == "findings"
    check = next(
        item
        for item in report["checks"]
        if item["id"] == "guarded.production.refuse-empty-origins"
    )
    assert check["status"] == "fail"
    assert "required refused" in check["detail"]


def test_verifier_guarded_a_wrongly_accepted_zero_reserve_is_a_finding(
    verifier: types.ModuleType,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A zero-reserve negative case the factory accepts is a finding, not a pass."""
    runner = _GuardedRunner(accept_everything=True)

    exit_code = verifier.main(
        ["guarded", "-Case", "staging.refuse-zero-reserve"],
        process_runner=runner,
        repo_root=_REPO_ROOT,
    )

    report = _report(capsys)
    assert exit_code == 1
    assert report["verdict"] == "findings"
    check = next(
        item
        for item in report["checks"]
        if item["id"] == "guarded.staging.refuse-zero-reserve"
    )
    assert check["status"] == "fail"
    assert "required refused" in check["detail"]


def test_verifier_guarded_a_missing_dependency_is_unavailable(
    verifier: types.ModuleType,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A probe that cannot import the application is unavailable, never clean."""
    runner = _GuardedRunner(unavailable=True)

    exit_code = verifier.main(["guarded"], process_runner=runner, repo_root=_REPO_ROOT)

    report = _report(capsys)
    assert exit_code == 2
    assert report["verdict"] == "unavailable"
    assert set(_statuses(report).values()) == {"unavailable"}
    assert "libmagic" in next(iter(report["checks"]))["detail"]


def test_verifier_guarded_refuses_a_cross_tier_selection(
    verifier: types.ModuleType,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A case cannot be run outside its own tier; the selection is a usage error."""
    runner = _GuardedRunner()

    exit_code = verifier.main(
        [
            "guarded",
            "-Tier",
            "staging",
            "-Case",
            "production.accept-explicit-origins",
        ],
        process_runner=runner,
        repo_root=_REPO_ROOT,
    )

    assert exit_code == 3
    assert runner.calls == []
    assert capsys.readouterr().out == ""
