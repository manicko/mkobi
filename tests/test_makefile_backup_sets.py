r"""Behavioural tests for staged, verified recovery sets (OPS-018 / OPS-021).

A backup run is one *recovery set*: a ``bidb-<stamp>`` directory holding the
database dump, the cluster globals, the Redis snapshot, a ``manifest.json`` and a
``COMPLETE`` marker. The shipping Makefile stages the set, writes a manifest that
covers the full set with sha256 checksums, transfers it, re-verifies the
destination, then publishes it with an atomic directory rename. These tests pin
that contract by slicing the shipping functions out of ``Makefile.ps1`` and
running them under ``pwsh`` with a stubbed ``docker`` command:

1. A successful run publishes one verified set, leaves no incoming staging
   directory behind, and the manifest covers all artifacts with matching
   checksums.
2. A failed export returns a non-zero status and leaves the last-good set (the
   RPO watermark) intact.
3. A production run without an available off-host root fails without touching
   the store.
4. Prune removes only verified sets older than retention, always keeps the most
   recent known-good set, and never deletes an unverified directory.
5. The RPO age check passes a fresh set and fails a missing or stale one.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
from datetime import datetime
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
        timeout=90,
        cwd=workdir,
    )


def _fake_checkout(tmp_path: Path) -> Path:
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


_DOCKER_STUB = """
$global:FailRedis = $false
$global:LastSaveValue = 100
function docker {
    $joined = ($args -join ' ')
    if ($args -contains '-tAc') {
        Write-Output 'abc123'
        $global:LASTEXITCODE = 0
        return
    }
    if ($joined -match ' BGSAVE') {
        if ($global:FailRedis) { $global:LASTEXITCODE = 1; return }
        Write-Output 'Background saving started'
        $global:LASTEXITCODE = 0
        return
    }
    if ($joined -match 'INFO persistence') {
        Write-Output "rdb_bgsave_in_progress:0`nrdb_last_bgsave_status:ok`n"
        $global:LASTEXITCODE = 0
        return
    }
    if ($joined -match 'LASTSAVE') {
        $global:LastSaveValue++
        Write-Output ([string]$global:LastSaveValue)
        $global:LASTEXITCODE = 0
        return
    }
    if ($joined -match ' cp ') {
        $source = [string]$args[$args.Count - 2]
        if ($source -match '^(db|test-db|redis):/') {
            $dest = [string]$args[$args.Count - 1]
            if ($source -match 'dump\\.rdb$') {
                [System.IO.File]::WriteAllText($dest, ('REDIS0009' + ('0' * 32)))
            }
            elseif ($source -match 'globals\\.sql$') {
                [System.IO.File]::WriteAllText($dest, ('G' * 2048))
            }
            else {
                [System.IO.File]::WriteAllText($dest, ('D' * 2048))
            }
        }
        $global:LASTEXITCODE = 0
        return
    }
    $global:LASTEXITCODE = 0
}
"""


def _backup_harness(root: Path, invocation: str) -> str:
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
    helpers = _slice_block(
        source,
        "function Get-BackupArtifactNames",
        "\nfunction Invoke-Backup",
    )
    backup = _slice_block(
        source,
        "function Invoke-Backup",
        "\n# Export a consistent Redis snapshot",
    )
    dump = _slice_block(
        source,
        "function Assert-DumpArtefact",
        "\n# An RDB artefact is binary",
    )
    rdb = _slice_block(
        source,
        "function Assert-RdbArtefact",
        "\n# The backup/rehearsal/restore family serves two tiers",
    )
    redis = _slice_block(
        source,
        "function Export-RedisSnapshot",
        "\n# Emit a run's cluster globals",
    )
    globals_export = _slice_block(
        source,
        "function Export-ClusterGlobals",
        "\n# Resolve the shared run stamp",
    )
    prune = _slice_block(
        source,
        "function Invoke-PruneBackupSets",
        "\n# RPO age check.",
    )
    age = _slice_block(
        source,
        "function Invoke-BackupAgeCheck",
        "\n# ---------------------------------------------------------------------------\n# Host-native",
    )
    restore = _slice_block(
        source,
        "function Invoke-Restore",
        "\n# Rehearsal: prove the restore path",
    )
    load_globals = _slice_block(
        source,
        "function Invoke-Load-Globals",
        "\n# Read alembic_version from a database",
    )
    read_revision = _slice_block(
        source,
        "function Read-RestoredAlembicRevision",
        "\n# The restore target.",
    )
    return (
        f"$CheckoutRoot = '{root.as_posix()}'\n"
        "$MinDumpBytes = 1024\n"
        "$RedisSaveTimeoutSec = 60\n"
        "$BackupManifestName = 'manifest.json'\n"
        "$BackupManifestSchema = 1\n"
        "$BackupCompleteMarker = 'COMPLETE'\n"
        "$BackupStampFormat = 'yyyyMMdd_HHmmss'\n"
        "$BackupRetentionDays = 7\n"
        "$BackupRpoHours = 24\n"
        "$BackupIncomingName = '.incoming'\n"
        "$env:MKOBI_BACKUP_OFFHOST_ROOT = ''\n"
        "$Rest = @()\n"
        f"{_profile_globals(root)}"
        f"{profile}\n{resolve}\n{helpers}\n{backup}\n{dump}\n{rdb}\n"
        f"{redis}\n{globals_export}\n{prune}\n{age}\n"
        f"{load_globals}\n{read_revision}\n{restore}\n"
        f"{_DOCKER_STUB}\n"
        f"{invocation}\n"
        'Write-Output "TARGET_EXIT=$LASTEXITCODE"\n'
    )


def _invoke(
    root: Path, invocation: str, name: str = "run"
) -> subprocess.CompletedProcess[str]:
    harness = root / f"{name}.ps1"
    harness.write_text(_backup_harness(root, invocation), encoding="utf-8")
    return _run_pwsh(f"& '{harness.as_posix()}'", root)


def _publish_set(root: Path, stamp: str, target: str = "dev") -> Path:
    directory = root / "backups" / f"bidb-{stamp}"
    directory.mkdir(parents=True)
    contents = {
        f"bidb-{stamp}.dump": b"D" * 2048,
        f"bidb-{stamp}.globals.sql": b"G" * 2048,
        f"bidb-{stamp}.redis.rdb": b"REDIS0009" + b"\x00" * 32,
    }
    artifacts = []
    for name, payload in contents.items():
        (directory / name).write_bytes(payload)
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
    (directory / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    (directory / "COMPLETE").write_text("verified\n", encoding="utf-8")
    return directory


def _set_directories(root: Path) -> list[str]:
    store = root / "backups"
    if not store.is_dir():
        return []
    return sorted(
        p.name for p in store.iterdir() if p.is_dir() and p.name.startswith("bidb-")
    )


def test_successful_backup_publishes_one_verified_set(tmp_path: Path) -> None:
    root = _fake_checkout(tmp_path)
    result = _invoke(root, "Invoke-Backup", name="backup")
    combined = result.stdout + result.stderr
    assert "TARGET_EXIT=0" in result.stdout, combined
    assert "Backup published" in combined, combined

    sets = _set_directories(root)
    assert len(sets) == 1, combined
    set_dir = root / "backups" / sets[0]
    for name in ("manifest.json", "COMPLETE"):
        assert (set_dir / name).is_file(), combined
    stamp = sets[0].removeprefix("bidb-")
    for suffix in (".dump", ".globals.sql", ".redis.rdb"):
        assert (set_dir / f"bidb-{stamp}{suffix}").is_file(), combined

    manifest = json.loads((set_dir / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["schema"] == 1
    assert manifest["stamp"] == stamp
    assert {entry["name"] for entry in manifest["artifacts"]} == {
        f"bidb-{stamp}.dump",
        f"bidb-{stamp}.globals.sql",
        f"bidb-{stamp}.redis.rdb",
    }
    for entry in manifest["artifacts"]:
        payload = (set_dir / entry["name"]).read_bytes()
        assert entry["bytes"] == len(payload)
        assert entry["sha256"] == hashlib.sha256(payload).hexdigest()

    incoming = root / "backups" / ".incoming"
    assert not incoming.exists() or not any(incoming.iterdir())


def test_failed_export_returns_nonzero_and_keeps_watermark(tmp_path: Path) -> None:
    root = _fake_checkout(tmp_path)
    first = _invoke(root, "Invoke-Backup", name="backup-first")
    assert "TARGET_EXIT=0" in first.stdout, first.stdout + first.stderr
    good_sets = _set_directories(root)
    assert len(good_sets) == 1

    second = _invoke(
        root,
        "$global:FailRedis = $true\nInvoke-Backup",
        name="backup-fail",
    )
    combined = second.stdout + second.stderr
    assert "TARGET_EXIT=1" in second.stdout, combined
    assert "Backup failed" in combined, combined

    # The last-good set is the RPO watermark and must survive a failed run.
    assert _set_directories(root) == good_sets
    age = _invoke(root, "Invoke-BackupAgeCheck", name="age")
    assert "TARGET_EXIT=0" in age.stdout, age.stdout + age.stderr


def test_production_backup_without_mount_fails(tmp_path: Path) -> None:
    root = _fake_checkout(tmp_path)
    missing = tmp_path / "no-such-mount"
    invocation = f"$Rest = @('--target', 'production', '--offhost', '{missing.as_posix()}')\nInvoke-Backup"
    result = _invoke(root, invocation, name="backup-prod")
    combined = result.stdout + result.stderr
    assert "TARGET_EXIT=1" in result.stdout, combined
    assert "not an available directory" in combined, combined
    assert _set_directories(root) == []


def test_unverified_set_is_not_pruned_or_counted(tmp_path: Path) -> None:
    root = _fake_checkout(tmp_path)
    unverified = root / "backups" / "bidb-20000101_000000"
    unverified.mkdir(parents=True)
    (unverified / "manifest.json").write_text(
        json.dumps({
            "schema": 1,
            "stamp": "20000101_000000",
            "target": "dev",
            "artifacts": [],
        }),
        encoding="utf-8",
    )
    (unverified / "COMPLETE").write_text("verified\n", encoding="utf-8")

    prune = _invoke(root, "Invoke-PruneBackups", name="prune")
    combined = prune.stdout + prune.stderr
    assert "TARGET_EXIT=0" in prune.stdout, combined
    assert unverified.is_dir(), combined

    age = _invoke(root, "Invoke-BackupAgeCheck", name="age")
    age_combined = age.stdout + age.stderr
    assert "TARGET_EXIT=1" in age.stdout, age_combined
    assert "RPO_CHECK=STALE" in age_combined, age_combined


def test_prune_keeps_most_recent_known_good_and_drops_stale(tmp_path: Path) -> None:
    root = _fake_checkout(tmp_path)
    (root / "backups").mkdir(parents=True)
    oldest = _publish_set(root, "20000101_000000")
    newest = _publish_set(root, "20000102_000000")
    unverified = root / "backups" / "bidb-19990101_000000"
    unverified.mkdir(parents=True)

    prune = _invoke(root, "Invoke-PruneBackups", name="prune")
    combined = prune.stdout + prune.stderr
    assert "TARGET_EXIT=0" in prune.stdout, combined
    assert not oldest.exists(), combined
    assert newest.is_dir(), combined
    assert unverified.is_dir(), combined


def test_age_check_passes_fresh_and_flags_stale(tmp_path: Path) -> None:
    root = _fake_checkout(tmp_path)
    (root / "backups").mkdir(parents=True)
    fresh_stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    fresh = _publish_set(root, fresh_stamp)

    fresh_result = _invoke(root, "Invoke-BackupAgeCheck", name="age-fresh")
    fresh_combined = fresh_result.stdout + fresh_result.stderr
    assert "TARGET_EXIT=0" in fresh_result.stdout, fresh_combined
    assert "RPO_CHECK=OK" in fresh_combined, fresh_combined

    stale_root = _fake_checkout(tmp_path / "stale")
    (stale_root / "backups").mkdir(parents=True)
    stale = _publish_set(stale_root, "20000101_000000")
    stale_result = _invoke(stale_root, "Invoke-BackupAgeCheck", name="age-stale")
    stale_combined = stale_result.stdout + stale_result.stderr
    assert "TARGET_EXIT=1" in stale_result.stdout, stale_combined
    assert "RPO_CHECK=STALE" in stale_combined, stale_combined

    # Both sets still exist: the age check reports, it never deletes.
    assert fresh.is_dir()
    assert stale.is_dir()


def test_restore_refuses_unverified_artefact(tmp_path: Path) -> None:
    root = _fake_checkout(tmp_path)
    store = root / "backups"
    store.mkdir()
    legacy = store / "bidb-20000101_000000.dump"
    legacy.write_bytes(b"D" * 2048)

    invocation = f"$Rest = @('{legacy.as_posix()}')\nInvoke-Restore"
    result = _invoke(root, invocation, name="restore-unverified")
    combined = result.stdout + result.stderr
    assert "TARGET_EXIT=1" in result.stdout, combined
    assert "not inside a published recovery set" in combined, combined


def test_restore_consumes_verified_set(tmp_path: Path) -> None:
    root = _fake_checkout(tmp_path)
    (root / "backups").mkdir(parents=True)
    set_dir = _publish_set(root, "20260101_000000")

    invocation = f"$Rest = @('{set_dir.as_posix()}')\nInvoke-Restore"
    result = _invoke(root, invocation, name="restore-verified")
    combined = result.stdout + result.stderr
    assert "TARGET_EXIT=0" in result.stdout, combined
    assert "Restore completed" in combined, combined


def test_publish_rejects_partial_manifest(tmp_path: Path) -> None:
    root = _fake_checkout(tmp_path)
    destination = root / "offhost"
    destination.mkdir()
    staging = tmp_path / "staging"
    staging.mkdir()
    stamp = "20260101_000000"
    dump = staging / f"bidb-{stamp}.dump"
    dump.write_bytes(b"D" * 2048)
    (staging / f"bidb-{stamp}.globals.sql").write_bytes(b"G" * 2048)
    (staging / f"bidb-{stamp}.redis.rdb").write_bytes(b"REDIS0009" + b"\x00" * 32)
    partial = {
        "schema": 1,
        "stamp": stamp,
        "target": "dev",
        "artifacts": [
            {
                "name": f"bidb-{stamp}.dump",
                "bytes": 2048,
                "sha256": hashlib.sha256(b"D" * 2048).hexdigest(),
            }
        ],
    }
    (staging / "manifest.json").write_text(json.dumps(partial), encoding="utf-8")

    invocation = (
        f"$source = '{staging.as_posix()}'\n"
        f"$dest = '{destination.as_posix()}'\n"
        f"$ok = Publish-BackupSet -SourceDirectory $source -DestinationRoot $dest -Stamp '{stamp}' -Label 'unit'\n"
        "if ($ok) { Write-Output 'PUBLISHED'; $global:LASTEXITCODE = 0 } "
        "else { Write-Output 'REJECTED'; $global:LASTEXITCODE = 1 }\n"
    )
    result = _invoke(root, invocation, name="publish-partial")
    combined = result.stdout + result.stderr
    assert "TARGET_EXIT=1" in result.stdout, combined
    assert "REJECTED" in result.stdout, combined
    assert not (destination / f"bidb-{stamp}").exists(), combined
    assert not (destination / ".incoming" / f"bidb-{stamp}").exists(), combined
