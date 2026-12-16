r"""Host-contract tests for the post-rebase worktree-finish gate.

``worktree-finish`` must not move the target branch onto an unverified integrated
result. The tests drive the shipping ``Makefile.ps1`` in scratch Git
repositories with:

- a fake ``git-wt.cmd`` selected through ``$env:WORKTRUNK_BIN`` that records
  ``step rebase``/``step push`` and performs the fast-forward ref update;
- a fake ``pwsh.cmd`` earlier on ``PATH`` that records the gate children
  (``check``, ``test``, ``fullclean``) and returns configured exit codes, so the
  full ~30+ minute gate never runs here;
- a recording fake ``docker.cmd`` on ``PATH``;
- the outer PowerShell invoked by its absolute path so the fake ``pwsh.cmd``
  only affects the child gate processes.

The exit-code contract is pinned: 0 success, 1 precondition, 10 rebase,
11 check, 12 test, 13 push, 14 evidence, 15 fullclean. The migration-check
prerequisite is covered by extracting the shipping functions and proving the
test Redis secret files exist before the first test-compose call.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[1]
_MAKEFILE = _REPO_ROOT / "Makefile.ps1"
_REAL_PWSH = shutil.which("pwsh")
_REAL_GIT = shutil.which("git")
_EVIDENCE_DIR = Path(".ai") / "tmp" / "worktree-integration"

pytestmark = pytest.mark.skipif(
    _REAL_PWSH is None or _REAL_GIT is None,
    reason="pwsh and git are required to exercise worktree-finish",
)

_FAKE_TOOL_PY = r"""import json
import os
import subprocess
import sys

tool = sys.argv[1]
args = sys.argv[2:]


def _log(extra=None):
    entry = {"tool": tool, "argv": args, "cwd": os.getcwd()}
    evidence = os.environ.get("FAKE_EVIDENCE_PATH")
    if evidence:
        entry["evidence_present"] = os.path.exists(evidence)
    if extra:
        entry.update(extra)
    with open(os.environ["FAKE_EVENTS_LOG"], "a", encoding="utf-8") as handle:
        handle.write(json.dumps(entry) + "\n")


if tool == "docker":
    _log()
    raise SystemExit(0)

if tool == "git-wt":
    if "rebase" in args:
        _log({"step": "rebase"})
        raise SystemExit(int(os.environ.get("FAKE_REBASE_EXIT", "0") or "0"))
    if "push" in args:
        _log({"step": "push"})
        code = int(os.environ.get("FAKE_PUSH_EXIT", "0") or "0")
        if code != 0:
            raise SystemExit(code)
        checkout = args[args.index("-C") + 1]
        target = args[-1]
        head = subprocess.run(
            ["git", "-C", checkout, "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
        subprocess.run(
            ["git", "-C", checkout, "update-ref", f"refs/heads/{target}", head],
            capture_output=True,
            text=True,
            check=True,
        )
        raise SystemExit(0)
    _log({"step": "other"})
    raise SystemExit(0)

if tool == "pwsh":
    command = None
    for item in reversed(args):
        if item in {"check", "test", "fullclean"}:
            command = item
            break
    _log({"command": command})
    if command == "check":
        code = int(os.environ.get("FAKE_PWSH_CHECK_EXIT", "0") or "0")
    elif command == "test":
        code = int(os.environ.get("FAKE_PWSH_TEST_EXIT", "0") or "0")
    elif command == "fullclean":
        code = int(os.environ.get("FAKE_PWSH_FULLCLEAN_EXIT", "0") or "0")
    else:
        code = 0
    raise SystemExit(code)

raise SystemExit(0)
"""


def _clean_env() -> dict[str, str]:
    return {
        key: value
        for key, value in os.environ.items()
        if not key.startswith("MKOBI_STACK_")
    }


def _git(path: Path, *args: str) -> str:
    return subprocess.run(  # noqa: S603 - fixed argv built by this module
        ["git", "-C", str(path), *args],
        capture_output=True,
        text=True,
        timeout=60,
        check=True,
    ).stdout.strip()


def _ref_exists(path: Path, ref: str) -> bool:
    result = subprocess.run(  # noqa: S603 - fixed argv built by this module
        ["git", "-C", str(path), "show-ref", "--verify", "--quiet", ref],
        capture_output=True,
        text=True,
        timeout=60,
    )
    return result.returncode == 0


def _commit_file(path: Path, name: str, message: str) -> str:
    (path / name).write_text(f"{name}\n", encoding="utf-8")
    _git(path, "add", "-A")
    _git(
        path,
        "-c",
        "user.email=worktree@example.invalid",
        "-c",
        "user.name=worktree",
        "commit",
        "-q",
        "-m",
        message,
    )
    return _git(path, "rev-parse", "HEAD")


def _init_repo(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(_MAKEFILE, path / "Makefile.ps1")
    engine_dir = path / ".ai" / "tools"
    engine_dir.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(
        _REPO_ROOT / ".ai" / "tools" / "docker_resource_lifecycle.ps1",
        engine_dir / "docker_resource_lifecycle.ps1",
    )
    docker_dir = path / "docker"
    docker_dir.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(
        _REPO_ROOT / "docker" / "resource-lifecycle.json",
        docker_dir / "resource-lifecycle.json",
    )
    _git(path, "init", "-q", "-b", "main")
    _git(path, "add", "-A")
    _git(
        path,
        "-c",
        "user.email=worktree@example.invalid",
        "-c",
        "user.name=worktree",
        "commit",
        "-q",
        "-m",
        "base",
    )


def _setup(tmp_path: Path, *, ahead: bool = True) -> tuple[Path, Path, str, str]:
    repo = tmp_path / "main-repo"
    _init_repo(repo)
    base = _git(repo, "rev-parse", "HEAD")
    linked = tmp_path / "finish-wt"
    _git(repo, "worktree", "add", "-q", "-b", "feature", str(linked))
    feature_tip = base
    if ahead:
        feature_tip = _commit_file(linked, "feature.txt", "feature work")
    return repo, linked, base, feature_tip


def _fake_env(
    tmp_path: Path,
    *,
    extra_env: dict[str, str] | None = None,
    evidence_path: Path | None = None,
) -> tuple[dict[str, str], Path]:
    bin_dir = tmp_path / "fake-bin"
    bin_dir.mkdir(exist_ok=True)
    helper = bin_dir / "fake_tool.py"
    helper.write_text(_FAKE_TOOL_PY, encoding="utf-8")
    for name in ("git-wt", "pwsh", "docker"):
        wrapper = bin_dir / f"{name}.cmd"
        wrapper.write_text(
            f'@echo off\r\n"{sys.executable}" "{helper}" {name} %*\r\n',
            encoding="ascii",
        )
    events_log = tmp_path / "events.jsonl"
    if events_log.exists():
        events_log.unlink()
    env = _clean_env()
    env["PATH"] = str(bin_dir) + os.pathsep + env.get("PATH", "")
    env["WORKTRUNK_BIN"] = str(bin_dir / "git-wt.cmd")
    env["FAKE_EVENTS_LOG"] = str(events_log)
    if evidence_path is not None:
        env["FAKE_EVIDENCE_PATH"] = str(evidence_path)
    if extra_env:
        env.update(extra_env)
    return env, events_log


def _run_finish(
    linked: Path, env: dict[str, str], target: str = "main"
) -> subprocess.CompletedProcess[str]:
    """Run the outer PowerShell by absolute path with the fake pwsh on PATH.

    PowerShell prepends its own installation directory to PATH at process
    startup, so the fake bin directory is prepended by a wrapper script after
    startup and before the shipping script is invoked. That keeps the outer
    process real while the child `check`/`test`/`fullclean` invoke the fake.
    """
    assert _REAL_PWSH is not None
    bin_dir = Path(env["WORKTRUNK_BIN"]).parent
    makefile = str(linked / "Makefile.ps1").replace("'", "''")
    wrapper = linked.parent / "run-finish-wrapper.ps1"
    wrapper.write_text(
        f"$env:PATH = '{bin_dir.as_posix()};' + $env:PATH\n"
        f"& '{makefile}' worktree-finish '{target}'\n"
        "exit $LASTEXITCODE\n",
        encoding="utf-8",
    )
    return subprocess.run(  # noqa: S603 - fixed argv built by this module
        [
            _REAL_PWSH,
            "-NoLogo",
            "-NoProfile",
            "-NonInteractive",
            "-File",
            str(wrapper),
        ],
        capture_output=True,
        text=True,
        timeout=180,
        cwd=linked,
        env=env,
    )


def _events(log_path: Path) -> list[dict[str, Any]]:
    if not log_path.is_file():
        return []
    return [
        json.loads(line)
        for line in log_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def _stage_results(output: str) -> list[tuple[str, str, str]]:
    import re

    return re.findall(r"worktree-finish stage=(\w+) result=([\w-]+) exit=(\d+)", output)


def test_green_order_is_rebase_check_test_push_evidence_fullclean(
    tmp_path: Path,
) -> None:
    repo, linked, base, feature_tip = _setup(tmp_path, ahead=True)
    evidence_path = repo / _EVIDENCE_DIR / "feature.json"
    env, log_path = _fake_env(tmp_path, evidence_path=evidence_path)

    result = _run_finish(linked, env)
    output = result.stdout + result.stderr

    assert result.returncode == 0, output
    events = _events(log_path)
    sequence = [
        (entry["tool"], entry.get("step") or entry.get("command")) for entry in events
    ]
    assert sequence == [
        ("git-wt", "rebase"),
        ("pwsh", "check"),
        ("pwsh", "test"),
        ("git-wt", "push"),
        ("pwsh", "fullclean"),
    ], sequence
    fullclean_event = events[-1]
    assert fullclean_event["evidence_present"] is True

    results = _stage_results(output)
    stages = [stage for stage, _result, _code in results]
    for expected in ("rebase", "check", "test", "push", "evidence", "fullclean"):
        assert expected in stages, results
    assert _git(repo, "rev-parse", "refs/heads/main") == feature_tip
    record = json.loads(evidence_path.read_text(encoding="utf-8"))
    assert record["source_tip"] == feature_tip
    assert record["target_before"] == base
    assert record["target_after"] == feature_tip
    assert _git(repo, "rev-parse", "refs/mkobi/integrated/feature") == feature_tip


def test_check_failure_blocks_push_with_exit_11(tmp_path: Path) -> None:
    repo, linked, base, _feature_tip = _setup(tmp_path, ahead=True)
    evidence_path = repo / _EVIDENCE_DIR / "feature.json"
    env, log_path = _fake_env(
        tmp_path,
        extra_env={"FAKE_PWSH_CHECK_EXIT": "1"},
        evidence_path=evidence_path,
    )

    result = _run_finish(linked, env)
    output = result.stdout + result.stderr

    assert result.returncode == 11, output
    assert "stage=check result=failed exit=11" in output
    events = _events(log_path)
    sequence = [
        (entry["tool"], entry.get("step") or entry.get("command")) for entry in events
    ]
    assert sequence == [("git-wt", "rebase"), ("pwsh", "check")], sequence
    assert _git(repo, "rev-parse", "refs/heads/main") == base
    assert not evidence_path.exists()
    assert not _ref_exists(repo, "refs/mkobi/integrated/feature")


def test_test_failure_blocks_push_with_exit_12(tmp_path: Path) -> None:
    repo, linked, base, _feature_tip = _setup(tmp_path, ahead=True)
    evidence_path = repo / _EVIDENCE_DIR / "feature.json"
    env, log_path = _fake_env(
        tmp_path,
        extra_env={"FAKE_PWSH_TEST_EXIT": "1"},
        evidence_path=evidence_path,
    )

    result = _run_finish(linked, env)
    output = result.stdout + result.stderr

    assert result.returncode == 12, output
    assert "stage=test result=failed exit=12" in output
    events = _events(log_path)
    sequence = [
        (entry["tool"], entry.get("step") or entry.get("command")) for entry in events
    ]
    assert sequence == [
        ("git-wt", "rebase"),
        ("pwsh", "check"),
        ("pwsh", "test"),
    ], sequence
    assert _git(repo, "rev-parse", "refs/heads/main") == base
    assert not evidence_path.exists()
    assert not _ref_exists(repo, "refs/mkobi/integrated/feature")


def test_rebase_failure_stops_with_exit_10(tmp_path: Path) -> None:
    repo, linked, base, _feature_tip = _setup(tmp_path, ahead=True)
    evidence_path = repo / _EVIDENCE_DIR / "feature.json"
    env, log_path = _fake_env(
        tmp_path,
        extra_env={"FAKE_REBASE_EXIT": "1"},
        evidence_path=evidence_path,
    )

    result = _run_finish(linked, env)
    output = result.stdout + result.stderr

    assert result.returncode == 10, output
    assert "stage=rebase result=failed exit=10" in output
    events = _events(log_path)
    assert [(entry["tool"], entry.get("step")) for entry in events] == [
        ("git-wt", "rebase")
    ]
    assert _git(repo, "rev-parse", "refs/heads/main") == base
    assert not evidence_path.exists()


def test_push_refusal_leaves_target_untouched_with_exit_13(
    tmp_path: Path,
) -> None:
    repo, linked, base, _feature_tip = _setup(tmp_path, ahead=True)
    evidence_path = repo / _EVIDENCE_DIR / "feature.json"
    env, log_path = _fake_env(
        tmp_path,
        extra_env={"FAKE_PUSH_EXIT": "1"},
        evidence_path=evidence_path,
    )

    result = _run_finish(linked, env)
    output = result.stdout + result.stderr

    assert result.returncode == 13, output
    assert "stage=push result=failed exit=13" in output
    events = _events(log_path)
    sequence = [
        (entry["tool"], entry.get("step") or entry.get("command")) for entry in events
    ]
    assert sequence == [
        ("git-wt", "rebase"),
        ("pwsh", "check"),
        ("pwsh", "test"),
        ("git-wt", "push"),
    ], sequence
    assert _git(repo, "rev-parse", "refs/heads/main") == base
    assert not evidence_path.exists()


def test_evidence_failure_after_push_exits_14(tmp_path: Path) -> None:
    repo, linked, _base, feature_tip = _setup(tmp_path, ahead=True)
    blocker = repo / ".git" / "refs" / "mkobi" / "integrated"
    blocker.parent.mkdir(parents=True, exist_ok=True)
    blocker.write_text("block integration ref creation\n", encoding="utf-8")
    evidence_path = repo / _EVIDENCE_DIR / "feature.json"
    env, log_path = _fake_env(tmp_path, evidence_path=evidence_path)

    result = _run_finish(linked, env)
    output = result.stdout + result.stderr

    assert result.returncode == 14, output
    assert "stage=evidence result=failed exit=14" in output
    events = _events(log_path)
    sequence = [
        (entry["tool"], entry.get("step") or entry.get("command")) for entry in events
    ]
    assert ("pwsh", "fullclean") not in sequence
    assert _git(repo, "rev-parse", "refs/heads/main") == feature_tip


def test_fullclean_failure_after_evidence_exits_15(tmp_path: Path) -> None:
    repo, linked, _base, feature_tip = _setup(tmp_path, ahead=True)
    evidence_path = repo / _EVIDENCE_DIR / "feature.json"
    env, log_path = _fake_env(
        tmp_path,
        extra_env={"FAKE_PWSH_FULLCLEAN_EXIT": "1"},
        evidence_path=evidence_path,
    )

    result = _run_finish(linked, env)
    output = result.stdout + result.stderr

    assert result.returncode == 15, output
    assert "stage=fullclean result=failed exit=15" in output
    assert "Retry" in output
    events = _events(log_path)
    sequence = [
        (entry["tool"], entry.get("step") or entry.get("command")) for entry in events
    ]
    assert sequence[-1] == ("pwsh", "fullclean")
    assert _git(repo, "rev-parse", "refs/heads/main") == feature_tip
    assert evidence_path.exists()


def test_already_ancestor_skips_gate_and_exits_0(tmp_path: Path) -> None:
    repo, linked, base, _feature_tip = _setup(tmp_path, ahead=False)
    evidence_path = repo / _EVIDENCE_DIR / "feature.json"
    env, log_path = _fake_env(tmp_path, evidence_path=evidence_path)

    result = _run_finish(linked, env)
    output = result.stdout + result.stderr

    assert result.returncode == 0, output
    assert "already an ancestor" in output
    assert "nothing is being integrated" in output
    assert "gate is skipped" in output
    events = _events(log_path)
    sequence = [
        (entry["tool"], entry.get("step") or entry.get("command")) for entry in events
    ]
    assert sequence == [("pwsh", "fullclean")], sequence
    assert _git(repo, "rev-parse", "refs/heads/main") == base
    record = json.loads(evidence_path.read_text(encoding="utf-8"))
    assert record["source_tip"] == base
    assert record["target_before"] == base
    assert record["target_after"] == base


def test_dirty_tree_precondition_refusal_exits_1(tmp_path: Path) -> None:
    _repo, linked, _base, _feature_tip = _setup(tmp_path, ahead=True)
    (linked / "untracked.txt").touch()
    env, log_path = _fake_env(tmp_path)

    result = _run_finish(linked, env)
    output = result.stdout + result.stderr

    assert result.returncode == 1, output
    assert "Commit the intended worktree changes" in result.stderr
    assert "stage=precondition result=failed exit=1" in output
    assert _events(log_path) == []


def _migration_harness(checkout: Path) -> str:
    source = _MAKEFILE.read_text(encoding="utf-8")
    secret_blocks = (
        ("function New-StackSecret", "\nfunction Initialize-RedisSecrets"),
        ("function Initialize-RedisSecrets", "\n# Run a redis-cli subcommand"),
    )
    parts = [
        f"$CheckoutRoot = '{checkout.as_posix()}'\n",
        "$TestCompose = @('-p', 'mkobi-test')\n",
    ]
    for start_marker, end_marker in secret_blocks:
        start = source.index(start_marker)
        end = source.index(end_marker, start)
        parts.append(source[start:end])
    migration_start = source.index("function Invoke-MigrationCheck")
    migration_end = source.index("\nfunction Invoke-Psql", migration_start)
    parts.append(source[migration_start:migration_end])
    parts.append(
        """
function docker {
    param([Parameter(ValueFromRemainingArguments=$true)] $CommandArgs)
    $password = Join-Path $CheckoutRoot 'docker/secrets/test_redis_password'
    $config = Join-Path $CheckoutRoot 'docker/secrets/test-redis.conf'
    $passwordFile = Test-Path -LiteralPath $password -PathType Leaf
    $configFile = Test-Path -LiteralPath $config -PathType Leaf
    Write-Output ("DOCKER argv=" + ($CommandArgs -join ' '))
    Write-Output ("DOCKER password_file=" + $passwordFile + " config_file=" + $configFile)
    $global:LASTEXITCODE = 0
}
"""
    )
    return "".join(parts)


@pytest.mark.parametrize("prepare_worktree", [True, False])
def test_migration_check_provisions_test_redis_secrets_before_compose(
    tmp_path: Path, prepare_worktree: bool
) -> None:
    checkout = tmp_path / "checkout"
    checkout.mkdir()
    harness = checkout / "harness.ps1"
    invocation = (
        "Invoke-MigrationCheck -PrepareWorktree"
        if prepare_worktree
        else "Invoke-MigrationCheck"
    )
    harness.write_text(
        _migration_harness(checkout) + f"\n{invocation}\n" + 'Write-Output "DONE"\n',
        encoding="utf-8",
    )
    result = subprocess.run(  # noqa: S603 - fixed argv built by this module
        [
            "pwsh",
            "-NoLogo",
            "-NoProfile",
            "-NonInteractive",
            "-File",
            str(harness),
        ],
        capture_output=True,
        text=True,
        timeout=120,
        cwd=checkout,
        env=_clean_env(),
    )
    output = result.stdout + result.stderr

    assert result.returncode == 0, output
    assert "DOCKER password_file=True config_file=True" in output, output
    secrets = checkout / "docker" / "secrets"
    password_path = secrets / "test_redis_password"
    config_path = secrets / "test-redis.conf"
    assert password_path.is_file(), output
    assert config_path.is_file(), output
    assert not password_path.is_dir()
    assert not config_path.is_dir()
    secret = password_path.read_text(encoding="utf-8").strip()
    assert f"requirepass {secret}" in config_path.read_text(encoding="utf-8")
    source = _MAKEFILE.read_text(encoding="utf-8")
    migration_start = source.index("function Invoke-MigrationCheck")
    migration_end = source.index("\nfunction Invoke-Psql", migration_start)
    body = source[migration_start:migration_end]
    assert body.index("Initialize-RedisSecrets -Target 'test'") < body.index(
        "docker compose @TestCompose"
    )


def test_fresh_check_provisions_test_redis_secrets_before_migration_compose(
    tmp_path: Path,
) -> None:
    """A fresh worktree's aggregate check has files at the Redis bind sources."""
    checkout = tmp_path / "fresh-checkout"
    checkout.mkdir()
    source = _MAKEFILE.read_text(encoding="utf-8")
    parts = [
        f"$CheckoutRoot = '{checkout.as_posix()}'\n",
        "$TestCompose = @('-p', 'mkobi-test')\n",
        "$Stack = @{ Isolated = $true }\n",
    ]
    parts.append(
        source[
            source.index("function New-StackSecret") : source.index(
                "\n# Run a redis-cli subcommand"
            )
        ]
    )
    parts.append(
        source[
            source.index("function Invoke-Check") : source.index(
                "\nfunction Invoke-Migrate"
            )
        ]
    )
    parts.append(
        source[
            source.index("function Invoke-MigrationCheck") : source.index(
                "\nfunction Invoke-Psql"
            )
        ]
    )
    parts.append(
        """
foreach ($name in 'Invoke-Lint', 'Invoke-Typecheck', 'Invoke-FeLint', 'Invoke-FeTest', 'Invoke-FeBuild') {
    Set-Item -Path "Function:$name" -Value { $global:LASTEXITCODE = 0 }
}
function docker {
    param([Parameter(ValueFromRemainingArguments=$true)] $CommandArgs)
    $password = Join-Path $CheckoutRoot 'docker/secrets/test_redis_password'
    $config = Join-Path $CheckoutRoot 'docker/secrets/test-redis.conf'
    $passwordIsFile = Test-Path -LiteralPath $password -PathType Leaf
    $configIsFile = Test-Path -LiteralPath $config -PathType Leaf
    Write-Output ("DOCKER password_file=" + $passwordIsFile + " config_file=" + $configIsFile)
    $global:LASTEXITCODE = 0
}
Invoke-Check
Write-Output ("CHECK_EXIT=" + $LASTEXITCODE)
"""
    )
    harness = checkout / "check-harness.ps1"
    harness.write_text("".join(parts), encoding="utf-8")
    result = subprocess.run(  # noqa: S603 - fixed argv built by this module
        [
            "pwsh",
            "-NoLogo",
            "-NoProfile",
            "-NonInteractive",
            "-File",
            str(harness),
        ],
        capture_output=True,
        text=True,
        timeout=120,
        cwd=checkout,
        env=_clean_env(),
    )
    output = result.stdout + result.stderr

    assert result.returncode == 0, output
    assert "DOCKER password_file=True config_file=True" in output, output
    assert "check passed:" in output, output
    assert "CHECK_EXIT=0" in output, output
    secrets = checkout / "docker" / "secrets"
    password_path = secrets / "test_redis_password"
    config_path = secrets / "test-redis.conf"
    assert password_path.is_file(), output
    assert config_path.is_file(), output
    assert not password_path.is_dir()
    assert not config_path.is_dir()
