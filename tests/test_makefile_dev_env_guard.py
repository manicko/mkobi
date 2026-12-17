r"""Behavioral regression tests for the Makefile.ps1 development .env guard.

``.\Makefile.ps1 up`` used to surface a missing required variable as a compose
interpolation error followed by a misleading "did not become healthy within 180
seconds" message. Two behaviours are pinned here:

1. ``Assert-DevEnv`` reads .env itself and reports the exact variable that is
   missing, empty/whitespace-only, or a CHANGE_ME placeholder, before any
   compose call runs.
2. ``Invoke-Up`` distinguishes three non-zero-up outcomes: a compose failure
   that happened before the health phase (an interpolation error, the stack
   never started), a startup crash (a service is ``Restarting`` or exited
   non-zero), and a genuine health timeout (the stack started and did not come
   up). Only the last prints the slow-start advice, and a startup crash tells the
   operator that raising ``--wait-timeout`` will not help.

These are behavioural tests, not source-text assertions: each one extracts the
shipping function body from ``Makefile.ps1`` and executes it under ``pwsh``
against controlled fixtures. The extraction anchors on function boundaries, so
the logic under test is always the one that ships, and the test fails loudly if
the function disappears.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[1]
_MAKEFILE = _REPO_ROOT / "Makefile.ps1"

# The whole suite is host-native PowerShell. When pwsh is absent (a Linux CI
# image without PowerShell, or a container without it) the guard cannot be
# exercised at all, so the module is skipped rather than reported as failed.
pytestmark = pytest.mark.skipif(
    shutil.which("pwsh") is None,
    reason="pwsh is required to exercise Makefile.ps1 behavior",
)


def _read_makefile() -> str:
    """Return the Makefile.ps1 source, or fail if it is missing."""
    if not _MAKEFILE.is_file():
        pytest.fail(f"Makefile.ps1 not found at {_MAKEFILE}")
    return _MAKEFILE.read_text(encoding="utf-8")


def _slice_block(source: str, start_marker: str, end_marker: str) -> str:
    """Return the source text from ``start_marker`` up to (excluding) ``end_marker``.

    Both markers must be present, otherwise the test fails: a rename that makes
    the guard unreachable must break this test rather than silently pass.
    """
    start = source.find(start_marker)
    if start < 0:
        pytest.fail(f"marker not found in Makefile.ps1: {start_marker!r}")
    end = source.find(end_marker, start)
    if end < 0:
        pytest.fail(f"end marker not found after {start_marker!r}: {end_marker!r}")
    return source[start:end]


def _constants(source: str) -> str:
    """Return the two guard constants (required set and placeholder prefix)."""
    start = source.find("$RequiredDevEnv")
    if start < 0:
        pytest.fail("$RequiredDevEnv not found in Makefile.ps1")
    end_line = source.find("\n$PlaceholderEnvPrefix", start)
    if end_line < 0:
        pytest.fail("$PlaceholderEnvPrefix not found in Makefile.ps1")
    tail = source.find("\n", source.find("'CHANGE_ME'", end_line))
    return source[start:tail]


def _run_pwsh(script: str, workdir: Path) -> subprocess.CompletedProcess[str]:
    """Run a PowerShell script under pwsh and capture combined output."""
    return subprocess.run(  # noqa: S603 - fixed argv built by this module
        ["pwsh", "-NoLogo", "-NoProfile", "-NonInteractive", "-Command", script],
        capture_output=True,
        text=True,
        timeout=60,
        cwd=workdir,
    )


def _assert_dev_env_harness() -> str:
    """Return a harness that defines the shipping Assert-DevEnv and its constants."""
    source = _read_makefile()
    func = _slice_block(
        source, "function Assert-DevEnv", "\nfunction Assert-DumpArtefact"
    )
    return f"{_constants(source)}\n{func}\n"


def _write_env(path: Path, pairs: dict[str, str]) -> None:
    """Write a KEY=VALUE .env fixture, preserving insertion order."""
    path.write_text(
        "".join(f"{key}={value}\n" for key, value in pairs.items()), encoding="utf-8"
    )


def test_assert_dev_env_resolves_relative_env_against_script_dir(
    tmp_path: Path,
) -> None:
    """A relative ``-EnvFile`` resolves against the script directory, not the CWD.

    Regression: ``[System.IO.File]::ReadAllLines`` resolves a relative path
    against the *process* working directory, which for an IDE task or a stray
    ``cd`` is not the repository root. A bare ``.env`` was then read from the
    wrong directory and threw ``Could not find file ...System32\\.env``. The
    helper must resolve the same file the script sibling holds, whatever the CWD.
    """
    repo_dir = tmp_path / "repo"
    elsewhere = tmp_path / "elsewhere"
    repo_dir.mkdir()
    elsewhere.mkdir()
    _write_env(repo_dir / ".env", _COMPLETE_ENV)

    # Written as a real .ps1 file so pwsh populates $PSScriptRoot with repo_dir;
    # the process CWD when it runs is ``elsewhere``, which has no .env.
    harness = repo_dir / "check.ps1"
    harness.write_text(
        _assert_dev_env_harness()
        + "\n$r = Assert-DevEnv -EnvFile '.env'\n"
        + 'Write-Output "RESULT=$r"\n',
        encoding="utf-8",
    )
    result = _run_pwsh(f"& '{harness.as_posix()}'", elsewhere)
    combined = result.stdout + result.stderr
    assert "RESULT=True" in result.stdout, combined
    assert "Could not find file" not in combined, combined


_COMPLETE_ENV = {
    "DATABASE__PASSWORD": "dev-db-pass",
    "MKOBI_APP_PASSWORD": "dev-app-pass",
    "JWT__SECRET_KEY": "dev-jwt-secret",
    "ADMIN_USERNAME": "admin@example.com",
    "ADMIN_PASSWORD": "dev-admin-pass",
    "DATABASE__ADMIN_PASSWORD": "dev-admin-pass-2",
}

# A production env file carries the five base variables only; the
# development-only DATABASE__ADMIN_PASSWORD is deliberately absent.
_PRODUCTION_ENV = {
    key: value
    for key, value in _COMPLETE_ENV.items()
    if key != "DATABASE__ADMIN_PASSWORD"
}


def test_shipping_production_required_set_excludes_dev_admin_password(
    tmp_path: Path,
) -> None:
    """The production profile validates the five base keys, not the dev set."""
    script = _assert_dev_env_harness() + (
        "\nWrite-Output \"PRODUCTION=$($RequiredProductionEnv -join ',')\"\n"
    )
    result = _run_pwsh(script, tmp_path)
    assert (
        "PRODUCTION=DATABASE__PASSWORD,MKOBI_APP_PASSWORD,JWT__SECRET_KEY,"
        "ADMIN_USERNAME,ADMIN_PASSWORD" in result.stdout
    ), result.stdout + result.stderr


def test_production_env_passes_without_dev_admin_password(tmp_path: Path) -> None:
    """A production env file is usable even though it omits the dev credential."""
    env_file = tmp_path / "production.env"
    _write_env(env_file, _PRODUCTION_ENV)
    script = _assert_dev_env_harness() + (
        f"\n$r = Assert-DevEnv -EnvFile '{env_file.as_posix()}' -Required $RequiredProductionEnv\n"
        'Write-Output "RESULT=$r"\n'
    )
    result = _run_pwsh(script, tmp_path)
    combined = result.stdout + result.stderr
    assert "RESULT=True" in result.stdout, combined
    assert "DATABASE__ADMIN_PASSWORD" not in combined, combined


def test_assert_dev_env_accepts_complete_file(tmp_path: Path) -> None:
    """A file with every required variable present and non-empty passes."""
    env_file = tmp_path / "complete.env"
    _write_env(env_file, _COMPLETE_ENV)
    script = _assert_dev_env_harness() + (
        f"\n$r = Assert-DevEnv -EnvFile '{env_file.as_posix()}'\n"
        'Write-Output "RESULT=$r"\n'
    )
    result = _run_pwsh(script, tmp_path)
    assert "RESULT=True" in result.stdout, result.stdout + result.stderr


def test_assert_dev_env_rejects_missing_variable(tmp_path: Path) -> None:
    """A file missing ADMIN_PASSWORD fails and names that variable."""
    env_file = tmp_path / "missing.env"
    incomplete = dict(_COMPLETE_ENV)
    incomplete.pop("ADMIN_PASSWORD")
    _write_env(env_file, incomplete)
    script = _assert_dev_env_harness() + (
        f"\n$r = Assert-DevEnv -EnvFile '{env_file.as_posix()}'\n"
        'Write-Output "RESULT=$r"\n'
    )
    result = _run_pwsh(script, tmp_path)
    combined = result.stdout + result.stderr
    assert "RESULT=False" in result.stdout, combined
    assert "missing required variable(s): ADMIN_PASSWORD" in combined, combined


def test_assert_dev_env_rejects_empty_and_whitespace_variable(tmp_path: Path) -> None:
    """An empty or whitespace-only required value is refused and named."""
    env_file = tmp_path / "empty.env"
    hashed = dict(_COMPLETE_ENV)
    hashed["ADMIN_PASSWORD"] = ""
    hashed["JWT__SECRET_KEY"] = "   "
    _write_env(env_file, hashed)
    script = _assert_dev_env_harness() + (
        f"\n$r = Assert-DevEnv -EnvFile '{env_file.as_posix()}'\n"
        'Write-Output "RESULT=$r"\n'
    )
    result = _run_pwsh(script, tmp_path)
    combined = result.stdout + result.stderr
    assert "RESULT=False" in result.stdout, combined
    assert "empty required variable(s)" in combined, combined
    assert "ADMIN_PASSWORD" in combined and "JWT__SECRET_KEY" in combined, combined


def test_assert_dev_env_warns_but_allows_placeholder(tmp_path: Path) -> None:
    """A CHANGE_ME placeholder passes (dev tier) but is reported as a warning."""
    env_file = tmp_path / "placeholder.env"
    hashed = dict(_COMPLETE_ENV)
    hashed["ADMIN_PASSWORD"] = "CHANGE_ME_GENERATE_STRONG_PASSWORD"
    _write_env(env_file, hashed)
    script = _assert_dev_env_harness() + (
        f"\n$r = Assert-DevEnv -EnvFile '{env_file.as_posix()}'\n"
        'Write-Output "RESULT=$r"\n'
    )
    result = _run_pwsh(script, tmp_path)
    combined = result.stdout + result.stderr
    assert "RESULT=True" in result.stdout, combined
    assert "Pre-flight warning" in combined, combined
    assert "ADMIN_PASSWORD" in combined, combined


def test_assert_dev_env_rejects_missing_file(tmp_path: Path) -> None:
    """A missing .env file is a hard failure that points at the template."""
    env_file = tmp_path / "does-not-exist.env"
    script = _assert_dev_env_harness() + (
        f"\n$r = Assert-DevEnv -EnvFile '{env_file.as_posix()}'\n"
        'Write-Output "RESULT=$r"\n'
    )
    result = _run_pwsh(script, tmp_path)
    combined = result.stdout + result.stderr
    assert "RESULT=False" in result.stdout, combined
    assert "does not exist" in combined, combined
    assert ".env.example" in combined, combined


def _invoke_up_harness() -> str:
    """Return a harness defining the shipping Invoke-Up with a stubbed docker."""
    source = _read_makefile()
    func = _slice_block(source, "function Invoke-Up", "\nfunction Invoke-Down")
    return (
        "$DevProject = 'mkobi'\n"
        "$DevCompose = @('-p', 'mkobi', '--env-file', '.env')\n"
        "$UpTimeout = 180\n"
        "function Stop-DevComposeWatch {\n"
        "    param([string] $Project)\n"
        '    Write-Host "STOP_WATCH=$Project"\n'
        "    return [ordered]@{ Stopped = 0; Failed = `$false }\n"
        "}\n"
        "function Start-DevComposeWatch {\n"
        "    param([string[]] $Compose)\n"
        "    Write-Host \"START_WATCH=$($Compose -join '|')\"\n"
        "    return $true\n"
        "}\n"
        f"{func}\n"
    )


def _invoke_up_failing_with_status(
    ps_table: str, *, up_exit: int = 1, ps_exit: int = 0
) -> str:
    """Return an Invoke-Up run whose ``up`` fails and whose ``ps -a`` prints ``ps_table``.

    The stub answers ``rm`` with success (so the pre-flight path is skipped),
    ``ps -a`` with the supplied container status table, and everything else
    (the ``up`` call) with a generic failure. The status table is a here-string,
    so multi-line tables survive verbatim.

    The ``ps`` branch requires ``-a``: without it Compose omits exited one-shots,
    so the ``Exited`` detection would silently stop working. A missing ``-a``
    therefore returns a distinguishable failure instead of a table.
    """
    return _invoke_up_harness() + (
        "\nfunction docker {\n"
        "    param([Parameter(ValueFromRemainingArguments=$true)] $CommandArgs)\n"
        "    if ($CommandArgs -contains 'rm') { $global:LASTEXITCODE = 0; return }\n"
        "    if ($CommandArgs -contains 'ps') {\n"
        "        if (-not ($CommandArgs -contains '-a')) {\n"
        "            Write-Output 'STUB-ERROR: ps called without -a'\n"
        "            $global:LASTEXITCODE = 1\n"
        "            return\n"
        "        }\n"
        "        Write-Output @'\n"
        f"{ps_table}\n"
        "'@\n"
        f"        $global:LASTEXITCODE = {ps_exit}\n"
        "        return\n"
        "    }\n"
        "    Write-Output 'Container mkobi-app-1 Error dependency failed to start'\n"
        f"    $global:LASTEXITCODE = {up_exit}\n"
        "}\n"
        "Invoke-Up\n"
        'Write-Output "EXIT=$LASTEXITCODE"\n'
    )


def test_invoke_up_reports_pre_health_interpolation_failure(tmp_path: Path) -> None:
    """A compose failure before the health phase never reports a timeout."""
    script = _invoke_up_harness() + (
        """
function docker {
    param([Parameter(ValueFromRemainingArguments=$true)] $a)
    if ($a -contains 'rm') {
        Write-Output 'error while interpolating services.app.environment.ADMIN_PASSWORD: required variable ADMIN_PASSWORD is missing a value'
        $global:LASTEXITCODE = 1
        return
    }
    $global:LASTEXITCODE = 0
}
Invoke-Up
Write-Output "EXIT=$LASTEXITCODE"
"""
    )
    result = _run_pwsh(script, tmp_path)
    combined = result.stdout + result.stderr
    assert "did not become healthy" not in combined, combined
    assert "Nothing was reported as a health timeout" in combined, combined
    assert "ADMIN_PASSWORD" in combined, combined
    assert "EXIT=1" in result.stdout, combined


def test_invoke_up_reports_up_step_interpolation_failure(tmp_path: Path) -> None:
    """An up-step interpolation failure is reported, not labelled a timeout."""
    script = _invoke_up_harness() + (
        """
function docker {
    param([Parameter(ValueFromRemainingArguments=$true)] $a)
    if ($a -contains 'rm') { $global:LASTEXITCODE = 0; return }
    Write-Output 'error while interpolating services.migrate.environment.ADMIN_PASSWORD: required variable ADMIN_PASSWORD is missing a value'
    $global:LASTEXITCODE = 1
}
Invoke-Up
Write-Output "EXIT=$LASTEXITCODE"
"""
    )
    result = _run_pwsh(script, tmp_path)
    combined = result.stdout + result.stderr
    assert "did not become healthy" not in combined, combined
    assert "not a health timeout" in combined, combined
    assert "EXIT=1" in result.stdout, combined


def test_invoke_up_reports_genuine_health_timeout(tmp_path: Path) -> None:
    """A started stack without a startup crash prints the slow-start advice.

    ``migrate`` legitimately exits 0, and a running-but-unhealthy container may
    still recover, so neither is reported as a startup crash.
    """
    script = _invoke_up_failing_with_status(
        "NAME                 STATUS\n"
        "mkobi-migrate-1      Exited (0) 2 minutes ago\n"
        "mkobi-app-1          Up 30 seconds (unhealthy)\n"
    )
    result = _run_pwsh(script, tmp_path)
    combined = result.stdout + result.stderr
    assert "did not become healthy within 180 seconds" in combined, combined
    assert "mkobi-migrate-1" in combined, combined
    assert "crashed at startup" not in combined, combined
    assert "To allow a slow start" in combined, combined
    assert "EXIT=1" in result.stdout, combined


def test_invoke_up_reports_restarting_as_startup_crash(tmp_path: Path) -> None:
    """A Restarting service is a startup crash, not a slow start."""
    script = _invoke_up_failing_with_status(
        "NAME                 STATUS\n"
        "mkobi-rq-worker-1    Restarting (1) 4 seconds ago\n"
    )
    result = _run_pwsh(script, tmp_path)
    combined = result.stdout + result.stderr
    assert "crashed at startup" in combined, combined
    assert "not starting slowly" in combined, combined
    assert "Raising --wait-timeout will not help" in combined, combined
    assert "did not become healthy within" not in combined, combined
    assert "To allow a slow start" not in combined, combined
    assert "EXIT=1" in result.stdout, combined


def test_invoke_up_reports_nonzero_exit_as_startup_crash(tmp_path: Path) -> None:
    """An ``Exited (1)`` service is a startup crash, not a slow start."""
    script = _invoke_up_failing_with_status(
        "NAME                 STATUS\nmkobi-app-1          Exited (1) 3 seconds ago\n"
    )
    result = _run_pwsh(script, tmp_path)
    combined = result.stdout + result.stderr
    assert "crashed at startup" in combined, combined
    assert "Raising --wait-timeout will not help" in combined, combined
    assert "did not become healthy within" not in combined, combined
    assert "To allow a slow start" not in combined, combined
    assert "EXIT=1" in result.stdout, combined


def test_invoke_up_reports_unreadable_status(tmp_path: Path) -> None:
    """A failed ``ps -a`` is reported distinctly, never as a timeout."""
    script = _invoke_up_failing_with_status(
        "Cannot connect to the Docker daemon", ps_exit=1
    )
    result = _run_pwsh(script, tmp_path)
    combined = result.stdout + result.stderr
    assert "Could not read container status" in combined, combined
    assert "ps exited 1" in combined, combined
    assert "did not become healthy within" not in combined, combined
    assert "To allow a slow start" not in combined, combined
    assert "EXIT=1" in result.stdout, combined


def test_invoke_up_propagates_up_exit_code(tmp_path: Path) -> None:
    """The caller gets ``up``'s own exit code, not a hard-coded 1."""
    script = _invoke_up_failing_with_status(
        "NAME                 STATUS\nmkobi-app-1          Up 30 seconds (healthy)\n",
        up_exit=2,
    )
    result = _run_pwsh(script, tmp_path)
    combined = result.stdout + result.stderr
    assert "docker compose up failed (exit 2)" in combined, combined
    assert "did not become healthy within 180 seconds" in combined, combined
    assert "EXIT=2" in result.stdout, combined


def test_invoke_up_passes_through_on_success(tmp_path: Path) -> None:
    """A successful stack start is not flagged as any kind of failure."""
    script = _invoke_up_harness() + (
        """
function docker {
    param([Parameter(ValueFromRemainingArguments=$true)] $a)
    Write-Output 'Container mkobi-app-1  Started'
    $global:LASTEXITCODE = 0
}
Invoke-Up
Write-Output "EXIT=$LASTEXITCODE"
"""
    )
    result = _run_pwsh(script, tmp_path)
    combined = result.stdout + result.stderr
    assert "did not become healthy" not in combined, combined
    assert "not a health timeout" not in combined, combined
    assert "EXIT=0" in result.stdout, combined
    assert "STOP_WATCH=mkobi" in result.stdout, combined
    assert "START_WATCH=-p|mkobi|--env-file|.env" in result.stdout, combined
