r"""Contract tests for worktree-aware stack identity and provisioning.

The live repository must keep the historical ``mkobi`` / ``mkobi-test`` Compose
projects, the documented host ports and ``IMAGE_TAG=local``. A linked worktree,
a disposable clone nested inside another checkout, or a script copied outside
Git must instead get a stable, path-derived identity so two live checkouts never
share containers, volumes, networks, images or published ports.

These tests drive the shipping ``Makefile.ps1`` as a black box with
``stack-info --json``, ``init --env-only`` and ``fullclean --check`` in scratch
Git repositories under ``tmp_path``. The identity, provisioning and removal-guard
paths need only Git and the local filesystem: ``fullclean --check`` stops after
the pre-teardown guard, so the allow/refuse cases run with no Docker daemon,
network or credentials. The ``worktree-finish`` integration-evidence case runs
its scoped ``fullclean`` child against a recording fake ``docker`` on PATH whose
ownership and resource probes return empty, so it proves the already-ancestor
path, the explicit skip statement, and the empty ownership pre-flight without a
real Docker daemon. Secret non-disclosure is asserted by reading the generated
``.env`` and requiring its credential values to be absent from the command
output.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from pathlib import Path
from typing import TypedDict, cast

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[1]
_MAKEFILE = _REPO_ROOT / "Makefile.ps1"
_ENV_TEMPLATE = _REPO_ROOT / ".env.example"

pytestmark = pytest.mark.skipif(
    shutil.which("pwsh") is None or shutil.which("git") is None,
    reason="pwsh and git are required to exercise worktree identity",
)

_MAIN_PORTS = {
    "app": 8010,
    "dev_db": 15432,
    "frontend": 5173,
    "test_db": 15434,
    "test_redis": 6381,
    "test_app": 8001,
}

_REQUIRED_KEYS = (
    "DATABASE__PASSWORD",
    "MKOBI_APP_PASSWORD",
    "JWT__SECRET_KEY",
    "ADMIN_USERNAME",
    "ADMIN_PASSWORD",
    "DATABASE__ADMIN_PASSWORD",
)

_SECRET_KEYS = (
    "DATABASE__PASSWORD",
    "MKOBI_APP_PASSWORD",
    "JWT__SECRET_KEY",
    "ADMIN_PASSWORD",
    "DATABASE__ADMIN_PASSWORD",
)

_PROJECT_NAME = r"^[a-z0-9][a-z0-9_-]*$"

_ANSI_CSI = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")


def _normalize_output(output: str) -> str:
    """Strip ANSI CSI escapes, then collapse whitespace and error-gutter pipes.

    A hosted Windows runner renders a thrown refusal with SGR colour sequences
    around each wrapped line, so a sequence can sit inside a phrase that a line
    wrap split. Removing the sequences before the whitespace collapse and the
    ``" | "`` gutter replacement keeps the asserted refusal fragments
    contiguous without relaxing any assertion.
    """
    stripped = _ANSI_CSI.sub("", output)
    return " ".join(stripped.split()).replace(" | ", " ")


def _clean_env() -> dict[str, str]:
    """Parent environment without stack overrides, so derived values are used."""
    return {
        key: value
        for key, value in os.environ.items()
        if not key.startswith("MKOBI_STACK_")
    }


def _run_in(
    path: Path, *args: str, env: dict[str, str] | None = None
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603 - fixed argv built by this module
        ["pwsh", "-NoLogo", "-NoProfile", "-NonInteractive", "-File", *args],
        capture_output=True,
        text=True,
        timeout=180,
        cwd=path,
        env=env if env is not None else _clean_env(),
    )


def _git(path: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603 - fixed argv built by this module
        ["git", "-C", str(path), *args],
        capture_output=True,
        text=True,
        timeout=60,
        check=True,
    )


def _copy_makefile(path: Path) -> None:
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


def _init_repo(path: Path, *, commit: bool = True, copy: bool = True) -> None:
    path.mkdir(parents=True, exist_ok=True)
    _git(path, "init", "-q", "-b", "main")
    if copy:
        _copy_makefile(path)
    if commit:
        (path / "marker.txt").write_text("base\n", encoding="utf-8")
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


class _StackInfo(TypedDict):
    checkout_root: str
    isolated: bool
    linked_worktree: bool
    nested_checkout: bool
    dev_project: str
    test_project: str
    image_tag: str
    branch: str | None
    ports: dict[str, int]


def _stack_info(path: Path) -> _StackInfo:
    result = _run_in(path, str(path / "Makefile.ps1"), "stack-info", "--json")
    assert result.returncode == 0, result.stdout + result.stderr
    for line in result.stdout.splitlines():
        if line.strip().startswith("{"):
            return cast(_StackInfo, json.loads(line))
    pytest.fail(f"stack-info produced no JSON record:\n{result.stdout}{result.stderr}")


def _read_env(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        trimmed = line.strip()
        if not trimmed or trimmed.startswith("#"):
            continue
        if "=" not in trimmed:
            continue
        key, value = trimmed.split("=", 1)
        values[key.strip()] = value.strip()
    return values


def test_main_checkout_keeps_legacy_identity(tmp_path: Path) -> None:
    repo = tmp_path / "main-repo"
    _init_repo(repo)
    info = _stack_info(repo)
    assert info["isolated"] is False
    assert info["dev_project"] == "mkobi"
    assert info["test_project"] == "mkobi-test"
    assert info["image_tag"] == "local"
    assert info["ports"] == _MAIN_PORTS


def test_worktree_init_attaches_one_branch_and_can_be_retried(tmp_path: Path) -> None:
    repo = tmp_path / "main-repo"
    _init_repo(repo)
    linked = tmp_path / "desktop worktree"
    _git(repo, "worktree", "add", "--detach", str(linked))
    shutil.copyfile(_ENV_TEMPLATE, linked / ".env.example")

    result = _run_in(
        linked, str(linked / "Makefile.ps1"), "worktree-init", "--env-only"
    )
    assert result.returncode == 0, result.stdout + result.stderr
    branch = _git(linked, "branch", "--show-current").stdout.strip()
    assert branch.startswith("worktree/mkobi-")
    assert (
        _git(linked, "rev-parse", "HEAD").stdout
        == _git(repo, "rev-parse", "HEAD").stdout
    )

    result = _run_in(
        linked, str(linked / "Makefile.ps1"), "worktree-init", "--env-only"
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert _git(linked, "branch", "--show-current").stdout.strip() == branch
    assert _git(repo, "branch", "--show-current").stdout.strip() == "main"


def test_worktree_finish_refuses_uncommitted_changes(tmp_path: Path) -> None:
    repo = tmp_path / "main-repo"
    _init_repo(repo)
    _attach_remote(repo, tmp_path)
    linked = tmp_path / "desktop-worktree"
    _git(repo, "worktree", "add", "-b", "feature", str(linked))
    (linked / "untracked.txt").touch()

    result = _run_in(linked, str(linked / "Makefile.ps1"), "worktree-finish", "main")

    assert result.returncode != 0
    assert "Commit the intended worktree changes" in result.stderr
    assert (linked / "untracked.txt").exists()


def test_linked_worktree_is_isolated_and_distinct(tmp_path: Path) -> None:
    main = tmp_path / "main-repo"
    _init_repo(main)
    linked = tmp_path / "linked-wt"
    _git(main, "worktree", "add", "-q", str(linked), "-b", "linked-branch")

    linked_info = _stack_info(linked)
    main_info = _stack_info(main)
    assert linked_info["isolated"] is True
    assert linked_info["linked_worktree"] is True
    assert linked_info["dev_project"] != main_info["dev_project"]
    assert linked_info["test_project"] != main_info["test_project"]
    assert linked_info["image_tag"] != "local"
    assert isinstance(linked_info["dev_project"], str)
    assert isinstance(linked_info["test_project"], str)


def test_detached_worktree_reports_no_branch(tmp_path: Path) -> None:
    main = tmp_path / "main-repo"
    _init_repo(main)
    linked = tmp_path / "detached-wt"
    _git(main, "worktree", "add", "-q", "--detach", str(linked))

    assert _stack_info(linked)["branch"] is None


def test_nested_primary_clone_is_isolated(tmp_path: Path) -> None:
    outer = tmp_path / "outer"
    _init_repo(outer)
    inner = outer / "inner"
    _init_repo(inner, commit=False, copy=False)
    _copy_makefile(inner)

    info = _stack_info(inner)
    assert info["isolated"] is True
    assert info["nested_checkout"] is True
    assert info["dev_project"] != "mkobi"
    assert info["test_project"] != "mkobi-test"


def test_non_git_copy_never_claims_main(tmp_path: Path) -> None:
    plain = tmp_path / "plain-dir"
    _copy_makefile(plain)
    info = _stack_info(plain)
    assert info["isolated"] is True
    assert info["dev_project"] != "mkobi"


def test_path_with_spaces_is_supported(tmp_path: Path) -> None:
    repo = tmp_path / "repo with spaces"
    _init_repo(repo)
    info = _stack_info(repo)
    assert "repo with spaces" in info["checkout_root"]
    # A standalone repository is main; the test proves the space in the path
    # does not break script resolution or produce an invalid Compose name.
    assert re.fullmatch(_PROJECT_NAME, info["dev_project"]), info["dev_project"]
    assert re.fullmatch(_PROJECT_NAME, info["test_project"]), info["test_project"]


def test_identity_is_deterministic(tmp_path: Path) -> None:
    repo = tmp_path / "main-repo"
    _init_repo(repo)
    first = _stack_info(repo)
    second = _stack_info(repo)
    assert first["dev_project"] == second["dev_project"]
    assert first["test_project"] == second["test_project"]
    assert first["ports"] == second["ports"]


def test_isolated_port_blocks_do_not_overlap(tmp_path: Path) -> None:
    main = tmp_path / "main-repo"
    _init_repo(main)
    linked = tmp_path / "linked-wt"
    _git(main, "worktree", "add", "-q", str(linked), "-b", "linked-branch")
    inner = main / "inner"
    _init_repo(inner, commit=False, copy=False)
    _copy_makefile(inner)

    ports = []
    for path in (linked, inner):
        info = _stack_info(path)
        ports.extend(int(value) for value in info["ports"].values())
    assert len(ports) == len(set(ports)), ports
    assert set(ports).isdisjoint(_MAIN_PORTS.values())
    assert all(20000 <= port <= 34999 for port in ports), ports


def _provision_repo(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    _copy_makefile(path)
    shutil.copyfile(_ENV_TEMPLATE, path / ".env.example")
    return path / "Makefile.ps1"


def test_provision_creates_usable_env_without_echoing_secrets(tmp_path: Path) -> None:
    makefile = _provision_repo(tmp_path / "provisioned")
    first = _run_in(tmp_path / "provisioned", str(makefile), "init", "--env-only")
    assert first.returncode == 0, first.stdout + first.stderr

    env_path = tmp_path / "provisioned" / ".env"
    assert env_path.is_file()
    text = env_path.read_text(encoding="utf-8")
    assert "CHANGE_ME" not in text
    values = _read_env(env_path)
    for key in _REQUIRED_KEYS:
        assert values.get(key), key
    output = first.stdout + first.stderr
    for key in _SECRET_KEYS:
        assert values[key] not in output, f"{key} value leaked into output"

    before = env_path.read_bytes()
    second = _run_in(tmp_path / "provisioned", str(makefile), "init", "--env-only")
    assert second.returncode == 0, second.stdout + second.stderr
    assert env_path.read_bytes() == before, "a second init rewrote an existing .env"


def test_provision_preserves_existing_values(tmp_path: Path) -> None:
    makefile = _provision_repo(tmp_path / "preserved")
    env_path = tmp_path / "preserved" / ".env"
    original = "".join(
        f"{key}=keep-{index}\n" for index, key in enumerate(_REQUIRED_KEYS)
    )
    env_path.write_text(original, encoding="utf-8")

    result = _run_in(tmp_path / "preserved", str(makefile), "init", "--env-only")
    assert result.returncode == 0, result.stdout + result.stderr
    assert env_path.read_text(encoding="utf-8").startswith(original)
    for key in _REQUIRED_KEYS:
        assert f"{key}=keep-" in env_path.read_text(encoding="utf-8"), key


def test_provision_missing_template_fails(tmp_path: Path) -> None:
    path = tmp_path / "no-template"
    _copy_makefile(path)
    result = _run_in(path, str(path / "Makefile.ps1"), "init", "--env-only")
    assert result.returncode == 1
    assert ".env.example" in (result.stdout + result.stderr)


def test_provision_empty_required_key_fails_without_disclosure(tmp_path: Path) -> None:
    makefile = _provision_repo(tmp_path / "incomplete")
    env_path = tmp_path / "incomplete" / ".env"
    values = {key: f"synthetic-{index}" for index, key in enumerate(_REQUIRED_KEYS)}
    values["ADMIN_PASSWORD"] = ""
    env_path.write_text(
        "".join(f"{key}={value}\n" for key, value in values.items()), encoding="utf-8"
    )

    result = _run_in(tmp_path / "incomplete", str(makefile), "init", "--env-only")
    assert result.returncode == 1
    output = result.stdout + result.stderr
    assert "ADMIN_PASSWORD" in output
    for key, value in values.items():
        if value and key != "ADMIN_USERNAME":
            assert value not in output, f"{key} value leaked into output"


# ---------------------------------------------------------------------------
# Removal guard and integration evidence
# ---------------------------------------------------------------------------
#
# A worktree is removable only when its source tip is provably integrated. The
# guard runs before Docker, so these tests need only Git. Integration evidence
# is a shared ref plus a JSON record under the primary checkout; the post-removal
# purge deletes a branch only when that evidence still matches the branch tip.

_EVIDENCE_DIR = Path(".ai") / "tmp" / "worktree-integration"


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
    return _git(path, "rev-parse", "HEAD").stdout.strip()


def _commit_tree(repo: Path, tree: str, parent: str, message: str) -> str:
    return _git(
        repo,
        "-c",
        "user.email=worktree@example.invalid",
        "-c",
        "user.name=worktree",
        "commit-tree",
        tree,
        "-p",
        parent,
        "-m",
        message,
    ).stdout.strip()


def _commit_on(repo: Path, parent: str, message: str) -> str:
    tree = _git(repo, "rev-parse", f"{parent}^{{tree}}").stdout.strip()
    return _commit_tree(repo, tree, parent, message)


def _write_evidence(
    repo: Path,
    branch: str,
    tip: str,
    *,
    target: str,
    before: str,
    after: str,
) -> Path:
    key = branch.replace("/", "-")
    _git(repo, "update-ref", f"refs/mkobi/integrated/{key}", tip)
    directory = repo / _EVIDENCE_DIR
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{key}.json"
    path.write_text(
        json.dumps({
            "branch": branch,
            "source_tip": tip,
            "target": target,
            "target_before": before,
            "target_after": after,
            "recorded_at": "2026-01-01T00:00:00Z",
        }),
        encoding="utf-8",
    )
    return path


def _branch_exists(repo: Path, branch: str) -> bool:
    result = subprocess.run(  # noqa: S603 - fixed argv built by this module
        [
            "git",
            "-C",
            str(repo),
            "show-ref",
            "--verify",
            "--quiet",
            f"refs/heads/{branch}",
        ],
        capture_output=True,
        text=True,
        timeout=60,
    )
    return result.returncode == 0


def _linked(repo: Path, branch: str, directory: Path) -> Path:
    _git(repo, "worktree", "add", "-q", "-b", branch, str(directory))
    return directory


def _init_bare_remote(path: Path) -> Path:
    subprocess.run(  # noqa: S603 - fixed argv built by this module
        ["git", "init", "-q", "--bare", "-b", "main", str(path)],
        capture_output=True,
        text=True,
        timeout=60,
        check=True,
    )
    return path


def _attach_remote(repo: Path, tmp_path: Path) -> Path:
    """Add a local bare origin and resolve refs/remotes/origin/HEAD."""
    remote = _init_bare_remote(tmp_path / "origin.git")
    _git(repo, "remote", "add", "origin", str(remote))
    _git(repo, "push", "-q", "-u", "origin", "main")
    _git(repo, "remote", "set-head", "origin", "main")
    return remote


def _ref_exists(repo: Path, ref: str) -> bool:
    result = subprocess.run(  # noqa: S603 - fixed argv built by this module
        ["git", "-C", str(repo), "show-ref", "--verify", "--quiet", ref],
        capture_output=True,
        text=True,
        timeout=60,
    )
    return result.returncode == 0


def _fake_docker_environment(tmp_path: Path, log_path: Path) -> dict[str, str]:
    """Return an environment with a recording fake docker ahead of PATH.

    The fake answers every query with empty output and exit 0, so ownership
    sees no containers and every resource probe reports absent. Nothing in the
    case can reach a real Docker daemon.
    """
    bin_dir = tmp_path / "fake-docker-bin"
    bin_dir.mkdir(exist_ok=True)
    script = bin_dir / "docker.cmd"
    script.write_text(
        f'@echo off\r\necho %*>>"{log_path}"\r\nexit /b 0\r\n',
        encoding="ascii",
    )
    env = _clean_env()
    env["PATH"] = str(bin_dir) + os.pathsep + env.get("PATH", "")
    return env


def test_worktree_finish_records_integration_evidence(tmp_path: Path) -> None:
    """The local-target path (feat/react) keeps recording integration evidence."""
    repo = tmp_path / "main-repo"
    _init_repo(repo)
    _git(repo, "branch", "feat/react")
    _attach_remote(repo, tmp_path)
    linked = _linked(repo, "feature", tmp_path / "finish-wt")
    tip = _git(linked, "rev-parse", "HEAD").stdout.strip()
    docker_log = tmp_path / "docker.log"
    env = _fake_docker_environment(tmp_path, docker_log)

    # The source tip is already an ancestor of the local target, so no Worktrunk
    # rebase or push runs and the post-integration gate is skipped; the
    # local-target path still records the evidence it verified and cleans up.
    result = _run_in(
        linked, str(linked / "Makefile.ps1"), "worktree-finish", "feat/react", env=env
    )
    output = result.stdout + result.stderr
    assert result.returncode == 0, output
    assert "already an ancestor" in output, output
    assert "nothing is being integrated" in output, output
    assert "gate is skipped" in output, output
    assert "dev: nothing to remove" in output, output
    assert "test: nothing to remove" in output, output
    assert "acceptance: nothing to remove" in output, output

    recorded = _git(repo, "rev-parse", "refs/mkobi/integrated/feature").stdout.strip()
    assert recorded == tip
    record = json.loads(
        (repo / _EVIDENCE_DIR / "feature.json").read_text(encoding="utf-8")
    )
    assert record["branch"] == "feature"
    assert record["source_tip"] == tip
    assert record["target"] == "feat/react"
    assert record["target_before"] == tip
    assert record["target_after"] == tip
    assert not _ref_exists(repo, "refs/mkobi/ready/feature")

    assert docker_log.is_file(), "the fake docker ownership pre-flight never ran"
    logged = docker_log.read_text(encoding="utf-8")
    assert "ps -aq --filter label=com.docker.compose.project=" in logged
    assert "network ls -q --filter label=com.docker.compose.project=" in logged
    assert not [
        line for line in logged.splitlines() if line.strip().startswith("compose ")
    ], logged


def test_worktree_finish_default_branch_already_contained_keeps_worktree(
    tmp_path: Path,
) -> None:
    """The default-branch path prepares nothing for a contained source tip."""
    repo = tmp_path / "main-repo"
    _init_repo(repo)
    _attach_remote(repo, tmp_path)
    linked = _linked(repo, "feature", tmp_path / "contained-wt")
    tip = _git(linked, "rev-parse", "HEAD").stdout.strip()
    refs_before = _git(repo, "for-each-ref", "refs/heads").stdout
    docker_log = tmp_path / "docker.log"
    env = _fake_docker_environment(tmp_path, docker_log)

    result = _run_in(
        linked, str(linked / "Makefile.ps1"), "worktree-finish", "main", env=env
    )
    output = result.stdout + result.stderr

    assert result.returncode == 0, output
    assert "already contained in the fetched remote default branch" in output
    assert "nothing is prepared" in output
    assert "gate and readiness evidence are skipped" in output
    assert "worktree-close" in output
    assert linked.is_dir()
    assert _git(linked, "rev-parse", "HEAD").stdout.strip() == tip
    assert _git(repo, "for-each-ref", "refs/heads").stdout == refs_before
    assert not _ref_exists(repo, "refs/mkobi/ready/feature")
    assert not _ref_exists(repo, "refs/mkobi/integrated/feature")
    assert not docker_log.exists(), "no Docker query may run for a contained source"


def test_fullclean_refuses_dirty_linked_worktree(tmp_path: Path) -> None:
    repo = tmp_path / "main-repo"
    _init_repo(repo)
    linked = _linked(repo, "feature", tmp_path / "dirty-wt")
    (linked / "untracked.txt").touch()

    result = _run_in(
        linked, str(linked / "Makefile.ps1"), "fullclean", "--yes", "--worktree-only"
    )
    output = result.stdout + result.stderr

    assert result.returncode == 1
    assert "uncommitted changes" in output
    # The guard fires before any Docker query.
    assert "Cannot verify ownership" not in output


def test_fullclean_refuses_clean_unmerged_linked_worktree_before_docker(
    tmp_path: Path,
) -> None:
    repo = tmp_path / "main-repo"
    _init_repo(repo)
    linked = _linked(repo, "feature", tmp_path / "unmerged-wt")
    _commit_file(linked, "feature.txt", "feature work")

    result = _run_in(
        linked, str(linked / "Makefile.ps1"), "fullclean", "--yes", "--worktree-only"
    )
    output = result.stdout + result.stderr

    assert result.returncode == 1
    assert "unmerged worktree" in output
    assert "closing step of pull-request delivery" in output
    assert "worktree-close" in output
    assert "--allow-unmerged" in output
    assert "worktree-finish" not in output
    assert "refs/remotes/origin/HEAD does not resolve" in output
    assert "git remote set-head origin --auto" in output
    assert "Cannot verify ownership" not in output


def test_fullclean_allow_unmerged_proceeds_past_guard(tmp_path: Path) -> None:
    repo = tmp_path / "main-repo"
    _init_repo(repo)
    linked = _linked(repo, "feature", tmp_path / "abandon-wt")
    _commit_file(linked, "feature.txt", "feature work")

    result = _run_in(
        linked,
        str(linked / "Makefile.ps1"),
        "fullclean",
        "--worktree-only",
        "--allow-unmerged",
        "--check",
    )
    output = result.stdout + result.stderr

    # --check stops after the guard, so this positively proves the override is
    # accepted without reaching a Docker teardown.
    assert result.returncode == 0, output
    assert "guard passed" in output
    assert "unmerged worktree" not in output
    assert "uncommitted changes" not in output


def test_fullclean_allows_recorded_integration(tmp_path: Path) -> None:
    repo = tmp_path / "main-repo"
    _init_repo(repo)
    linked = _linked(repo, "feature", tmp_path / "integrated-wt")
    tip = _commit_file(linked, "feature.txt", "feature work")
    _write_evidence(repo, "feature", tip, target="main", before=tip, after=tip)

    result = _run_in(
        linked, str(linked / "Makefile.ps1"), "fullclean", "--worktree-only", "--check"
    )
    output = result.stdout + result.stderr

    assert result.returncode == 0, output
    assert "guard passed" in output
    assert "unmerged worktree" not in output
    assert "uncommitted changes" not in output


def test_fullclean_allows_ancestor_of_integration_branch(tmp_path: Path) -> None:
    repo = tmp_path / "main-repo"
    _init_repo(repo)
    _git(repo, "branch", "feat/react")
    linked = _linked(repo, "feature", tmp_path / "ancestor-wt")

    result = _run_in(
        linked, str(linked / "Makefile.ps1"), "fullclean", "--worktree-only", "--check"
    )
    output = result.stdout + result.stderr

    assert result.returncode == 0, output
    assert "guard passed" in output
    assert "unmerged worktree" not in output


def test_fullclean_allows_tip_equal_to_remote_default_branch(tmp_path: Path) -> None:
    """AC1/AC9/D7: a tip equal to the fetched remote default branch is contained."""
    repo = tmp_path / "main-repo"
    _init_repo(repo)
    _attach_remote(repo, tmp_path)
    linked = _linked(repo, "feature", tmp_path / "remote-contained-wt")

    result = _run_in(
        linked, str(linked / "Makefile.ps1"), "fullclean", "--worktree-only", "--check"
    )
    output = result.stdout + result.stderr

    assert result.returncode == 0, output
    assert "guard passed" in output
    assert "unmerged worktree" not in output
    assert not _ref_exists(repo, "refs/mkobi/integrated/feature")
    assert not _ref_exists(repo, "refs/heads/feat/react")


def test_fullclean_without_check_allows_remote_default_branch_containment(
    tmp_path: Path,
) -> None:
    """AC2: fullclean --worktree-only without --check also passes the guard."""
    repo = tmp_path / "main-repo"
    _init_repo(repo)
    _attach_remote(repo, tmp_path)
    linked = _linked(repo, "feature", tmp_path / "remote-contained-full-wt")
    docker_log = tmp_path / "docker.log"
    env = _fake_docker_environment(tmp_path, docker_log)

    result = _run_in(
        linked,
        str(linked / "Makefile.ps1"),
        "fullclean",
        "--yes",
        "--worktree-only",
        env=env,
    )
    output = result.stdout + result.stderr

    assert result.returncode == 0, output
    assert "unmerged worktree" not in output
    assert "dev: nothing to remove" in output
    assert docker_log.is_file(), "the fake docker ownership pre-flight never ran"


def test_fullclean_allows_remote_default_branch_ancestor_not_equal(
    tmp_path: Path,
) -> None:
    """AC1: an ancestor of the fetched remote default branch is contained."""
    repo = tmp_path / "main-repo"
    _init_repo(repo)
    _attach_remote(repo, tmp_path)
    linked = _linked(repo, "feature", tmp_path / "remote-ancestor-wt")
    _commit_file(repo, "on-main.txt", "advance remote main")
    _git(repo, "push", "-q", "origin", "main")

    result = _run_in(
        linked, str(linked / "Makefile.ps1"), "fullclean", "--worktree-only", "--check"
    )
    output = result.stdout + result.stderr

    assert result.returncode == 0, output
    assert "guard passed" in output
    assert "unmerged worktree" not in output


def test_fullclean_refuses_tip_not_contained_in_remote_default_branch(
    tmp_path: Path,
) -> None:
    """AC2/AC9 negative: a tip outside the fetched remote default branch refuses."""
    repo = tmp_path / "main-repo"
    _init_repo(repo)
    _attach_remote(repo, tmp_path)
    linked = _linked(repo, "feature", tmp_path / "remote-unmerged-wt")
    _commit_file(linked, "feature.txt", "feature work")

    result = _run_in(
        linked, str(linked / "Makefile.ps1"), "fullclean", "--worktree-only", "--check"
    )
    output = result.stdout + result.stderr

    assert result.returncode == 1, output
    assert "unmerged worktree" in output
    assert "fetched remote default branch" in output
    assert "closing step of pull-request delivery" in output
    assert "worktree-close" in output
    assert "--allow-unmerged" in output
    assert "worktree-finish" not in output
    assert "git remote set-head origin --auto" not in output
    assert "Cannot verify ownership" not in output


def test_fullclean_refuses_when_remote_default_head_does_not_resolve(
    tmp_path: Path,
) -> None:
    """AC5: an unresolvable refs/remotes/origin/HEAD grants no proof."""
    repo = tmp_path / "main-repo"
    _init_repo(repo)
    _attach_remote(repo, tmp_path)
    _git(repo, "symbolic-ref", "-d", "refs/remotes/origin/HEAD")
    linked = _linked(repo, "feature", tmp_path / "unresolved-head-wt")

    result = _run_in(
        linked, str(linked / "Makefile.ps1"), "fullclean", "--worktree-only", "--check"
    )
    output = result.stdout + result.stderr

    assert result.returncode == 1, output
    assert "unmerged worktree" in output
    assert "refs/remotes/origin/HEAD does not resolve" in output
    assert "git remote set-head origin --auto" in output
    assert "Cannot verify ownership" not in output


def test_fullclean_allow_unmerged_does_not_record_evidence_or_authorize_purge(
    tmp_path: Path,
) -> None:
    """AC4: abandonment never writes evidence and never makes purge delete it."""
    repo = tmp_path / "main-repo"
    _init_repo(repo)
    _attach_remote(repo, tmp_path)
    linked = _linked(repo, "feature", tmp_path / "abandon-remote-wt")
    _commit_file(linked, "feature.txt", "feature work")

    result = _run_in(
        linked,
        str(linked / "Makefile.ps1"),
        "fullclean",
        "--worktree-only",
        "--allow-unmerged",
        "--check",
    )
    output = result.stdout + result.stderr
    assert result.returncode == 0, output
    assert "guard passed" in output
    assert not _ref_exists(repo, "refs/mkobi/integrated/feature")
    assert not (repo / _EVIDENCE_DIR / "feature.json").exists()

    _git(repo, "worktree", "remove", "--force", str(linked))
    purge = _run_in(repo, str(repo / "Makefile.ps1"), "worktree-purge", "feature")
    purge_output = purge.stdout + purge.stderr
    assert purge.returncode != 0
    assert "no recorded integration evidence" in purge_output
    assert _branch_exists(repo, "feature")


def test_worktree_purge_deletes_integrated_branch(tmp_path: Path) -> None:
    repo = tmp_path / "main-repo"
    _init_repo(repo)
    _git(repo, "branch", "feature")
    tip = _git(repo, "rev-parse", "feature").stdout.strip()
    _write_evidence(repo, "feature", tip, target="main", before=tip, after=tip)

    result = _run_in(repo, str(repo / "Makefile.ps1"), "worktree-purge", "feature")
    output = result.stdout + result.stderr

    assert result.returncode == 0, output
    assert not _branch_exists(repo, "feature")


def test_worktree_purge_refuses_changed_tip(tmp_path: Path) -> None:
    repo = tmp_path / "main-repo"
    _init_repo(repo)
    _git(repo, "branch", "feature")
    original = _git(repo, "rev-parse", "feature").stdout.strip()
    _write_evidence(
        repo, "feature", original, target="main", before=original, after=original
    )
    advanced = _commit_on(repo, original, "advance feature")
    _git(repo, "update-ref", "refs/heads/feature", advanced)

    result = _run_in(repo, str(repo / "Makefile.ps1"), "worktree-purge", "feature")
    output = result.stdout + result.stderr

    assert result.returncode != 0
    assert "changed since integration" in output
    assert _branch_exists(repo, "feature")


def test_worktree_purge_refuses_missing_evidence(tmp_path: Path) -> None:
    repo = tmp_path / "main-repo"
    _init_repo(repo)
    _git(repo, "branch", "feature")

    result = _run_in(repo, str(repo / "Makefile.ps1"), "worktree-purge", "feature")
    output = result.stdout + result.stderr

    assert result.returncode != 0
    assert "no recorded integration evidence" in output
    assert _branch_exists(repo, "feature")


@pytest.mark.parametrize(
    "branch",
    ["main", "feat/react", "codex/experiment", "worktree/mkobi-lucky-circuit-68f39df0"],
)
def test_worktree_purge_refuses_protected_branch(tmp_path: Path, branch: str) -> None:
    repo = tmp_path / "main-repo"
    _init_repo(repo)

    result = _run_in(repo, str(repo / "Makefile.ps1"), "worktree-purge", branch)
    output = result.stdout + result.stderr

    assert result.returncode != 0
    assert "protected branch" in output


def test_worktree_purge_refuses_checked_out_branch(tmp_path: Path) -> None:
    repo = tmp_path / "main-repo"
    _init_repo(repo)
    _linked(repo, "feature", tmp_path / "checked-out-wt")

    result = _run_in(repo, str(repo / "Makefile.ps1"), "worktree-purge", "feature")
    output = result.stdout + result.stderr

    assert result.returncode != 0
    assert "checked out" in output
    assert _branch_exists(repo, "feature")


def test_worktree_purge_deletes_branch_contained_in_remote_default_branch(
    tmp_path: Path,
) -> None:
    """AC3: remote default branch containment with no recorded evidence purges."""
    repo = tmp_path / "main-repo"
    _init_repo(repo)
    _attach_remote(repo, tmp_path)
    _git(repo, "branch", "feature", "refs/remotes/origin/main")
    tip = _git(repo, "rev-parse", "feature").stdout.strip()

    result = _run_in(repo, str(repo / "Makefile.ps1"), "worktree-purge", "feature")
    output = result.stdout + result.stderr

    assert result.returncode == 0, output
    assert "Deleted integrated branch 'feature'" in output
    assert not _branch_exists(repo, "feature")
    assert not _ref_exists(repo, "refs/mkobi/integrated/feature")
    assert tip == _git(repo, "rev-parse", "refs/remotes/origin/main").stdout.strip()


def test_worktree_purge_force_deletes_remote_contained_branch_with_justification(
    tmp_path: Path,
) -> None:
    """AC3: safe delete is preferred; a -D fallback prints a justification."""
    repo = tmp_path / "main-repo"
    _init_repo(repo)
    base = _git(repo, "rev-parse", "main").stdout.strip()
    _attach_remote(repo, tmp_path)
    _commit_file(repo, "remote-main.txt", "advance remote main")
    _git(repo, "push", "-q", "origin", "main")
    remote_tip = _git(repo, "rev-parse", "refs/remotes/origin/main").stdout.strip()
    _git(repo, "branch", "feature", remote_tip)
    # Local main is behind the fetched remote default branch, so `git branch -d`
    # refuses even though the remote ancestry proof holds.
    _git(repo, "reset", "--hard", base)

    result = _run_in(repo, str(repo / "Makefile.ps1"), "worktree-purge", "feature")
    output = result.stdout + result.stderr

    assert result.returncode == 0, output
    assert "Justification" in output
    assert "fetched remote default branch" in output
    assert not _branch_exists(repo, "feature")


def test_worktree_purge_refuses_branch_not_contained_in_remote_default_branch(
    tmp_path: Path,
) -> None:
    """AC3/AC9 negative: purge refuses a tip outside the remote default branch."""
    repo = tmp_path / "main-repo"
    _init_repo(repo)
    _attach_remote(repo, tmp_path)
    base = _git(repo, "rev-parse", "main").stdout.strip()
    advanced = _commit_on(repo, base, "unmerged feature work")
    _git(repo, "update-ref", "refs/heads/feature", advanced)

    result = _run_in(repo, str(repo / "Makefile.ps1"), "worktree-purge", "feature")
    output = result.stdout + result.stderr

    assert result.returncode != 0, output
    normalized = _normalize_output(output)
    assert "no recorded integration evidence" in normalized
    assert "not contained in the fetched remote default branch" in normalized
    assert _branch_exists(repo, "feature")


def test_worktree_purge_refuses_unresolvable_remote_default_head(
    tmp_path: Path,
) -> None:
    """AC5: purge names the unresolvable symbolic ref and how to set it."""
    repo = tmp_path / "main-repo"
    _init_repo(repo)
    _attach_remote(repo, tmp_path)
    _git(repo, "symbolic-ref", "-d", "refs/remotes/origin/HEAD")
    _git(repo, "branch", "feature", "refs/remotes/origin/main")

    result = _run_in(repo, str(repo / "Makefile.ps1"), "worktree-purge", "feature")
    output = result.stdout + result.stderr

    assert result.returncode != 0, output
    assert "no recorded integration evidence" in output
    assert "refs/remotes/origin/HEAD does not resolve" in output
    assert "git remote set-head origin --auto" in output
    assert _branch_exists(repo, "feature")


def test_worktree_purge_treats_missing_branch_as_success(tmp_path: Path) -> None:
    repo = tmp_path / "main-repo"
    _init_repo(repo)

    result = _run_in(
        repo, str(repo / "Makefile.ps1"), "worktree-purge", "no-such-branch"
    )
    output = result.stdout + result.stderr

    assert result.returncode == 0, output
    assert "already gone" in output


def test_worktree_purge_refuses_rewritten_target_without_source_content(
    tmp_path: Path,
) -> None:
    repo = tmp_path / "main-repo"
    _init_repo(repo)
    base = _git(repo, "rev-parse", "main").stdout.strip()
    _git(repo, "branch", "feature")
    _git(repo, "checkout", "-q", "feature")
    feature_tip = _commit_file(repo, "feature.txt", "feature work")
    _git(repo, "checkout", "-q", "main")
    # The target was rewritten without the source content: its tree is the base
    # tree, so the recorded source tree is absent from the target's history even
    # though the target tip moved. Movement alone must not authorize the purge.
    target_tip = _commit_on(repo, base, "unrelated target rewrite")
    _git(repo, "update-ref", "refs/heads/main", target_tip)
    _write_evidence(
        repo, "feature", feature_tip, target="main", before=base, after=target_tip
    )

    result = _run_in(repo, str(repo / "Makefile.ps1"), "worktree-purge", "feature")
    output = result.stdout + result.stderr

    assert result.returncode != 0, output
    assert "cannot be proven" in output
    assert "Justification" not in output
    assert _branch_exists(repo, "feature")


def test_worktree_purge_deletes_squash_commit_with_matching_tree(
    tmp_path: Path,
) -> None:
    repo = tmp_path / "main-repo"
    _init_repo(repo)
    base = _git(repo, "rev-parse", "main").stdout.strip()
    _git(repo, "branch", "feature")
    _git(repo, "checkout", "-q", "feature")
    feature_tip = _commit_file(repo, "feature.txt", "feature work")
    _git(repo, "checkout", "-q", "main")
    source_tree = _git(repo, "rev-parse", f"{feature_tip}^{{tree}}").stdout.strip()
    # A squash rewrites the commit identity but keeps the content, so the target
    # commit's tree is exactly the source tip's tree.
    target_tip = _commit_tree(repo, source_tree, base, "squash feature")
    _git(repo, "update-ref", "refs/heads/main", target_tip)
    _write_evidence(
        repo, "feature", feature_tip, target="main", before=base, after=target_tip
    )

    result = _run_in(repo, str(repo / "Makefile.ps1"), "worktree-purge", "feature")
    output = result.stdout + result.stderr

    assert result.returncode == 0, output
    assert "Justification" in output
    assert source_tree in output
    assert not _branch_exists(repo, "feature")


def test_worktree_purge_deletes_branch_integrated_into_non_head_target(
    tmp_path: Path,
) -> None:
    repo = tmp_path / "main-repo"
    _init_repo(repo)
    base = _git(repo, "rev-parse", "main").stdout.strip()
    # `disposable` is the explicit integration target and is NOT the primary
    # checkout's HEAD, so `git branch -d` would refuse even though the branch is
    # provably integrated. The recorded ancestry must authorize the delete.
    _git(repo, "branch", "disposable")
    _git(repo, "branch", "feature")
    feature_tip = _commit_on(repo, base, "feature work")
    _git(repo, "update-ref", "refs/heads/feature", feature_tip)
    target_tip = _commit_on(repo, feature_tip, "integrate feature into disposable")
    _git(repo, "update-ref", "refs/heads/disposable", target_tip)
    _write_evidence(
        repo, "feature", feature_tip, target="disposable", before=base, after=target_tip
    )

    result = _run_in(repo, str(repo / "Makefile.ps1"), "worktree-purge", "feature")
    output = result.stdout + result.stderr

    assert result.returncode == 0, output
    assert "proven an ancestor of recorded target 'disposable'" in output
    assert not _branch_exists(repo, "feature")
    assert _branch_exists(repo, "disposable")


# ---------------------------------------------------------------------------
# Docker Compose Watch candidate lane lifecycle contracts
# ---------------------------------------------------------------------------


def _makefile_function(start_marker: str, end_marker: str) -> str:
    """Return the shipping function text between two markers."""
    source = _MAKEFILE.read_text(encoding="utf-8")
    start = source.find(start_marker)
    if start < 0:
        pytest.fail(f"marker not found in Makefile.ps1: {start_marker!r}")
    end = source.find(end_marker, start)
    if end < 0:
        pytest.fail(f"end marker not found after {start_marker!r}: {end_marker!r}")
    return source[start:end]


def _run_harness(tmp_path: Path, script: str) -> subprocess.CompletedProcess[str]:
    harness = tmp_path / "watch-lane-harness.ps1"
    harness.write_text(script, encoding="utf-8")
    return _run_in(tmp_path, str(harness))


def _output_value(output: str, prefix: str) -> str:
    for line in output.splitlines():
        if line.startswith(prefix):
            return line[len(prefix) :]
    pytest.fail(f"missing {prefix!r} in output:\n{output}")


def test_compose_watch_process_match_is_project_scoped_for_wrapper_and_child(
    tmp_path: Path,
) -> None:
    """Both process names match only the derived project and the watch action."""
    func = _makefile_function(
        "function Test-ComposeWatchProcessCommandLine",
        "\nfunction Get-DevComposeWatchProcesses",
    )
    script = (
        func
        + r"""
$project = 'mkobi-mkobi-wt497-1a2b3c4d'
$wrapper = '"C:\Program Files\Docker\Docker\resources\bin\docker.exe" compose -p ' + $project + ' --env-file C:\repo\.env -f C:\repo\docker\docker-compose.yml -f C:\repo\docker\docker-compose.override.yml watch --no-up frontend'
$child = '"C:\Program Files\Docker\Docker\resources\bin\docker-compose.exe" compose -p ' + $project + ' --env-file C:\repo\.env -f C:\repo\docker\docker-compose.yml watch --no-up frontend'
$otherProject = '"C:\Program Files\Docker\Docker\resources\bin\docker.exe" compose -p mkobi watch --no-up frontend'
$prefixProject = '"C:\Program Files\Docker\Docker\resources\bin\docker.exe" compose -p ' + $project + '2 watch --no-up frontend'
$attachedUp = '"C:\Program Files\Docker\Docker\resources\bin\docker.exe" compose -p ' + $project + ' up --remove-orphans --watch'
$plainUp = '"C:\Program Files\Docker\Docker\resources\bin\docker.exe" compose -p ' + $project + ' up -d --wait'
Write-Output "WRAPPER=$(Test-ComposeWatchProcessCommandLine -CommandLine $wrapper -Project $project)"
Write-Output "CHILD=$(Test-ComposeWatchProcessCommandLine -CommandLine $child -Project $project)"
Write-Output "OTHER=$(Test-ComposeWatchProcessCommandLine -CommandLine $otherProject -Project $project)"
Write-Output "PREFIX=$(Test-ComposeWatchProcessCommandLine -CommandLine $prefixProject -Project $project)"
Write-Output "ATTACHED=$(Test-ComposeWatchProcessCommandLine -CommandLine $attachedUp -Project $project)"
Write-Output "PLAIN=$(Test-ComposeWatchProcessCommandLine -CommandLine $plainUp -Project $project)"
"""
    )
    result = _run_harness(tmp_path, script)
    output = result.stdout + result.stderr
    assert result.returncode == 0, output
    assert _output_value(result.stdout, "WRAPPER=") == "True", output
    assert _output_value(result.stdout, "CHILD=") == "True", output
    assert _output_value(result.stdout, "OTHER=") == "False", output
    assert _output_value(result.stdout, "PREFIX=") == "False", output
    assert _output_value(result.stdout, "ATTACHED=") == "False", output
    assert _output_value(result.stdout, "PLAIN=") == "False", output


def test_lifecycle_commands_stop_and_start_watch_around_compose_calls(
    tmp_path: Path,
) -> None:
    """Down/restart/dev-watch keep their Compose calls and manage the watcher."""
    down = _makefile_function("function Invoke-Down", "\nfunction Invoke-Restart")
    restart = _makefile_function("function Invoke-Restart", "\nfunction Invoke-Build")
    devwatch = _makefile_function(
        "function Invoke-DevWatch", "\nfunction Invoke-TestUp"
    )
    script = (
        r"""
$DevProject = 'mkobi-mkobi-wt497-1a2b3c4d'
$DevCompose = @('-p', $DevProject, '--env-file', '.env', '-f', 'docker/docker-compose.yml', '-f', 'docker/docker-compose.override.yml')
$DevCleanupCompose = @('-p', $DevProject, '--env-file', '.env.example', '-f', 'docker/docker-compose.yml', '-f', 'docker/docker-compose.override.yml')
$script:events = @()
$script:composeExit = 0
$script:stopFailed = $false
function Stop-DevComposeWatch {
    param([string] $Project)
    $script:events += "STOP:$Project"
    return [ordered]@{ Stopped = 1; Failed = $script:stopFailed }
}
function Start-DevComposeWatch {
    param([string[]] $Compose)
    $script:events += "START:$($Compose -join ',')"
    return $true
}
function Initialize-RedisSecrets {
    param([string] $Target)
    $script:events += "SECRETS:$Target"
}
function Invoke-CleanupCompose {
    param([string[]] $Compose, [string[]] $Arguments)
    $script:events += "DOWN:$($Arguments -join ',')"
    return [ordered]@{ ExitCode = 0; Output = @() }
}
function docker {
    param([Parameter(ValueFromRemainingArguments=$true)] $CommandArgs)
    $script:events += "DOCKER:$($CommandArgs -join ',')"
    $global:LASTEXITCODE = $script:composeExit
}
"""
        + down
        + "\n"
        + restart
        + "\n"
        + devwatch
        + r"""
Invoke-Down
Write-Output "DOWN_EXIT=$LASTEXITCODE"
Write-Output "DOWN_EVENTS=$($script:events -join ';')"
$script:events = @()
Invoke-Restart
Write-Output "RESTART_EXIT=$LASTEXITCODE"
Write-Output "RESTART_EVENTS=$($script:events -join ';')"
$script:events = @()
$script:composeExit = 2
Invoke-Restart
Write-Output "RESTART_FAIL_EXIT=$LASTEXITCODE"
Write-Output "RESTART_FAIL_EVENTS=$($script:events -join ';')"
$script:events = @()
$script:composeExit = 0
Invoke-DevWatch
Write-Output "DEVWATCH_EVENTS=$($script:events -join ';')"
$script:events = @()
$script:stopFailed = $true
Invoke-Down
Write-Output "DOWN_STOP_FAIL_EXIT=$LASTEXITCODE"
Write-Output "DOWN_STOP_FAIL_EVENTS=$($script:events -join ';')"
$script:events = @()
Invoke-Restart
Write-Output "RESTART_STOP_FAIL_EXIT=$LASTEXITCODE"
Write-Output "RESTART_STOP_FAIL_EVENTS=$($script:events -join ';')"
"""
    )
    result = _run_harness(tmp_path, script)
    output = result.stdout + result.stderr
    assert result.returncode == 0, output
    project = "mkobi-mkobi-wt497-1a2b3c4d"
    compose_args = (
        f"compose,-p,{project},--env-file,.env,-f,docker/docker-compose.yml,"
        "-f,docker/docker-compose.override.yml"
    )

    assert _output_value(result.stdout, "DOWN_EXIT=") == "0", output
    assert _output_value(result.stdout, "DOWN_EVENTS=") == (
        f"STOP:{project};DOWN:down,--remove-orphans"
    ), output

    assert _output_value(result.stdout, "RESTART_EXIT=") == "0", output
    assert _output_value(result.stdout, "RESTART_EVENTS=") == (
        f"STOP:{project};DOCKER:{compose_args},restart,app,rq-worker,frontend;"
        f"START:-p,{project},--env-file,.env,-f,docker/docker-compose.yml,"
        "-f,docker/docker-compose.override.yml"
    ), output

    assert _output_value(result.stdout, "RESTART_FAIL_EXIT=") == "2", output
    assert _output_value(result.stdout, "RESTART_FAIL_EVENTS=") == (
        f"STOP:{project};DOCKER:{compose_args},restart,app,rq-worker,frontend"
    ), output

    assert _output_value(result.stdout, "DEVWATCH_EVENTS=") == (
        f"SECRETS:dev;STOP:{project};DOCKER:{compose_args},up,--remove-orphans,--watch"
    ), output
    assert _output_value(result.stdout, "DOWN_STOP_FAIL_EXIT=") == "1", output
    assert _output_value(result.stdout, "DOWN_STOP_FAIL_EVENTS=") == (
        f"STOP:{project};DOWN:down,--remove-orphans"
    ), output
    assert _output_value(result.stdout, "RESTART_STOP_FAIL_EXIT=") == "1", output
    assert _output_value(result.stdout, "RESTART_STOP_FAIL_EVENTS=") == (
        f"STOP:{project}"
    ), output


def test_project_cleanup_stops_abandoned_dev_watch_without_a_docker_resource(
    tmp_path: Path,
) -> None:
    """Dev cleanup stops an abandoned project-scoped client; other projects do not."""
    cleanup = _makefile_function(
        "function Invoke-ProjectCleanup", "\nfunction Write-CleanupResults"
    )
    script = (
        r"""
$script:events = @()
$script:state = 'absent'
$script:stopCount = 1
$script:stopFailed = $false
function Get-ComposeProjectResourceState {
    param([string] $Project)
    return $script:state
}
function Stop-DevComposeWatch {
    param([string] $Project)
    $script:events += "STOP:$Project"
    return [ordered]@{ Stopped = $script:stopCount; Failed = $script:stopFailed }
}
function Invoke-CleanupCompose {
    param([string[]] $Compose, [string[]] $Arguments)
    $script:events += "CLEANUP:$($Arguments -join ',')"
    return [ordered]@{ ExitCode = 0; Output = @() }
}
"""
        + cleanup
        + r"""
$project = 'mkobi-mkobi-wt497-1a2b3c4d'
$r = Invoke-ProjectCleanup -Name 'dev' -Project $project -Compose @('-p', $project) -ProjectKind 'dev'
Write-Output "ABSENT_DEV_RESULT=$($r.Result)"
Write-Output "ABSENT_DEV_EVENTS=$($script:events -join ';')"
$script:events = @()
$r = Invoke-ProjectCleanup -Name 'test' -Project 'mkobi-test-lane' -Compose @('-p', 'mkobi-test-lane') -ProjectKind 'test'
Write-Output "ABSENT_TEST_RESULT=$($r.Result)"
Write-Output "ABSENT_TEST_EVENTS=$($script:events -join ';')"
$script:events = @()
$script:state = 'found'
$r = Invoke-ProjectCleanup -Name 'dev' -Project $project -Compose @('-p', $project) -ProjectKind 'dev'
Write-Output "FOUND_DEV_RESULT=$($r.Result)"
Write-Output "FOUND_DEV_EVENTS=$($script:events -join ';')"
$script:events = @()
$script:state = 'absent'
$script:stopFailed = $true
$r = Invoke-ProjectCleanup -Name 'dev' -Project $project -Compose @('-p', $project) -ProjectKind 'dev'
Write-Output "STOP_FAILED_RESULT=$($r.Result)"
Write-Output "STOP_FAILED_FAILED=$($r.Failed)"
Write-Output "STOP_FAILED_EVENTS=$($script:events -join ';')"
"""
    )
    result = _run_harness(tmp_path, script)
    output = result.stdout + result.stderr
    assert result.returncode == 0, output
    project = "mkobi-mkobi-wt497-1a2b3c4d"

    assert _output_value(result.stdout, "ABSENT_DEV_RESULT=") == "removed", output
    assert _output_value(result.stdout, "ABSENT_DEV_EVENTS=") == (f"STOP:{project}"), (
        output
    )
    assert _output_value(result.stdout, "ABSENT_TEST_RESULT=") == (
        "nothing to remove"
    ), output
    assert _output_value(result.stdout, "ABSENT_TEST_EVENTS=") == "", output
    assert _output_value(result.stdout, "FOUND_DEV_RESULT=") == "removed", output
    assert _output_value(result.stdout, "FOUND_DEV_EVENTS=") == (
        f"STOP:{project};CLEANUP:down,--remove-orphans"
    ), output
    assert _output_value(result.stdout, "STOP_FAILED_RESULT=") == (
        "failed (watch stop)"
    ), output
    assert _output_value(result.stdout, "STOP_FAILED_FAILED=") == "True", output
    assert _output_value(result.stdout, "STOP_FAILED_EVENTS=") == (f"STOP:{project}"), (
        output
    )
