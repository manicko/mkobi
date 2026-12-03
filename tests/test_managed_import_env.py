r"""Env-driven managed-import capacity and container resource wiring.

Compose is the delivery path for operators: a project ``--env-file`` supplies
interpolation inputs, and only explicit ``${KEY:-default}`` entries reach a
container. The application already validates the nine ``MANAGED_BATCH__*`` keys
through ``Settings().managed_batch``; this module proves the Compose side
forwards them unchanged to both the API and the worker, and that the six
container resource variables bind ``mem_limit``/``memswap_limit``/CPU identically.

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
import json
import os
import re
import shutil
import subprocess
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
_PRODUCTION_TEMPLATE = _DOCKER_DIR / ".env.production"

# Frozen acceptance fixtures: an edit to either invalidates the baseline.
_OVERLAY_SHA256 = "998a8cd90bcc69ac5cd0ba40409250758902dbebaada9901a011556895bccd7f"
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

_RESOURCE_NAMES = (
    "WORKER_MEMORY_BYTES",
    "WORKER_MEMORY_SWAP_BYTES",
    "WORKER_CPUS",
    "DB_MEMORY_BYTES",
    "DB_MEMORY_SWAP_BYTES",
    "DB_CPUS",
)

_ALL_ENV_NAMES = (*_CAPACITY_FIELDS, *_RESOURCE_NAMES)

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


def _render(
    tmp_path: Path, form: str, overrides: dict[str, str] | None = None
) -> tuple[dict[str, Any], list[str]]:
    """Render one Compose form with a synthetic env file; start nothing.

    ``base`` is the production form (``--profile production``), ``dev`` is
    base+development override, and ``dev-ci`` adds the ``ci`` profile so the
    ``tools`` service is present for the isolation assertion. Capacity and
    resource variables are scrubbed from the process environment so a developer
    shell cannot pollute a case; all values arrive through ``--env-file``.
    """
    assert form in {"base", "dev", "dev-ci"}, form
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
    if form == "base":
        argv.extend(["--profile", "production"])
    if form == "dev-ci":
        argv.extend(["--profile", "ci"])
    argv.extend(["config", "--format", "json"])
    assert str(_B07_OVERLAY) not in argv, "the env workflow must not use the overlay"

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


def _settings_from_values(monkeypatch: pytest.MonkeyPatch, values: dict[str, str]):
    """Build ``Settings`` from explicit values, isolated from ambient capacity."""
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
    assert services["db"]["deploy"]["resources"]["reservations"]["memory"] == "536870912"
    app_limits = services["app"]["deploy"]["resources"]["limits"]
    assert app_limits["memory"] == "1073741824"
    assert float(app_limits["cpus"]) == 1.0
    assert services["app"]["deploy"]["resources"]["reservations"]["memory"] == "536870912"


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
        _assert_resources(rendered, worker=(536870912, 1073741824, 0.5), database=(1073741824, 2147483648, 1.0))


@_requires_docker
def test_coherent_custom_capacity_is_configurable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A non-default, non-B07 configuration renders and passes the real validator."""
    assert len({frozenset(item.items()) for item in (_DEFAULTS, _CUSTOM, _APPROVED)}) == 3

    rendered, _ = _render(tmp_path, "dev", _CUSTOM)
    expected = {name: _CUSTOM[name] for name in _CAPACITY_FIELDS}
    assert _managed(rendered, "app") == expected
    assert _managed(rendered, "rq-worker") == expected

    settings = _settings_from_values(monkeypatch, _managed(rendered, "rq-worker"))
    batch = settings.managed_batch
    for name, field in _CAPACITY_FIELDS.items():
        assert getattr(batch, field) == int(_CUSTOM[name]), name

    _assert_resources(rendered, worker=(2147483648, 3221225472, 2.5), database=(1610612736, 1610612736, 1.5))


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

    _assert_resources(rendered, worker=(5368709120, 5368709120, 4.0), database=(2147483648, 2147483648, 2.0))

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
    assert not any(key.startswith("MANAGED_BATCH__") for key in base["services"]["nginx"].get("environment", {}))


@_requires_docker
def test_capacity_stays_out_of_unrelated_services(tmp_path: Path) -> None:
    """No managed/resource key leaks, and no service opts into an env_file."""
    rendered, _ = _render(tmp_path, "dev-ci")
    services = rendered["services"]
    assert {"tools", "frontend", "migrate", "redis", "app", "rq-worker"} <= set(services)

    for name, service in services.items():
        assert "env_file" not in service, name
        if name not in {"app", "rq-worker"}:
            environment = service.get("environment") or {}
            leaked = [key for key in _CAPACITY_FIELDS if key in environment]
            assert leaked == [], (name, leaked)
        if name not in {"rq-worker", "db"}:
            assert "mem_limit" not in service, name
            assert "memswap_limit" not in service, name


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
    accepted = _settings_from_values(
        monkeypatch, {"MANAGED_BATCH__MAX_MEMBERS": "80"}
    )
    assert accepted.managed_batch.max_members == 80
    with pytest.raises(ValidationError):
        _settings_from_values(
            monkeypatch,
            {
                "MANAGED_BATCH__MAX_MEMBERS": str(
                    DERIVED_MAX_DESCRIPTOR_COUNT + 1
                )
            },
        )
    with pytest.raises(ValidationError):
        _settings_from_values(
            monkeypatch,
            {
                "MANAGED_BATCH__MAX_MEMBER_EXPANDED_BYTES": str(300 * 1024**2),
                "MANAGED_BATCH__MAX_TOTAL_EXPANDED_BYTES": str(100 * 1024**2),
            },
        )


@_requires_repo_root_files
def test_frozen_acceptance_fixtures_are_unchanged() -> None:
    """The overlay and sizing manifest stay byte-identical to the baseline."""
    for path, expected in ((_B07_OVERLAY, _OVERLAY_SHA256), (_APPROVED_MANIFEST, _MANIFEST_SHA256)):
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        assert digest == expected, path.name


def test_hermetic_test_stack_declares_no_capacity() -> None:
    """The test compose stays a separate, env-free document."""
    document = yaml.safe_load(_TEST_COMPOSE.read_text(encoding="utf-8"))
    assert "include" not in document
    for name, service in document["services"].items():
        assert "env_file" not in service, name
        environment = service.get("environment") or {}
        keys = set(environment) if isinstance(environment, dict) else {
            entry.split("=", 1)[0] for entry in environment
        }
        assert keys.isdisjoint(_ALL_ENV_NAMES), name


@_requires_repo_root_files
def test_templates_keep_capacity_entries_commented() -> None:
    """Every capacity/resource line in both templates is documentation, not a default."""
    for path in (_ENV_TEMPLATE, _PRODUCTION_TEMPLATE):
        for line in path.read_text(encoding="utf-8").splitlines():
            if any(name in line for name in _ALL_ENV_NAMES):
                assert line.lstrip().startswith("#"), (path.name, line)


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
