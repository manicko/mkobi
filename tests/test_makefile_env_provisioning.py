r"""Behavioural tests for the development ``.env`` provisioning defaults.

``init`` used to provision ``ADMIN_USERNAME=admin@mkobi.local``. That address
uses a special-use domain, so ``mkobi.models.auth.LoginRequest`` (``EmailStr``)
rejects it with a 422 before any password comparison: the seeded development
admin existed but could not sign in through the normal JSON API.

Three properties are pinned here, all against shipping code:

1. the value ``Get-EnvProvisioningDefaults`` hands to a fresh workspace is
   accepted by the login DTO;
2. ``Initialize-EnvFileLocked`` never rewrites a developer's existing admin
   address, still appends absent keys, and a fresh file receives that same
   login-valid value;
3. that value can be seeded by ``DatabaseStarter.ensure_admin_user`` and then
   authenticates through ``POST /api/v1/auth/login`` against this process's
   disposable test database.

Like ``tests/test_makefile_dev_env_guard.py``, the PowerShell functions are
extracted from ``Makefile.ps1`` by their function boundaries and executed under
``pwsh``, so a rename makes these tests fail instead of silently passing.

The end-to-end case imports the API application, which requires libmagic (a
hard startup dependency). It therefore runs in the ``test-app`` container and
is skipped on a host without libmagic, matching how the test lanes are already
split.
"""

from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[1]
_MAKEFILE = _REPO_ROOT / "Makefile.ps1"
_TEMPLATE = _REPO_ROOT / ".env.example"

# The provisioning path is host-native PowerShell. Without pwsh the functions
# cannot be executed at all, so those tests are skipped rather than failed.
_pwsh_missing = pytest.mark.skipif(
    shutil.which("pwsh") is None,
    reason="pwsh is required to exercise Makefile.ps1 behavior",
)


def _libmagic_available() -> bool:
    """Report whether the API application can be imported on this host.

    ``mkobi.main`` reaches ``file_processing.py`` and therefore libmagic, which
    is a hard startup dependency and is absent from a Windows host. The
    end-to-end test is skipped there and runs in the ``test-app`` container.
    """
    try:
        import magic  # noqa: F401
    except ImportError:
        return False
    return True


_container_only = pytest.mark.skipif(
    not _libmagic_available(),
    reason="the API app requires libmagic; run this case in the test container",
)

# (start marker, end marker) pairs for the functions the provisioning path
# needs. Slicing by function boundary keeps the executed logic identical to the
# logic that ships.
_PROVISIONING_BLOCKS = (
    ("function Get-EnvLineKey", "\nfunction Read-EnvPairs"),
    ("function Read-EnvPairs", "\nfunction Write-EnvText"),
    ("function Write-EnvText", "\nfunction Invoke-WithProvisionLock"),
    ("function New-LocalSecret", "\nfunction Get-EnvProvisioningDefaults"),
    ("function Get-EnvProvisioningDefaults", "\nfunction Initialize-EnvFile"),
    ("function Initialize-EnvFileLocked", "\nfunction Get-EnvStatus"),
)

# A developer-chosen address that is valid, non-default, and distinct from the
# generated fallback: preservation tests must observe exactly this value.
_OPERATOR_EMAIL = "ops-team@example.org"

# Every required development key except DATABASE__ADMIN_PASSWORD, so the append
# path has something real to add.
_EXISTING_ENV = {
    "DATABASE__PASSWORD": "existing-db-password",
    "MKOBI_APP_PASSWORD": "existing-app-password",
    "JWT__SECRET_KEY": "existing-jwt-secret",
    "ADMIN_USERNAME": _OPERATOR_EMAIL,
    "ADMIN_PASSWORD": "existing-admin-password",
}


def _read_makefile() -> str:
    """Return the Makefile.ps1 source, or fail if it is missing."""
    if not _MAKEFILE.is_file():
        pytest.fail(f"Makefile.ps1 not found at {_MAKEFILE}")
    return _MAKEFILE.read_text(encoding="utf-8")


def _slice_block(source: str, start_marker: str, end_marker: str) -> str:
    """Return the source text from ``start_marker`` up to (excluding) ``end_marker``.

    Both markers must be present, otherwise the test fails: a rename that makes
    the provisioning path unreachable must break this test rather than silently
    pass.
    """
    start = source.find(start_marker)
    if start < 0:
        pytest.fail(f"marker not found in Makefile.ps1: {start_marker!r}")
    end = source.find(end_marker, start)
    if end < 0:
        pytest.fail(f"end marker not found after {start_marker!r}: {end_marker!r}")
    return source[start:end]


def _run_pwsh(script: str, workdir: Path) -> subprocess.CompletedProcess[str]:
    """Run a PowerShell script under pwsh and capture combined output."""
    return subprocess.run(  # noqa: S603 - fixed argv built by this module
        ["pwsh", "-NoLogo", "-NoProfile", "-NonInteractive", "-Command", script],
        capture_output=True,
        text=True,
        timeout=120,
        cwd=workdir,
    )


def _provisioning_harness(checkout_root: Path | None = None) -> str:
    """Return a harness that defines the shipping provisioning functions.

    ``$Stack`` is the only ambient state the sliced functions read; a
    non-isolated stack is the fresh-workspace case under test and needs no
    derived host ports. ``$CheckoutRoot``/``$EnvFile`` are pinned to a caller
    supplied temporary checkout when the template path matters.
    """
    parts = ["$Stack = [pscustomobject]@{ Isolated = $false; Ports = @{} }\n"]
    if checkout_root is not None:
        env_path = checkout_root / ".env"
        parts.append(f"$CheckoutRoot = '{checkout_root.as_posix()}'\n")
        parts.append(f"$EnvFile = '{env_path.as_posix()}'\n")
    source = _read_makefile()
    for start_marker, end_marker in _PROVISIONING_BLOCKS:
        parts.append(_slice_block(source, start_marker, end_marker))
    return "".join(parts) + "\n"


def _provisioned_admin_username_from_source() -> str:
    """Return the ``ADMIN_USERNAME`` default read from its shipping definition.

    The container lane has no ``pwsh``, so it cannot execute the function. This
    anchored read of the shipping ``$defaults`` entry is the value that lane
    consumes; the host lane proves, by execution, that the function really emits
    exactly this string. A change in the block shape fails here instead of
    silently offering a stale value.
    """
    block = _slice_block(
        _read_makefile(),
        "function Get-EnvProvisioningDefaults",
        "\nfunction Initialize-EnvFile",
    )
    match = re.search(r"'ADMIN_USERNAME'\s*=\s*\{\s*'([^']*)'\s*\}", block)
    if match is None:
        pytest.fail(
            "Get-EnvProvisioningDefaults no longer defines ADMIN_USERNAME as a "
            "single quoted literal; update the provisioning test"
        )
    return match.group(1)


def _read_env_pairs(text: str) -> dict[str, str]:
    """Parse ``KEY=VALUE`` lines the way the provisioning code reads presence."""
    values: dict[str, str] = {}
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        key, separator, value = stripped.partition("=")
        if not separator:
            continue
        values[key.strip()] = value.strip()
    return values


def _write_env(path: Path, pairs: dict[str, str]) -> None:
    """Write a KEY=VALUE .env fixture, preserving insertion order."""
    path.write_text(
        "".join(f"{key}={value}\n" for key, value in pairs.items()), encoding="utf-8"
    )


def _provision_checkout(checkout_root: Path) -> Path:
    """Create a temporary checkout root holding the tracked ``.env.example``."""
    checkout_root.mkdir()
    shutil.copyfile(_TEMPLATE, checkout_root / ".env.example")
    return checkout_root


@pytest.fixture(scope="module")
def provisioned_admin_username(tmp_path_factory) -> str:
    """Return the value the shipping defaults hand to ``ADMIN_USERNAME``.

    The value is produced by executing ``Get-EnvProvisioningDefaults``, never by
    duplicating the literal here.
    """
    workdir = tmp_path_factory.mktemp("env-provisioning-defaults")
    script = _provisioning_harness() + (
        "$defaults = Get-EnvProvisioningDefaults\n"
        "Write-Output \"ADMIN_USERNAME=$(& $defaults['ADMIN_USERNAME'])\"\n"
    )
    result = _run_pwsh(script, workdir)
    combined = result.stdout + result.stderr
    for line in result.stdout.splitlines():
        if line.startswith("ADMIN_USERNAME="):
            value = line.split("=", 1)[1].strip()
            assert value, combined
            return value
    pytest.fail(f"Get-EnvProvisioningDefaults produced no ADMIN_USERNAME: {combined}")


def _assert_login_valid(email: str) -> None:
    """Fail unless the login DTO accepts ``email`` as a username."""
    from pydantic import ValidationError

    from mkobi.models.auth import LoginRequest

    try:
        LoginRequest(email=email, password="probe-only")
    except ValidationError as exc:
        pytest.fail(
            "ADMIN_USERNAME provisioned for a development workspace is rejected "
            f"by the login DTO: {email!r}: {exc}"
        )


@_pwsh_missing
def test_provisioned_admin_username_is_login_valid(
    provisioned_admin_username: str,
) -> None:
    """The generated fallback passes the same validation the JSON login uses.

    The executed value and the source read the container lane uses must agree,
    so the two lanes cannot pin different addresses.
    """
    assert provisioned_admin_username == _provisioned_admin_username_from_source()
    _assert_login_valid(provisioned_admin_username)


@_pwsh_missing
def test_existing_env_admin_username_is_preserved(tmp_path: Path) -> None:
    """A developer's own address and values survive provisioning unchanged."""
    checkout_root = _provision_checkout(tmp_path / "checkout")
    env_file = checkout_root / ".env"
    _write_env(env_file, _EXISTING_ENV)
    before = env_file.read_text(encoding="utf-8")

    script = _provisioning_harness(checkout_root) + (
        f"$r = Initialize-EnvFileLocked -Path '{env_file.as_posix()}'\n"
        'Write-Output "RESULT=$r"\n'
    )
    result = _run_pwsh(script, tmp_path)
    combined = result.stdout + result.stderr
    assert "RESULT=True" in result.stdout, combined

    after = env_file.read_text(encoding="utf-8")
    assert after.startswith(before), combined
    values = _read_env_pairs(after)
    assert values["ADMIN_USERNAME"] == _OPERATOR_EMAIL, combined
    for key, value in _EXISTING_ENV.items():
        assert values[key] == value, f"{key} was rewritten: {combined}"
    appended = values.get("DATABASE__ADMIN_PASSWORD", "")
    assert appended, f"absent key was not appended: {combined}"
    assert not appended.startswith("CHANGE_ME"), combined


@_pwsh_missing
def test_fresh_env_provisions_login_valid_admin_username(
    tmp_path: Path, provisioned_admin_username: str
) -> None:
    """A newly created .env receives the login-valid fallback, not the template
    placeholder and not a special-use domain."""
    checkout_root = _provision_checkout(tmp_path / "checkout")
    env_file = checkout_root / ".env"

    script = _provisioning_harness(checkout_root) + (
        f"$r = Initialize-EnvFileLocked -Path '{env_file.as_posix()}'\n"
        'Write-Output "RESULT=$r"\n'
    )
    result = _run_pwsh(script, tmp_path)
    combined = result.stdout + result.stderr
    assert "RESULT=True" in result.stdout, combined
    assert env_file.is_file(), combined

    values = _read_env_pairs(env_file.read_text(encoding="utf-8"))
    assert values["ADMIN_USERNAME"] == provisioned_admin_username, combined
    assert not values["ADMIN_USERNAME"].startswith("CHANGE_ME"), combined
    for key in (
        "DATABASE__PASSWORD",
        "MKOBI_APP_PASSWORD",
        "JWT__SECRET_KEY",
        "ADMIN_PASSWORD",
        "DATABASE__ADMIN_PASSWORD",
    ):
        assert values.get(key), f"{key} was not generated: {combined}"
    _assert_login_valid(values["ADMIN_USERNAME"])


@_container_only
async def test_provisioned_admin_can_seed_and_log_in(
    async_client,
    async_db_session,
    monkeypatch,
) -> None:
    """The provisioned address seeds an admin who signs in via the JSON API.

    This is the end-to-end proof: the address ``init`` writes into ``.env``
    reaches ``Settings.admin_username``, is inserted by
    ``DatabaseStarter.ensure_admin_user``, and authenticates through
    ``POST /api/v1/auth/login``. It runs in the container lane (the host cannot
    import the app), so the address comes from the source read that the host
    lane pins to the executed value.

    The disposable per-run database is shared with the API fixture, so the row
    seeded here is removed again before the test ends: committed rows outlive
    the fixture's SAVEPOINT and must not leak into later tests.
    """
    from sqlalchemy import delete

    from mkobi.config import clear_config_cache, get_config
    from mkobi.db.models import User
    from mkobi.db.starter import DatabaseStarter, DatabaseStarterConfig

    admin_email = _provisioned_admin_username_from_source()

    with monkeypatch.context() as patcher:
        patcher.setenv("ADMIN_USERNAME", admin_email)
        clear_config_cache()
        try:
            password = get_config().admin_password
            assert password, "the test environment must configure ADMIN_PASSWORD"

            await DatabaseStarter(DatabaseStarterConfig()).ensure_admin_user()

            response = await async_client.post(
                "/auth/login",
                json={"email": admin_email, "password": password},
            )
            assert response.status_code == 200, response.text
            payload = response.json()
            assert payload["access_token"]
            assert payload["token_type"] == "bearer"
            assert payload["user"]["email"] == admin_email
            assert "mkobi_refresh_token=" in response.headers.get("set-cookie", "")
        finally:
            await async_db_session.execute(
                delete(User).where(User.email == admin_email)
            )
            await async_db_session.commit()
    # The env override is undone above, but the config singleton must be
    # rebuilt from the restored environment for the rest of the session.
    clear_config_cache()
