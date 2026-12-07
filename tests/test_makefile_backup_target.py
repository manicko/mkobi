r"""Behavioural tests for the Makefile.ps1 backup target profiles (OPS-022).

The backup/rehearsal/restore family used to run only against the development
stack: ``backup`` always used ``$DevCompose`` (base + override, root ``.env``)
and the pre-flight always required ``DATABASE__ADMIN_PASSWORD``. A production
host has neither the root ``.env`` nor that dev-only credential, so the
documented recovery command stopped before ``pg_dump`` ran.

These tests pin the target profile that fixes it:

1. The development default is unchanged: no argument still selects the
   development project, the base + override file set and the root ``.env``.
2. An explicit ``--target production`` selects the production project, the
   base compose file set (no override, ``production`` profile) and the private
   ``docker/.env.production`` file, and its required-key set omits
   ``DATABASE__ADMIN_PASSWORD``. A positional artefact survives the option.
3. ``rehearse-restore`` stays on its source stack: it refuses a production
   target and every Compose call it makes uses the test project and test file.

Each test extracts the shipping functions from ``Makefile.ps1`` and executes
them under ``pwsh`` against a synthetic checkout, so the logic under test is
always the one that ships.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[1]
_MAKEFILE = _REPO_ROOT / "Makefile.ps1"

pytestmark = pytest.mark.skipif(
    shutil.which("pwsh") is None,
    reason="pwsh is required to exercise Makefile.ps1 behavior",
)


def _read_makefile() -> str:
    if not _MAKEFILE.is_file():
        pytest.fail(f"Makefile.ps1 not found at {_MAKEFILE}")
    return _MAKEFILE.read_text(encoding="utf-8")


def _slice_block(source: str, start_marker: str, end_marker: str) -> str:
    start = source.find(start_marker)
    if start < 0:
        pytest.fail(f"marker not found in Makefile.ps1: {start_marker!r}")
    end = source.find(end_marker, start)
    if end < 0:
        pytest.fail(f"end marker not found after {start_marker!r}: {end_marker!r}")
    return source[start:end]


def _run_pwsh(script: str, workdir: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603 - fixed argv built by this module
        ["pwsh", "-NoLogo", "-NoProfile", "-NonInteractive", "-Command", script],
        capture_output=True,
        text=True,
        timeout=60,
        cwd=workdir,
    )


def _norm(value: str | None) -> str | None:
    """Render a PowerShell path with forward slashes for stable comparison."""
    return None if value is None else value.replace("\\", "/")


def _norm_list(values: list[str]) -> list[str]:
    return [_norm(value) or "" for value in values]


def _fake_checkout(tmp_path: Path) -> Path:
    """Create a checkout carrying the compose files the profiles validate."""
    root = tmp_path / "repo"
    docker = root / "docker"
    docker.mkdir(parents=True)
    for name in (
        "docker-compose.yml",
        "docker-compose.override.yml",
        "docker-compose.test.yml",
    ):
        (docker / name).write_text("services: {}\n", encoding="utf-8")
    (docker / ".env.production.example").write_text("", encoding="utf-8")
    (root / ".env.example").write_text("", encoding="utf-8")
    return root


def _profile_globals(root: Path) -> str:
    """Return the shipping profile constants, resolved against ``root``."""
    return """
$DevProject = 'mkobi'
$TestProject = 'mkobi-test'
$EnvFile = Join-Path $CheckoutRoot '.env'
$DevComposeFiles = @(
    (Join-Path $CheckoutRoot 'docker/docker-compose.yml'),
    (Join-Path $CheckoutRoot 'docker/docker-compose.override.yml')
)
$TestComposeFiles = @(
    (Join-Path $CheckoutRoot 'docker/docker-compose.test.yml')
)
$ProductionComposeFiles = @(
    (Join-Path $CheckoutRoot 'docker/docker-compose.yml')
)
$ProductionEnvFile = Join-Path $CheckoutRoot 'docker/.env.production'
$ProductionCompose = @('-p', 'mkobi', '--env-file', $ProductionEnvFile)
foreach ($file in $ProductionComposeFiles) { $ProductionCompose += @('-f', $file) }
$ProductionCompose += @('--profile', 'production')
$DevCompose = @('-p', $DevProject, '--env-file', $EnvFile)
foreach ($file in $DevComposeFiles) { $DevCompose += @('-f', $file) }
$TestCompose = @('-p', $TestProject)
foreach ($file in $TestComposeFiles) { $TestCompose += @('-f', $file) }
$BackupDir = Join-Path $CheckoutRoot 'backups'
$RequiredDevEnv = @(
    'DATABASE__PASSWORD', 'MKOBI_APP_PASSWORD', 'JWT__SECRET_KEY',
    'ADMIN_USERNAME', 'ADMIN_PASSWORD', 'DATABASE__ADMIN_PASSWORD'
)
$RequiredProductionEnv = @(
    'DATABASE__PASSWORD', 'MKOBI_APP_PASSWORD', 'JWT__SECRET_KEY',
    'ADMIN_USERNAME', 'ADMIN_PASSWORD'
)
"""


def _selection_harness(root: Path, arguments: str = "", options: str = "") -> str:
    source = _read_makefile()
    profile = _slice_block(
        source,
        "function Get-BackupTargetProfile",
        "\nfunction Resolve-BackupTargetSelection",
    )
    resolve = _slice_block(
        source,
        "function Resolve-BackupTargetSelection",
        "\nfunction Invoke-Backup",
    )
    return (
        f"$CheckoutRoot = '{root.as_posix()}'\n"
        f"{_profile_globals(root)}"
        f"{profile}\n{resolve}\n"
        f"$selection = Resolve-BackupTargetSelection -Arguments @({arguments}){options}\n"
        "if (-not $selection) { Write-Output 'SELECTION=NULL'; exit 2 }\n"
        "[pscustomobject]@{\n"
        "    Target = $selection.Profile.Name\n"
        "    Project = $selection.Profile.Project\n"
        "    EnvFile = $selection.Profile.EnvFile\n"
        "    Files = @($selection.Profile.Files)\n"
        "    Compose = @($selection.Profile.Compose)\n"
        "    Required = @($selection.Profile.RequiredEnv)\n"
        "    Store = $selection.Profile.BackupStore\n"
        "    Arguments = @($selection.Arguments)\n"
        "} | ConvertTo-Json -Compress\n"
    )


def _resolve(root: Path, arguments: str = "", options: str = "") -> dict[str, object]:
    harness = root / "resolve.ps1"
    harness.write_text(_selection_harness(root, arguments, options), encoding="utf-8")
    result = _run_pwsh(f"& '{harness.as_posix()}'", root)
    assert result.returncode == 0, result.stdout + result.stderr
    return json.loads(result.stdout.strip().splitlines()[-1])


def test_dev_default_keeps_the_development_target(tmp_path: Path) -> None:
    """No argument still selects the development stack and its env contract."""
    root = _fake_checkout(tmp_path)
    record = _resolve(root)

    assert record["Target"] == "dev"
    assert record["Project"] == "mkobi"
    assert _norm(record["EnvFile"]) == (root / ".env").as_posix()
    assert _norm_list(record["Files"]) == [
        (root / "docker/docker-compose.yml").as_posix(),
        (root / "docker/docker-compose.override.yml").as_posix(),
    ]
    compose = [str(part) for part in record["Compose"]]
    assert _norm(compose[3]) == (root / ".env").as_posix()
    assert "docker-compose.override.yml" in " ".join(compose)
    assert "DATABASE__ADMIN_PASSWORD" in record["Required"]
    assert record["Arguments"] == []
    assert _norm(record["Store"]) == (root / "backups").as_posix()


def test_explicit_production_selects_production_compose_set_and_env(
    tmp_path: Path,
) -> None:
    """``--target production`` uses the base file, production profile and private env."""
    root = _fake_checkout(tmp_path)
    record = _resolve(root, "'--target', 'production'")

    assert record["Target"] == "production"
    assert record["Project"] == "mkobi"
    assert _norm(record["EnvFile"]) == (root / "docker/.env.production").as_posix()
    assert _norm_list(record["Files"]) == [
        (root / "docker/docker-compose.yml").as_posix()
    ]

    compose = [str(part) for part in record["Compose"]]
    joined = " ".join(compose)
    assert "docker-compose.override.yml" not in joined
    assert _norm(record["EnvFile"]) in _norm(joined)
    assert "--profile" in compose and "production" in compose
    assert "DATABASE__ADMIN_PASSWORD" not in record["Required"]
    assert set(record["Required"]) == {
        "DATABASE__PASSWORD",
        "MKOBI_APP_PASSWORD",
        "JWT__SECRET_KEY",
        "ADMIN_USERNAME",
        "ADMIN_PASSWORD",
    }


def test_production_target_keeps_positional_artefact(tmp_path: Path) -> None:
    """The target option is removed before the restore artefact is parsed."""
    root = _fake_checkout(tmp_path)
    record = _resolve(
        root, "'backups/bidb-20260101_000000.dump', '--target', 'production'"
    )
    assert record["Arguments"] == ["backups/bidb-20260101_000000.dump"]


def test_rehearsal_refuses_a_production_target(tmp_path: Path) -> None:
    """Rehearsal is pinned to the test stack and never silently redirected."""
    root = _fake_checkout(tmp_path)
    harness = root / "refuse.ps1"
    harness.write_text(
        _selection_harness(
            root,
            arguments="'yes', '--target', 'production'",
            options=" -Default 'test' -Allowed @('test')",
        ),
        encoding="utf-8",
    )
    result = _run_pwsh(f"& '{harness.as_posix()}'", root)
    combined = result.stdout + result.stderr
    assert result.returncode != 0, combined
    assert "SELECTION=NULL" in result.stdout, combined
    assert "not valid here" in combined, combined


def _rehearsal_harness(root: Path, artifact: Path, call_log: Path) -> str:
    source = _read_makefile()
    profile = _slice_block(
        source,
        "function Get-BackupTargetProfile",
        "\nfunction Resolve-BackupTargetSelection",
    )
    resolve = _slice_block(
        source,
        "function Resolve-BackupTargetSelection",
        "\nfunction Invoke-Backup",
    )
    stamp = _slice_block(
        source, "function Get-BackupStamp", "\n# Load a run's cluster globals"
    )
    dump = _slice_block(
        source,
        "function Assert-DumpArtefact",
        "\n# An RDB artefact is binary",
    )
    helpers = _slice_block(
        source,
        "function Get-BackupArtifactNames",
        "\nfunction Invoke-Backup",
    )
    rehearse = _slice_block(
        source,
        "function Invoke-RehearseRestore",
        "\n# Restore the Redis volume from a published recovery set",
    )
    return (
        f"$CheckoutRoot = '{root.as_posix()}'\n"
        "$MinDumpBytes = 1024\n"
        "$RehearsalDbPrefix = 'mkobi_rehearse_'\n"
        "$TestDbName = 'bidb_test'\n"
        "$BackupManifestName = 'manifest.json'\n"
        "$BackupManifestSchema = 1\n"
        "$BackupCompleteMarker = 'COMPLETE'\n"
        "$BackupStampFormat = 'yyyyMMdd_HHmmss'\n"
        "$BackupRetentionDays = 7\n"
        "$BackupRpoHours = 24\n"
        "$BackupIncomingName = '.incoming'\n"
        f"{_profile_globals(root)}"
        f"{profile}\n{resolve}\n{stamp}\n{dump}\n{helpers}\n{rehearse}\n"
        "function docker {\n"
        f"    Add-Content -LiteralPath '{call_log.as_posix()}' -Value ($args -join ' ')\n"
        "    if ($args -contains '-tAc') { Write-Output '000000000001' }\n"
        "    $global:LASTEXITCODE = 0\n"
        "}\n"
        f"$Rest = @('yes', '{artifact.as_posix()}')\n"
        "Invoke-RehearseRestore\n"
        'Write-Output "TARGET_EXIT=$LASTEXITCODE"\n'
    )


def _write_verified_set(directory: Path, stamp: str, target: str = "test") -> Path:
    """Publish a complete verified recovery set and return its dump path."""
    set_dir = directory / f"bidb-{stamp}"
    set_dir.mkdir(parents=True)
    contents = {
        f"bidb-{stamp}.dump": b"D" * 2048,
        f"bidb-{stamp}.globals.sql": b"G" * 2048,
        f"bidb-{stamp}.redis.rdb": b"REDIS0009" + b"\x00" * 32,
    }
    artifacts = []
    for name, payload in contents.items():
        (set_dir / name).write_bytes(payload)
        artifacts.append({
            "name": name,
            "bytes": len(payload),
            "sha256": hashlib.sha256(payload).hexdigest(),
        })
    manifest = {
        "schema": 1,
        "stamp": stamp,
        "target": target,
        "created_utc": "2026-01-01T00:00:00Z",
        "artifacts": artifacts,
    }
    (set_dir / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    (set_dir / "COMPLETE").write_text("verified\n", encoding="utf-8")
    return set_dir / f"bidb-{stamp}.dump"


def _write_artefact_pair(directory: Path) -> Path:
    """Write a dump and its paired globals above the shipping size floor."""
    return _write_verified_set(directory, "20260101_000000")


def test_rehearsal_runs_on_the_test_stack(tmp_path: Path) -> None:
    """Every Compose call of a rehearsal uses the test project and test file."""
    root = _fake_checkout(tmp_path)
    store = root / "backups"
    store.mkdir()
    artifact = _write_artefact_pair(store)
    call_log = tmp_path / "calls.log"

    harness = root / "rehearse.ps1"
    harness.write_text(_rehearsal_harness(root, artifact, call_log), encoding="utf-8")
    result = _run_pwsh(f"& '{harness.as_posix()}'", root)
    combined = result.stdout + result.stderr
    assert "TARGET_EXIT=0" in result.stdout, combined
    assert "Rehearsal succeeded" in combined, combined

    calls = [
        line
        for line in call_log.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    assert calls, combined
    for call in calls:
        assert "-p mkobi-test" in call, call
        assert "docker-compose.test.yml" in call, call
        assert "docker-compose.override.yml" not in call, call
        assert ".env.production" not in call, call
