r"""Behavioural tests for the Redis authentication material provisioning.

``Initialize-RedisSecrets`` writes ``docker/secrets/{,test_}redis_password`` and
the generated ``docker/secrets/{test-,}redis.conf`` that carries ``requirepass``.
Both paths are bind-mount sources in Compose, so when the source *file* is
missing Docker materialises an empty **directory** at that path. The function
used to hand that directory to ``File.ReadAllText`` and fail with
``UnauthorizedAccessException: Access to the path ... is denied``, which names
the symptom but not the cause or the remedy.

Four properties are pinned here, all against shipping code:

1. a missing password file is generated as 64 lowercase hex characters and the
   generated config carries ``requirepass <secret>``;
2. an empty password file is treated exactly like a missing one;
3. a directory at the password path is refused with a precise, actionable
   message that names the full path, and nothing is written or deleted;
4. a password file with content is reused verbatim in the config.

The fifth case guards the same failure class for the config path, which is the
other bind-mount source.

Like ``tests/test_makefile_env_provisioning.py``, the PowerShell functions are
extracted from ``Makefile.ps1`` by their function boundaries and executed under
``pwsh``, so a rename makes these tests fail instead of silently passing.
"""

from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[1]
_MAKEFILE = _REPO_ROOT / "Makefile.ps1"

# The secret material path is host-native PowerShell. Without pwsh the functions
# cannot be executed at all, so those tests are skipped rather than failed.
_pwsh_missing = pytest.mark.skipif(
    shutil.which("pwsh") is None,
    reason="pwsh is required to exercise Makefile.ps1 behavior",
)

# (start marker, end marker) pairs for the functions the secret path needs.
# Slicing by function boundary keeps the executed logic identical to the logic
# that ships.
_SECRET_BLOCKS = (
    ("function New-StackSecret", "\nfunction Initialize-RedisSecrets"),
    ("function Initialize-RedisSecrets", "\n# Run a redis-cli subcommand"),
)

# A generated secret is 32 random bytes rendered as lowercase hex.
_SECRET_PATTERN = re.compile(r"^[0-9a-f]{64}$")

# A developer-supplied password must survive a re-run unchanged.
_KNOWN_SECRET = "known-redis-password-value"


def _read_makefile() -> str:
    """Return the Makefile.ps1 source, or fail if it is missing."""
    if not _MAKEFILE.is_file():
        pytest.fail(f"Makefile.ps1 not found at {_MAKEFILE}")
    return _MAKEFILE.read_text(encoding="utf-8")


def _slice_block(source: str, start_marker: str, end_marker: str) -> str:
    """Return the source text from ``start_marker`` up to (excluding) ``end_marker``.

    Both markers must be present, otherwise the test fails: a rename that makes
    the secret path unreachable must break this test rather than silently pass.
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


def _secret_harness(checkout_root: Path) -> str:
    """Return a harness that defines the shipping secret functions.

    ``$CheckoutRoot`` is the only ambient state the sliced functions read; it is
    pinned to a caller-supplied temporary checkout so no real
    ``docker/secrets/`` directory is touched.
    """
    parts = [f"$CheckoutRoot = '{checkout_root.as_posix()}'\n"]
    source = _read_makefile()
    for start_marker, end_marker in _SECRET_BLOCKS:
        parts.append(_slice_block(source, start_marker, end_marker))
    return "".join(parts) + "\n"


def _run_initialize(
    checkout_root: Path, target: str
) -> subprocess.CompletedProcess[str]:
    """Invoke ``Initialize-RedisSecrets`` for ``target`` inside ``checkout_root``."""
    script = _secret_harness(checkout_root) + (
        f"Initialize-RedisSecrets -Target {target}\n"
    )
    return _run_pwsh(script, checkout_root)


def _provision_checkout(checkout_root: Path) -> Path:
    """Create an empty temporary checkout root for the secret functions."""
    checkout_root.mkdir(parents=True)
    return checkout_root


def _secrets_dir(checkout_root: Path) -> Path:
    """Return the git-ignored secrets directory of a temporary checkout."""
    return checkout_root / "docker" / "secrets"


def _assert_generated_secret(config: str, secret: str, combined: str) -> None:
    """Fail unless ``secret`` is a generated 32-byte hex value used by ``config``."""
    assert _SECRET_PATTERN.match(secret), f"not 64 lowercase hex characters: {secret!r}"
    assert f"requirepass {secret}\n" in config, combined


def _flattened_output(result: subprocess.CompletedProcess[str]) -> str:
    """Return stdout+stderr lowercased with runs of whitespace collapsed.

    PowerShell wraps error text at the host width, so prose assertions must not
    depend on where the line breaks land.
    """
    return " ".join((result.stdout + result.stderr).split()).lower()


def _compact_output(result: subprocess.CompletedProcess[str]) -> str:
    """Return stdout+stderr lowercased with all whitespace removed and slashes
    normalised, so a wrapped path can still be matched whole."""
    compact = re.sub(r"\s+", "", result.stdout + result.stderr).lower()
    return compact.replace("\\", "/")


@_pwsh_missing
def test_missing_password_file_is_generated(tmp_path: Path) -> None:
    """A fresh checkout gets a generated password and a matching server config."""
    checkout_root = _provision_checkout(tmp_path / "checkout")

    result = _run_initialize(checkout_root, "dev")
    combined = result.stdout + result.stderr
    assert result.returncode == 0, combined

    password_path = _secrets_dir(checkout_root) / "redis_password"
    config_path = _secrets_dir(checkout_root) / "redis.conf"
    assert password_path.is_file(), combined
    secret = password_path.read_text(encoding="utf-8").strip()
    config = config_path.read_text(encoding="utf-8")
    _assert_generated_secret(config, secret, combined)


@_pwsh_missing
def test_empty_password_file_is_regenerated(tmp_path: Path) -> None:
    """An empty password file is treated exactly like a missing one."""
    checkout_root = _provision_checkout(tmp_path / "checkout")
    secrets = _secrets_dir(checkout_root)
    secrets.mkdir(parents=True)
    password_path = secrets / "test_redis_password"
    password_path.write_text("  \n", encoding="utf-8")

    result = _run_initialize(checkout_root, "test")
    combined = result.stdout + result.stderr
    assert result.returncode == 0, combined

    secret = password_path.read_text(encoding="utf-8").strip()
    config = (secrets / "test-redis.conf").read_text(encoding="utf-8")
    _assert_generated_secret(config, secret, combined)


@_pwsh_missing
def test_directory_at_password_path_is_refused(tmp_path: Path) -> None:
    """A Docker-materialised directory is named and refused, never deleted.

    This is the regression guard for the bind-mount case: the source file is
    missing, so Docker created an empty directory where the password belongs.
    The failure must name the path and the remedy instead of surfacing an
    ``UnauthorizedAccessException``, and the directory must survive.
    """
    checkout_root = _provision_checkout(tmp_path / "checkout")
    secrets = _secrets_dir(checkout_root)
    secrets.mkdir(parents=True)
    password_path = secrets / "test_redis_password"
    password_path.mkdir()

    result = _run_initialize(checkout_root, "test")
    combined = result.stdout + result.stderr
    assert result.returncode != 0, combined
    assert password_path.as_posix().lower() in _compact_output(result), combined
    prose = _flattened_output(result)
    assert "directory" in prose, combined
    assert "bind-mount" in prose, combined
    assert "remove the directory and re-run" in prose, combined
    assert password_path.is_dir(), combined
    assert not (secrets / "test-redis.conf").exists(), combined


@_pwsh_missing
def test_existing_password_file_is_reused_verbatim(tmp_path: Path) -> None:
    """A developer-supplied password reaches the config unchanged."""
    checkout_root = _provision_checkout(tmp_path / "checkout")
    secrets = _secrets_dir(checkout_root)
    secrets.mkdir(parents=True)
    password_path = secrets / "redis_password"
    password_path.write_text(_KNOWN_SECRET, encoding="utf-8")

    result = _run_initialize(checkout_root, "dev")
    combined = result.stdout + result.stderr
    assert result.returncode == 0, combined

    assert password_path.read_text(encoding="utf-8") == _KNOWN_SECRET, combined
    config = (secrets / "redis.conf").read_text(encoding="utf-8")
    assert f"requirepass {_KNOWN_SECRET}\n" in config, combined


@_pwsh_missing
def test_directory_at_config_path_is_refused(tmp_path: Path) -> None:
    """The config path is the other bind-mount source and fails the same way."""
    checkout_root = _provision_checkout(tmp_path / "checkout")
    secrets = _secrets_dir(checkout_root)
    secrets.mkdir(parents=True)
    password_path = secrets / "redis_password"
    password_path.write_text(_KNOWN_SECRET, encoding="utf-8")
    config_path = secrets / "redis.conf"
    config_path.mkdir()

    result = _run_initialize(checkout_root, "dev")
    combined = result.stdout + result.stderr
    assert result.returncode != 0, combined
    assert config_path.as_posix().lower() in _compact_output(result), combined
    prose = _flattened_output(result)
    assert "bind-mount" in prose, combined
    assert "remove the directory and re-run" in prose, combined
    assert config_path.is_dir(), combined
    assert password_path.read_text(encoding="utf-8") == _KNOWN_SECRET, combined
