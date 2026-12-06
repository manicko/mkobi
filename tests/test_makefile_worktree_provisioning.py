r"""Host-only regression tests for worktree-aware Makefile provisioning.

The Makefile must resolve a stable stack identity from the checkout that holds
the script, provision an ignored ``.env`` without rewriting developer values,
and never print a generated secret. These tests copy the shipping script into a
temporary directory and execute it under ``pwsh``; none of them starts Docker or
touches a real stack.

Identity is filesystem-only by design: a linked worktree is a ``.git`` file, and
a nested checkout is any checkout with a ``.git`` ancestor. The tests build both
shapes with synthetic markers so they do not need Git or Docker.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import TypedDict, cast

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[1]
_MAKEFILE = _REPO_ROOT / "Makefile.ps1"
_TEMPLATE = _REPO_ROOT / ".env.example"

pytestmark = pytest.mark.skipif(
    shutil.which("pwsh") is None,
    reason="pwsh is required to exercise Makefile.ps1 behavior",
)

_REQUIRED = (
    "DATABASE__PASSWORD",
    "MKOBI_APP_PASSWORD",
    "JWT__SECRET_KEY",
    "ADMIN_USERNAME",
    "ADMIN_PASSWORD",
    "DATABASE__ADMIN_PASSWORD",
)


class _StackInfo(TypedDict):
    isolated: bool
    linked_worktree: bool
    nested_checkout: bool
    dev_project: str
    test_project: str
    namespace: str | None
    ports: dict[str, int]


def _checkout(directory: Path, *, linked: bool = False, nested: bool = False) -> Path:
    """Copy the shipping script and template into a synthetic checkout."""
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "Makefile.ps1").write_text(
        _MAKEFILE.read_text(encoding="utf-8"), encoding="utf-8"
    )
    (directory / ".env.example").write_text(
        _TEMPLATE.read_text(encoding="utf-8"), encoding="utf-8"
    )
    if nested:
        (directory.parent / ".git").mkdir(exist_ok=True)
    if linked:
        (directory / ".git").write_text(
            "gitdir: C:/synthetic/linked\n", encoding="utf-8"
        )
    return directory


def _run(
    checkout: Path,
    *arguments: str,
    extra_env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    env = None
    if extra_env:
        import os

        env = {**os.environ, **extra_env}
    return subprocess.run(  # noqa: S603 - fixed argv built by this test module
        [
            "pwsh",
            "-NoLogo",
            "-NoProfile",
            "-NonInteractive",
            "-File",
            str(checkout / "Makefile.ps1"),
            *arguments,
        ],
        capture_output=True,
        text=True,
        timeout=120,
        cwd=checkout,
        env=env,
    )


def _stack_info(checkout: Path, extra_env: dict[str, str] | None = None) -> _StackInfo:
    result = _run(checkout, "stack-info", "--json", extra_env=extra_env)
    assert result.returncode == 0, result.stdout + result.stderr
    line = next(
        line for line in reversed(result.stdout.splitlines()) if line.startswith("{")
    )
    return cast(_StackInfo, json.loads(line))


def _env_pairs(checkout: Path) -> dict[str, str]:
    pairs: dict[str, str] = {}
    for line in (checkout / ".env").read_text(encoding="utf-8").splitlines():
        trimmed = line.strip()
        if not trimmed or trimmed.startswith("#") or "=" not in trimmed:
            continue
        key, value = trimmed.split("=", 1)
        pairs[key.strip()] = value.strip()
    return pairs


def test_linked_worktree_gets_isolated_identity(tmp_path: Path) -> None:
    checkout = _checkout(tmp_path / "feature", linked=True)

    info = _stack_info(checkout)

    assert info["isolated"] is True
    assert info["linked_worktree"] is True
    assert info["dev_project"] != "mkobi"
    assert info["test_project"] != "mkobi-test"
    assert str(info["dev_project"]).startswith("mkobi-feature-")


def test_nested_checkout_gets_isolated_identity(tmp_path: Path) -> None:
    checkout = _checkout(tmp_path / "outer" / "inner", nested=True)

    info = _stack_info(checkout)

    assert info["isolated"] is True
    assert info["nested_checkout"] is True
    assert info["dev_project"] != "mkobi"


def test_normal_checkout_keeps_legacy_names(tmp_path: Path) -> None:
    checkout = _checkout(tmp_path / "plain")
    # A normal checkout is a real Git checkout: `.git` is a directory. Only
    # such a checkout may claim the protected legacy project names.
    (checkout / ".git").mkdir()

    info = _stack_info(checkout)

    assert info["isolated"] is False
    assert info["dev_project"] == "mkobi"
    assert info["test_project"] == "mkobi-test"


def test_manager_cleanup_refuses_primary_checkout_before_docker(tmp_path: Path) -> None:
    checkout = _checkout(tmp_path / "primary")
    (checkout / ".git").mkdir()

    result = _run(checkout, "fullclean", "--yes", "--worktree-only")

    assert result.returncode == 1
    assert "requires a linked Git worktree" in result.stdout


def test_identity_is_stable_and_checkouts_differ(tmp_path: Path) -> None:
    first = _checkout(tmp_path / "first", linked=True)
    second = _checkout(tmp_path / "second", linked=True)

    first_again = _stack_info(first)
    first_second_call = _stack_info(first)
    second_info = _stack_info(second)

    assert first_again["dev_project"] == first_second_call["dev_project"]
    assert first_again["ports"] == first_second_call["ports"]
    assert first_again["dev_project"] != second_info["dev_project"]
    assert set(first_again["ports"].values()).isdisjoint(second_info["ports"].values())


def test_init_generates_complete_env_without_leaking_values(tmp_path: Path) -> None:
    checkout = _checkout(tmp_path / "feature", linked=True)

    result = _run(checkout, "init", "--env-only")

    assert result.returncode == 0, result.stdout + result.stderr
    pairs = _env_pairs(checkout)
    for key in _REQUIRED:
        assert pairs.get(key), f"{key} was not generated"
    for value in pairs.values():
        if len(value) >= 16 and value not in _REQUIRED:
            assert value not in result.stdout
            assert value not in result.stderr


def test_init_is_idempotent(tmp_path: Path) -> None:
    checkout = _checkout(tmp_path / "feature", linked=True)
    assert _run(checkout, "init", "--env-only").returncode == 0
    before = (checkout / ".env").read_bytes()

    result = _run(checkout, "init", "--env-only")

    assert result.returncode == 0, result.stdout + result.stderr
    assert (checkout / ".env").read_bytes() == before


def test_concurrent_init_provisions_one_environment_file(tmp_path: Path) -> None:
    checkout = _checkout(tmp_path / "concurrent", linked=True)
    with ThreadPoolExecutor(max_workers=4) as pool:
        runs = [pool.submit(_run, checkout, "init", "--env-only") for _ in range(4)]

    results = [run.result() for run in runs]
    for result in results:
        assert result.returncode == 0, result.stdout + result.stderr
    assert sum("from the tracked template" in result.stdout for result in results) == 1
    assert all(_env_pairs(checkout).get(key) for key in _REQUIRED)
    assert not list(checkout.glob(".env.tmp-*"))


def test_init_preserves_existing_values_and_metacharacters(tmp_path: Path) -> None:
    checkout = _checkout(tmp_path / "feature", linked=True)
    original = (
        "ADMIN_USERNAME=dev@example.com\n"
        "ADMIN_PASSWORD=synthetic Value #$%\n"
        "DATABASE__PASSWORD=CHANGE_ME_OLD\n"
    )
    (checkout / ".env").write_text(original, encoding="utf-8")

    result = _run(checkout, "init", "--env-only")

    assert result.returncode == 0, result.stdout + result.stderr
    pairs = _env_pairs(checkout)
    assert pairs["ADMIN_USERNAME"] == "dev@example.com"
    assert pairs["ADMIN_PASSWORD"] == "synthetic Value #$%"
    assert pairs["DATABASE__PASSWORD"] == "CHANGE_ME_OLD"
    assert pairs.get("JWT__SECRET_KEY")
    assert "synthetic Value" not in result.stdout
    assert "synthetic Value" not in result.stderr


def test_derived_ports_are_written_for_an_isolated_checkout(tmp_path: Path) -> None:
    checkout = _checkout(tmp_path / "feature", linked=True)
    info = _stack_info(checkout)

    assert _run(checkout, "init", "--env-only").returncode == 0

    pairs = _env_pairs(checkout)
    assert pairs["APP_HOST_PORT"] == str(info["ports"]["app"])
    assert pairs["DEV_DB_HOST_PORT"] == str(info["ports"]["dev_db"])
    assert pairs["FRONTEND_HOST_PORT"] == str(info["ports"]["frontend"])


def test_port_base_override_is_deterministic(tmp_path: Path) -> None:
    checkout = _checkout(tmp_path / "feature", linked=True)

    info = _stack_info(checkout, extra_env={"MKOBI_STACK_PORT_BASE": "24500"})

    assert info["ports"] == {
        "app": 24500,
        "dev_db": 24501,
        "frontend": 24502,
        "test_db": 24503,
        "test_redis": 24504,
        "test_app": 24505,
    }


def test_namespace_is_normalized(tmp_path: Path) -> None:
    checkout = _checkout(tmp_path / "feature", linked=True)

    info = _stack_info(checkout, extra_env={"MKOBI_STACK_NAMESPACE": "Alpha Team"})

    assert info["namespace"] == "alpha-team"
    assert "-alpha-team-" in str(info["dev_project"])


def test_stack_info_reports_ready_env_without_values(tmp_path: Path) -> None:
    checkout = _checkout(tmp_path / "feature", linked=True)
    assert _run(checkout, "init", "--env-only").returncode == 0
    secrets = {
        value
        for key, value in _env_pairs(checkout).items()
        if key in _REQUIRED and len(value) >= 16
    }

    result = _run(checkout, "stack-info", "--json")

    assert result.returncode == 0, result.stdout + result.stderr
    record = json.loads(
        next(line for line in result.stdout.splitlines() if line.startswith("{"))
    )
    assert record["env"]["ready"] is True
    assert record["env"]["missing"] == []
    for secret in secrets:
        assert secret not in result.stdout


@pytest.mark.parametrize("target", ["init", "stack-info"])
def test_unknown_argument_is_a_usage_error(tmp_path: Path, target: str) -> None:
    checkout = _checkout(tmp_path / "feature", linked=True)

    result = _run(checkout, target, "--bogus")

    assert result.returncode == 2, result.stdout + result.stderr
