r"""Host-contract tests for env-independent cleanup and volume policy.

``clean`` and ``fullclean`` used to fail when the git-ignored
``docker/secrets/acceptance.env`` did not exist, because ``docker compose``
validates ``--env-file`` before doing anything. These tests drive the shipping
``Makefile.ps1`` in scratch Git repositories with a recording fake ``docker``
on PATH (no Docker daemon), and pin:

- the acceptance teardown placeholder list against the tracked compose files;
- env-independent teardown with no acceptance.env read or created;
- the tri-state resource probe and per-project named results;
- volume policy: ``clean`` keeps volumes, ``fullclean`` removes the
  label-guarded external staging volume;
- acceptance ownership protection on ``clean``/``fullclean``;
- the ``{ Ok; Created }`` staging provisioning contract.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[1]
_MAKEFILE = _REPO_ROOT / "Makefile.ps1"
_ENV_TEMPLATE = _REPO_ROOT / ".env.example"
_STAGING_LABEL = "com.mkobi.acceptance.worktree"

pytestmark = pytest.mark.skipif(
    shutil.which("pwsh") is None or shutil.which("git") is None,
    reason="pwsh and git are required to exercise cleanup behavior",
)

_FAKE_DOCKER_PY = r"""import json
import os
import sys


def _load_state():
    with open(os.environ["FAKE_DOCKER_STATE"], encoding="utf-8") as handle:
        return json.load(handle)


def _save_state(state):
    with open(os.environ["FAKE_DOCKER_STATE"], "w", encoding="utf-8") as handle:
        json.dump(state, handle)


def _fail(message, code=1):
    print(message, file=sys.stderr)
    raise SystemExit(code)


def _project_from_label(args):
    for item in args:
        if item.startswith("label=com.docker.compose.project="):
            return item.split("=", 2)[2]
    return None


def _name_filter(args):
    for item in args:
        if item.startswith("name="):
            return item.split("=", 1)[1]
    return None


def _volume_labels(volume):
    return volume.get("Labels", volume.get("labels", {}))


def _find_volume(state, name):
    for volume in state.get("volumes", []):
        if volume.get("Name") == name:
            return volume
    return None


args = sys.argv[1:]
state = _load_state()
entry = {
    "argv": args,
    "env": {key: os.environ.get(key) for key in state.get("log_env", [])},
}
with open(os.environ["FAKE_DOCKER_LOG"], "a", encoding="utf-8") as handle:
    handle.write(json.dumps(entry) + "\n")

if args and args[0] == "ps":
    project = _project_from_label(args)
    if project in state.get("fail_ps_projects", []):
        _fail("ps failed")
    config = state.get("projects", {}).get(project, {})
    if config.get("containers"):
        print("container-" + project)
    raise SystemExit(0)

if args and args[0] == "inspect":
    ids = args[3:]
    working_dirs = state.get("container_working_dirs", {})
    for identifier in ids:
        print(working_dirs.get(identifier, state.get("default_working_dir", "")))
    raise SystemExit(0)

if args[:2] == ["network", "ls"]:
    project = _project_from_label(args)
    if state.get("fail_network_ls_all") or project in state.get(
        "fail_network_ls_projects", []
    ):
        _fail("network ls failed")
    config = state.get("projects", {}).get(project, {})
    if config.get("networks"):
        print("network-" + str(project))
    raise SystemExit(0)

if args[:2] == ["volume", "ls"]:
    project = _project_from_label(args)
    if project is not None:
        if project in state.get("fail_volume_ls_projects", []):
            _fail("volume ls failed")
        config = state.get("projects", {}).get(project, {})
        names = []
        for volume in state.get("volumes", []):
            labels = _volume_labels(volume)
            if labels.get("com.docker.compose.project") == project:
                names.append(volume["Name"])
        if config.get("volumes") is True:
            names.append("volume-" + project)
        elif isinstance(config.get("volumes"), list):
            names.extend(str(item) for item in config["volumes"])
        for volume_name in names:
            print(volume_name)
        raise SystemExit(0)
    name = _name_filter(args)
    if state.get("fail_volume_ls_name"):
        _fail("volume ls failed")
    volumes = state.get("staging_volumes", {})
    if name and name in volumes:
        print(name)
    raise SystemExit(0)

if args[:2] == ["volume", "inspect"]:
    if state.get("fail_volume_inspect"):
        _fail("volume inspect failed")
    format_value = ""
    if "--format" in args:
        format_value = args[args.index("--format") + 1]
    candidates = [
        item
        for item in args[2:]
        if not item.startswith("--") and item != format_value
    ]
    name = candidates[-1] if candidates else args[-1]
    volumes = state.get("staging_volumes", {})
    record = None
    labels = {}
    if name in volumes:
        record = volumes[name]
        labels = record.get("labels", {})
    else:
        project_volume = _find_volume(state, name)
        if project_volume is not None:
            record = project_volume
            labels = _volume_labels(project_volume)
    if record is None:
        _fail("no such volume: " + name)
    joined = " ".join(args)
    if "Labels" in joined:
        print(json.dumps(labels))
    elif "Options" in joined:
        print(json.dumps(record.get("options", {"type": "tmpfs"})))
    else:
        print(json.dumps(record))
    raise SystemExit(0)

if args[:2] == ["volume", "create"]:
    if state.get("fail_volume_create"):
        _fail("volume create failed")
    name = args[-1]
    labels = {}
    for index, item in enumerate(args):
        if item == "--label" and index + 1 < len(args):
            key, value = args[index + 1].split("=", 1)
            labels[key] = value
    volumes = state.setdefault("staging_volumes", {})
    volumes[name] = {
        "labels": labels,
        "options": state.get("created_volume_options", {"type": "tmpfs"}),
    }
    _save_state(state)
    print(name)
    raise SystemExit(0)

if args[:2] == ["volume", "rm"]:
    if state.get("fail_volume_rm"):
        _fail("volume rm failed")
    volumes = state.setdefault("staging_volumes", {})
    project_volumes = state.get("volumes", [])
    for name in args[2:]:
        volumes.pop(name, None)
        project_volumes = [
            volume for volume in project_volumes if volume.get("Name") != name
        ]
        print(name)
    state["volumes"] = project_volumes
    _save_state(state)
    raise SystemExit(0)

if args and args[0] == "compose":
    project = None
    index = 1
    while index < len(args):
        if args[index] == "-p" and index + 1 < len(args):
            project = args[index + 1]
            index += 2
            continue
        index += 1
    if "down" in args and project in state.get("fail_down_projects", []):
        _fail("down failed for " + str(project), state.get("down_failure_exit", 1))
    raise SystemExit(0)

raise SystemExit(0)
"""


def _clean_env() -> dict[str, str]:
    return {
        key: value
        for key, value in os.environ.items()
        if not key.startswith("MKOBI_STACK_")
    }


def _git(path: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603 - fixed argv built by this module
        ["git", "-C", str(path), *args],
        capture_output=True,
        text=True,
        timeout=60,
        check=True,
    )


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


def _copy_lifecycle_support(path: Path) -> None:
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


def _init_repo(path: Path, *, include_template: bool = True) -> None:
    path.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(_MAKEFILE, path / "Makefile.ps1")
    _copy_lifecycle_support(path)
    (path / ".gitignore").write_text(".env\n/docker/secrets/\n", encoding="utf-8")
    if include_template:
        shutil.copyfile(_ENV_TEMPLATE, path / ".env.example")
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
    _git(path, "branch", "feat/react")


def _linked_worktree(repo: Path, directory: Path) -> Path:
    _git(repo, "worktree", "add", "-q", "-b", "feature", str(directory))
    return directory


def _checkout(tmp_path: Path, *, include_template: bool = True) -> tuple[Path, Path]:
    repo = tmp_path / "main-repo"
    _init_repo(repo, include_template=include_template)
    linked = _linked_worktree(repo, tmp_path / "worktree")
    return repo, linked


def _attach_remote_default(repo: Path, tmp_path: Path) -> Path:
    remote = tmp_path / "origin.git"
    subprocess.run(  # noqa: S603 - fixed argv built by this module
        ["git", "init", "-q", "--bare", "-b", "main", str(remote)],
        capture_output=True,
        text=True,
        timeout=60,
        check=True,
    )
    _git(repo, "remote", "add", "origin", str(remote))
    _git(repo, "push", "-q", "-u", "origin", "main")
    _git(repo, "remote", "set-head", "origin", "main")
    return remote


def _remote_only_checkout(tmp_path: Path) -> tuple[Path, Path]:
    """A linked worktree whose only possible proof is remote default ancestry."""
    repo = tmp_path / "main-repo"
    _init_repo(repo)
    _git(repo, "branch", "-D", "feat/react")
    _attach_remote_default(repo, tmp_path)
    linked = _linked_worktree(repo, tmp_path / "worktree")
    return repo, linked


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


def _stack_info(checkout: Path) -> dict[str, Any]:
    result = _run_in(checkout, str(checkout / "Makefile.ps1"), "stack-info", "--json")
    assert result.returncode == 0, result.stdout + result.stderr
    for line in result.stdout.splitlines():
        if line.strip().startswith("{"):
            return json.loads(line)
    pytest.fail(f"stack-info produced no JSON record:\n{result.stdout}{result.stderr}")


def _staging_name(dev_project: str) -> str:
    name = f"{dev_project}-acceptance-staging"
    if len(name) > 63:
        name = name[:63].rstrip("-")
    return name


def _fake_docker_env(
    tmp_path: Path,
    state: dict[str, Any],
    *,
    log_env: list[str] | None = None,
) -> tuple[dict[str, str], Path, Path]:
    bin_dir = tmp_path / "fake-bin"
    bin_dir.mkdir(exist_ok=True)
    helper = bin_dir / "fake_docker.py"
    helper.write_text(_FAKE_DOCKER_PY, encoding="utf-8")
    state_path = tmp_path / "docker-state.json"
    log_path = tmp_path / "docker-log.jsonl"
    if log_path.exists():
        log_path.unlink()
    payload = dict(state)
    payload["log_env"] = list(log_env or [])
    state_path.write_text(json.dumps(payload), encoding="utf-8")
    command = bin_dir / "docker.cmd"
    command.write_text(
        f'@echo off\r\n"{sys.executable}" "{helper}" %*\r\n',
        encoding="ascii",
    )
    env = _clean_env()
    env["PATH"] = str(bin_dir) + os.pathsep + env.get("PATH", "")
    env["FAKE_DOCKER_STATE"] = str(state_path)
    env["FAKE_DOCKER_LOG"] = str(log_path)
    return env, log_path, state_path


def _events(log_path: Path) -> list[dict[str, Any]]:
    if not log_path.is_file():
        return []
    return [
        json.loads(line)
        for line in log_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def _compose_events(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [entry for entry in events if entry["argv"][:1] == ["compose"]]


def _project_of(argv: list[str]) -> str | None:
    if "-p" in argv:
        index = argv.index("-p")
        if index + 1 < len(argv):
            return argv[index + 1]
    return None


def _down_events(events: list[dict[str, Any]], project: str) -> list[dict[str, Any]]:
    return [
        entry
        for entry in _compose_events(events)
        if "down" in entry["argv"] and _project_of(entry["argv"]) == project
    ]


def _volume_rm_events(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [entry for entry in events if entry["argv"][:2] == ["volume", "rm"]]


def _fullclean(linked: Path, env: dict[str, str]) -> subprocess.CompletedProcess[str]:
    return _run_in(
        linked,
        str(linked / "Makefile.ps1"),
        "fullclean",
        "--yes",
        "--worktree-only",
        env=env,
    )


def _placeholder_keys() -> list[str]:
    source = _MAKEFILE.read_text(encoding="utf-8")
    start = source.index("$AcceptanceCleanupPlaceholderKeys = @(")
    end = source.index(")", start)
    return re.findall(r"'([A-Z0-9_]+)'", source[start:end])


def test_cleanup_placeholder_keys_match_compose_required_variables() -> None:
    """The constant list equals the union of `${VAR:?}` names in the two files."""
    names: set[str] = set()
    for relative in (
        "docker/docker-compose.yml",
        "docker/docker-compose.acceptance.yml",
    ):
        text = (_REPO_ROOT / relative).read_text(encoding="utf-8")
        active = "\n".join(
            line for line in text.splitlines() if not line.lstrip().startswith("#")
        )
        names.update(re.findall(r"\$\{([A-Za-z0-9_]+):\?", active))
    keys = _placeholder_keys()
    assert len(keys) == len(set(keys))
    assert set(keys) == names


def test_guard_accepts_remote_default_branch_containment_beside_local_proofs(
    tmp_path: Path,
) -> None:
    """AC1/AC2: remote default containment passes with no local proof present."""
    repo, linked = _remote_only_checkout(tmp_path)

    result = _run_in(
        linked, str(linked / "Makefile.ps1"), "fullclean", "--worktree-only", "--check"
    )
    output = result.stdout + result.stderr

    assert result.returncode == 0, output
    assert "guard passed" in output
    assert "unmerged worktree" not in output
    show_ref = subprocess.run(  # noqa: S603 - fixed argv built by this module
        [
            "git",
            "-C",
            str(repo),
            "show-ref",
            "--verify",
            "--quiet",
            "refs/mkobi/integrated/feature",
        ],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert show_ref.returncode != 0


def test_guard_accepts_remote_default_branch_ancestor_beside_local_proofs(
    tmp_path: Path,
) -> None:
    """AC1: a tip that is a strict ancestor of the fetched remote default branch passes."""
    primary, linked = _remote_only_checkout(tmp_path)
    primary_commit = _commit_file(primary, "remote-main.txt", "advance remote main")
    _git(primary, "push", "-q", "origin", "main")
    assert primary_commit

    result = _run_in(
        linked, str(linked / "Makefile.ps1"), "fullclean", "--worktree-only", "--check"
    )
    output = result.stdout + result.stderr

    assert result.returncode == 0, output
    assert "guard passed" in output
    assert "unmerged worktree" not in output


def test_guard_refuses_tip_outside_remote_default_branch_beside_local_proofs(
    tmp_path: Path,
) -> None:
    """AC2/AC9 negative: a tip outside the fetched remote default branch refuses."""
    _repo, linked = _remote_only_checkout(tmp_path)
    _commit_file(linked, "feature.txt", "feature work")

    result = _run_in(
        linked, str(linked / "Makefile.ps1"), "fullclean", "--worktree-only", "--check"
    )
    output = result.stdout + result.stderr

    assert result.returncode == 1, output
    assert "unmerged worktree" in output
    assert "closing step of pull-request delivery" in output
    assert "--allow-unmerged" in output
    assert "worktree-finish" not in output


def test_guard_refuses_when_remote_default_head_is_unresolvable(
    tmp_path: Path,
) -> None:
    """AC5: an unresolvable refs/remotes/origin/HEAD grants no proof."""
    repo, linked = _remote_only_checkout(tmp_path)
    _git(repo, "symbolic-ref", "-d", "refs/remotes/origin/HEAD")

    result = _run_in(
        linked, str(linked / "Makefile.ps1"), "fullclean", "--worktree-only", "--check"
    )
    output = result.stdout + result.stderr

    assert result.returncode == 1, output
    assert "refs/remotes/origin/HEAD does not resolve" in output
    assert "git remote set-head origin --auto" in output


def test_guard_allow_unmerged_abandons_without_writing_remote_proof_evidence(
    tmp_path: Path,
) -> None:
    """AC4: abandonment overrides the guard but records no integration evidence."""
    repo, linked = _remote_only_checkout(tmp_path)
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
    assert not (repo / ".ai" / "tmp" / "worktree-integration" / "feature.json").exists()
    show_ref = subprocess.run(  # noqa: S603 - fixed argv built by this module
        [
            "git",
            "-C",
            str(repo),
            "show-ref",
            "--verify",
            "--quiet",
            "refs/mkobi/integrated/feature",
        ],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert show_ref.returncode != 0


def test_fullclean_skips_acceptance_without_env_file_or_resources(
    tmp_path: Path,
) -> None:
    """No acceptance env and no acceptance resources: exit 0, nothing created."""
    _repo, linked = _checkout(tmp_path)
    info = _stack_info(linked)
    state = {
        "projects": {
            info["dev_project"]: {"networks": True},
            info["test_project"]: {"networks": True},
        }
    }
    env, log_path, _state_path = _fake_docker_env(tmp_path, state)

    result = _fullclean(linked, env)
    output = result.stdout + result.stderr

    assert result.returncode == 0, output
    assert "dev: removed" in output
    assert "test: removed" in output
    assert "acceptance: nothing to remove" in output
    events = _events(log_path)
    assert len(_down_events(events, info["dev_project"])) == 1
    assert len(_down_events(events, info["test_project"])) == 1
    assert _down_events(events, info["acceptance_project"]) == []
    assert not (linked / "docker" / "secrets").exists()


def test_fullclean_acceptance_teardown_uses_placeholders_not_env_file(
    tmp_path: Path,
) -> None:
    """Acceptance teardown needs no env file and uses derived placeholders."""
    _repo, linked = _checkout(tmp_path)
    info = _stack_info(linked)
    acceptance_project = info["acceptance_project"]
    staging_name = _staging_name(info["dev_project"])
    state = {"projects": {acceptance_project: {"networks": True}}}
    keys = _placeholder_keys()
    log_env = [*keys, "COMPOSE_PROFILES", "COMPOSE_ENV_FILES"]
    env, log_path, _state_path = _fake_docker_env(tmp_path, state, log_env=log_env)

    result = _fullclean(linked, env)
    output = result.stdout + result.stderr

    assert result.returncode == 0, output
    assert "acceptance: removed" in output
    events = _events(log_path)
    downs = _down_events(events, acceptance_project)
    assert len(downs) == 1
    down = downs[0]
    argv = down["argv"]
    compose_files = [
        argv[index + 1]
        for index, item in enumerate(argv)
        if item == "-f" and index + 1 < len(argv)
    ]
    assert len(compose_files) == 2
    assert compose_files[0].replace("\\", "/").endswith("docker/docker-compose.yml")
    assert (
        compose_files[1]
        .replace("\\", "/")
        .endswith("docker/docker-compose.acceptance.yml")
    )
    profiles = [
        argv[index + 1]
        for index, item in enumerate(argv)
        if item == "--profile" and index + 1 < len(argv)
    ]
    assert profiles == ["production", "acceptance"]
    assert not any("acceptance.env" in item for item in argv), argv
    assert not any(
        Path(item).resolve() == (linked / ".env").resolve() for item in argv
    ), argv
    env_file = Path(argv[argv.index("--env-file") + 1]).resolve()
    assert linked.resolve() not in env_file.parents, argv

    recorded_env = down["env"]
    assert recorded_env["ACCEPTANCE_IMAGE_TAG"] == info["acceptance_image_tag"]
    assert recorded_env["MKOBI_ACCEPTANCE_STAGING_VOLUME"] == staging_name
    assert recorded_env["MKOBI_ACCEPTANCE_STAGING_MECHANISM"] == "tmpfs"
    assert recorded_env["MKOBI_ACCEPTANCE_STAGING_BOUND_BYTES"] == "134217728"
    assert recorded_env["MKOBI_ACCEPTANCE_STAGING_RESERVE_BYTES"] == "33554432"
    for key in (
        "DATABASE__PASSWORD",
        "MKOBI_APP_PASSWORD",
        "JWT__SECRET_KEY",
        "ADMIN_USERNAME",
        "ADMIN_PASSWORD",
    ):
        assert recorded_env[key].startswith("cleanup-placeholder-"), recorded_env
    assert recorded_env["COMPOSE_PROFILES"] in (None, "")
    assert recorded_env["COMPOSE_ENV_FILES"] in (None, "")
    assert not (linked / "docker" / "secrets").exists()


def test_cleanup_ignores_corrupt_env_files_and_leaves_them_unchanged(
    tmp_path: Path,
) -> None:
    """Corrupt ignored env files cannot block cleanup and are not modified."""
    _repo, linked = _checkout(tmp_path)
    info = _stack_info(linked)
    secrets_dir = linked / "docker" / "secrets"
    secrets_dir.mkdir(parents=True)
    acceptance_env = secrets_dir / "acceptance.env"
    acceptance_bytes = b"BROKEN LINE\n\x00ACCEPTANCE_IMAGE_TAG=\n"
    acceptance_env.write_bytes(acceptance_bytes)
    env_file = linked / ".env"
    dotenv_bytes = b"DATABASE__PASSWORD=\nnot a valid line\n\x00"
    env_file.write_bytes(dotenv_bytes)
    state = {
        "projects": {
            info["dev_project"]: {"networks": True},
            info["test_project"]: {"networks": True},
            info["acceptance_project"]: {"networks": True},
        }
    }
    env, log_path, _state_path = _fake_docker_env(tmp_path, state)

    result = _fullclean(linked, env)
    output = result.stdout + result.stderr

    assert result.returncode == 0, output
    assert acceptance_env.read_bytes() == acceptance_bytes
    assert env_file.read_bytes() == dotenv_bytes
    events = _events(log_path)
    template = (linked / ".env.example").resolve()
    for project in (info["dev_project"], info["test_project"]):
        downs = _down_events(events, project)
        assert len(downs) == 1
        argv = downs[0]["argv"]
        assert "--env-file" in argv
        env_path = Path(argv[argv.index("--env-file") + 1]).resolve()
        assert env_path == template, argv
        assert not any(Path(item).name == ".env" for item in argv), argv
    acceptance_downs = _down_events(events, info["acceptance_project"])
    assert len(acceptance_downs) == 1
    assert not any("acceptance.env" in item for item in acceptance_downs[0]["argv"])


def test_one_failed_project_still_attempts_all_and_reports_results(
    tmp_path: Path,
) -> None:
    """A failed down does not short-circuit the other projects."""
    _repo, linked = _checkout(tmp_path)
    info = _stack_info(linked)
    state = {
        "projects": {
            info["dev_project"]: {"networks": True},
            info["test_project"]: {"networks": True},
            info["acceptance_project"]: {"networks": True},
        },
        "fail_down_projects": [info["test_project"]],
    }
    env, log_path, _state_path = _fake_docker_env(tmp_path, state)

    result = _fullclean(linked, env)
    output = result.stdout + result.stderr

    assert result.returncode == 1, output
    assert "dev: removed" in output
    assert "test: failed (exit 1)" in output
    assert "acceptance: removed" in output
    assert "cleanup failed: test" in output
    events = _events(log_path)
    for project in (
        info["dev_project"],
        info["test_project"],
        info["acceptance_project"],
    ):
        downs = _down_events(events, project)
        assert len(downs) == 1, (project, events)
        assert "-v" not in downs[0]["argv"]
        assert "--rmi" in downs[0]["argv"]
        assert "all" not in downs[0]["argv"]
        assert "--remove-orphans" in downs[0]["argv"]


def test_foreign_acceptance_container_refuses_before_any_teardown(
    tmp_path: Path,
) -> None:
    """Ownership runs before any mutation for clean/fullclean."""
    _repo, linked = _checkout(tmp_path)
    info = _stack_info(linked)
    acceptance_project = info["acceptance_project"]
    container_id = f"container-{acceptance_project}"
    state = {
        "projects": {acceptance_project: {"containers": True}},
        "container_working_dirs": {container_id: "C:/some/other/checkout"},
    }
    env, log_path, _state_path = _fake_docker_env(tmp_path, state)

    result = _fullclean(linked, env)
    output = result.stdout + result.stderr

    assert result.returncode == 1, output
    assert (
        "not owned by this checkout" in output or "Refusing to touch project" in output
    )
    events = _events(log_path)
    assert _compose_events(events) == []
    assert _volume_rm_events(events) == []


def test_fullclean_removes_owned_external_staging_volume(
    tmp_path: Path,
) -> None:
    """fullclean removes the external staging volume under its label guard."""
    _repo, linked = _checkout(tmp_path)
    info = _stack_info(linked)
    staging_name = _staging_name(info["dev_project"])
    state = {
        "staging_volumes": {
            staging_name: {
                "labels": {
                    _STAGING_LABEL: info["acceptance_project"],
                }
            }
        }
    }
    env, log_path, _state_path = _fake_docker_env(tmp_path, state)

    result = _fullclean(linked, env)
    output = result.stdout + result.stderr

    assert result.returncode == 0, output
    events = _events(log_path)
    assert _down_events(events, info["acceptance_project"]) == []
    removals = _volume_rm_events(events)
    assert len(removals) == 1
    assert removals[0]["argv"] == ["volume", "rm", staging_name]
    assert "acceptance: removed" in output


def test_fullclean_preserves_foreign_staging_volume_and_fails(
    tmp_path: Path,
) -> None:
    """A foreign label is preserved, named in the refusal, and fails the project."""
    _repo, linked = _checkout(tmp_path)
    info = _stack_info(linked)
    staging_name = _staging_name(info["dev_project"])
    state = {
        "projects": {info["acceptance_project"]: {"networks": True}},
        "staging_volumes": {
            staging_name: {"labels": {_STAGING_LABEL: "another-checkout"}}
        },
    }
    env, log_path, _state_path = _fake_docker_env(tmp_path, state)

    result = _fullclean(linked, env)
    output = result.stdout + result.stderr

    assert result.returncode == 1, output
    assert "refusing to remove" in output
    assert staging_name in output
    assert _STAGING_LABEL in output
    assert "acceptance: failed" in output
    assert "cleanup failed: acceptance" in output
    events = _events(log_path)
    assert _volume_rm_events(events) == []


def test_clean_keeps_volumes_and_never_removes_staging_volume(
    tmp_path: Path,
) -> None:
    """clean never passes -v and never calls docker volume rm."""
    _repo, linked = _checkout(tmp_path)
    info = _stack_info(linked)
    staging_name = _staging_name(info["dev_project"])
    state = {
        "projects": {
            info["dev_project"]: {"networks": True},
            info["test_project"]: {"networks": True},
            info["acceptance_project"]: {"networks": True},
        },
        "staging_volumes": {
            staging_name: {"labels": {_STAGING_LABEL: info["acceptance_project"]}}
        },
    }
    env, log_path, state_path = _fake_docker_env(tmp_path, state)

    result = _run_in(linked, str(linked / "Makefile.ps1"), "clean", env=env)
    output = result.stdout + result.stderr

    assert result.returncode == 0, output
    events = _events(log_path)
    compose_downs = [
        entry for entry in _compose_events(events) if "down" in entry["argv"]
    ]
    assert len(compose_downs) == 3
    for entry in compose_downs:
        assert "-v" not in entry["argv"], entry["argv"]
    assert _volume_rm_events(events) == []
    assert (
        staging_name
        in json.loads(state_path.read_text(encoding="utf-8"))["staging_volumes"]
    )


def test_isolated_fullclean_removes_project_owned_volumes_and_preserves_unowned(
    tmp_path: Path,
) -> None:
    """Isolated fullclean removes declared project-owned volumes after label checks."""
    _repo, linked = _checkout(tmp_path)
    info = _stack_info(linked)
    dev = info["dev_project"]
    test = info["test_project"]
    acceptance = info["acceptance_project"]
    owned = [
        (f"{dev}_postgres19_data", dev),
        (f"{dev}_app_data", dev),
        (f"{dev}_redis_data", dev),
        (f"{dev}_frontend_vite_cache", dev),
        (f"{test}_test_postgres19_data", test),
        (f"{test}_test_redis_data", test),
        (f"{acceptance}_acceptance_live_staging", acceptance),
    ]
    state = {
        "volumes": [
            {"Name": name, "Labels": {"com.docker.compose.project": project}}
            for name, project in owned
        ]
        + [
            {
                "Name": "foreign_postgres_data",
                "Labels": {"com.docker.compose.project": "other-checkout-project"},
            },
            {"Name": "unlabelled_persistent_data", "Labels": {}},
            {
                "Name": "mkobi_unmanaged_persistent_data",
                "Labels": {"com.docker.compose.project": dev},
            },
        ]
    }
    env, log_path, state_path = _fake_docker_env(tmp_path, state)

    result = _fullclean(linked, env)
    output = result.stdout + result.stderr

    assert result.returncode == 0, output
    assert "dev: removed" in output
    assert "test: removed" in output
    assert "acceptance: removed" in output
    events = _events(log_path)
    for project in (dev, test, acceptance):
        downs = _down_events(events, project)
        assert len(downs) == 1, (project, events)
        assert "-v" not in downs[0]["argv"]
        assert "all" not in downs[0]["argv"]
    assert all("prune" not in entry["argv"] for entry in events)
    removed = {entry["argv"][2] for entry in _volume_rm_events(events)}
    assert removed == {name for name, _project in owned}
    remaining = {
        volume["Name"]
        for volume in json.loads(state_path.read_text(encoding="utf-8"))["volumes"]
    }
    assert remaining == {
        "foreign_postgres_data",
        "unlabelled_persistent_data",
        "mkobi_unmanaged_persistent_data",
    }


def test_primary_fullclean_preserves_protected_persistent_volumes(
    tmp_path: Path,
) -> None:
    """Primary/default scope keeps protected persistent data volumes."""
    repo = tmp_path / "primary-repo"
    _init_repo(repo)
    info = _stack_info(repo)
    dev = info["dev_project"]
    state = {
        "volumes": [
            {
                "Name": "mkobi_postgres19_data",
                "Labels": {"com.docker.compose.project": dev},
            },
            {
                "Name": "mkobi_app_data",
                "Labels": {"com.docker.compose.project": dev},
            },
            {
                "Name": "mkobi_redis_data",
                "Labels": {"com.docker.compose.project": dev},
            },
            {
                "Name": "mkobi_frontend_vite_cache",
                "Labels": {"com.docker.compose.project": dev},
            },
        ]
    }
    env, log_path, state_path = _fake_docker_env(tmp_path, state)

    result = _run_in(repo, str(repo / "Makefile.ps1"), "fullclean", "--yes", env=env)
    output = result.stdout + result.stderr

    assert result.returncode == 0, output
    assert "dev: removed" in output
    events = _events(log_path)
    removed = {entry["argv"][2] for entry in _volume_rm_events(events)}
    assert removed == {"mkobi_frontend_vite_cache"}
    remaining = {
        volume["Name"]
        for volume in json.loads(state_path.read_text(encoding="utf-8"))["volumes"]
    }
    assert remaining == {
        "mkobi_postgres19_data",
        "mkobi_app_data",
        "mkobi_redis_data",
    }


def test_probe_failure_fails_project_instead_of_skipping_with_success(
    tmp_path: Path,
) -> None:
    """A failed probe is a named project failure, never 'nothing to remove'."""
    _repo, linked = _checkout(tmp_path)
    info = _stack_info(linked)
    state = {
        "projects": {
            info["dev_project"]: {"networks": True},
            info["test_project"]: {"networks": True},
            info["acceptance_project"]: {"networks": True},
        },
        "fail_network_ls_projects": [info["dev_project"]],
    }
    env, log_path, _state_path = _fake_docker_env(tmp_path, state)

    result = _fullclean(linked, env)
    output = result.stdout + result.stderr

    assert result.returncode == 1, output
    assert "dev: failed (probe failed)" in output
    assert "dev: nothing to remove" not in output
    assert "cleanup failed: dev" in output
    events = _events(log_path)
    assert _down_events(events, info["dev_project"]) == []
    assert len(_down_events(events, info["test_project"])) == 1
    assert len(_down_events(events, info["acceptance_project"])) == 1


def test_fullclean_fails_dev_when_template_missing_and_teardown_needed(
    tmp_path: Path,
) -> None:
    """A missing .env.example fails dev teardown instead of reporting success."""
    _repo, linked = _checkout(tmp_path, include_template=False)
    info = _stack_info(linked)
    state = {"projects": {info["dev_project"]: {"networks": True}}}
    env, log_path, _state_path = _fake_docker_env(tmp_path, state)

    result = _fullclean(linked, env)
    output = result.stdout + result.stderr

    assert result.returncode == 1, output
    assert "dev: failed (missing .env.example)" in output
    assert "dev: nothing to remove" not in output
    events = _events(log_path)
    assert _down_events(events, info["dev_project"]) == []


def _staging_harness(tmp_path: Path, log_path: Path, state_path: Path) -> Path:
    source = _MAKEFILE.read_text(encoding="utf-8")
    start = source.index("function Get-AcceptanceCleanupPlaceholders")
    end = source.index("function Invoke-AcceptanceServiceScript", start)
    functions = source[start:end]
    checkout = tmp_path / "harness-checkout"
    checkout.mkdir(exist_ok=True)
    harness = checkout / "harness.ps1"
    prefix = (
        f"$CheckoutRoot = '{checkout.as_posix()}'\n"
        f"$DevProject = 'harness-dev'\n"
        f"$AcceptanceProject = 'harness-acceptance'\n"
        f"$AcceptanceTag = 'acceptance-harness-dev'\n"
        f"$AcceptanceComposeFiles = @()\n"
        f"$AcceptanceStagingMechanism = 'tmpfs'\n"
        f"$AcceptanceStagingBoundBytes = 134217728\n"
        f"$AcceptanceStagingReserveBytes = 33554432\n"
        f"$AcceptanceStagingVolumeLabel = '{_STAGING_LABEL}'\n"
        "$AcceptanceCleanupPlaceholderKeys = @(\n"
        "    'DATABASE__PASSWORD', 'MKOBI_APP_PASSWORD', 'JWT__SECRET_KEY',\n"
        "    'ADMIN_USERNAME', 'ADMIN_PASSWORD', 'ACCEPTANCE_IMAGE_TAG',\n"
        "    'MKOBI_ACCEPTANCE_STAGING_BOUND_BYTES',\n"
        "    'MKOBI_ACCEPTANCE_STAGING_RESERVE_BYTES',\n"
        "    'MKOBI_ACCEPTANCE_STAGING_MECHANISM',\n"
        "    'MKOBI_ACCEPTANCE_STAGING_VOLUME'\n"
        ")\n"
        "function Invoke-CleanupCompose {\n"
        "    param([string[]] $Compose, [string[]] $Arguments, $Environment = @{})\n"
        "    $output = @(& docker compose @Compose @Arguments 2>&1)\n"
        "    return [ordered]@{ ExitCode = $LASTEXITCODE; Output = @($output) }\n"
        "}\n"
    )
    harness.write_text(prefix + functions, encoding="utf-8")
    return harness


def _run_harness(
    tmp_path: Path,
    body: str,
    state: dict[str, Any],
    *,
    env: dict[str, str] | None = None,
) -> tuple[subprocess.CompletedProcess[str], list[dict[str, Any]], dict[str, Any]]:
    fake_env, log_path, state_path = _fake_docker_env(tmp_path, state)
    if env:
        fake_env.update(env)
    harness = _staging_harness(tmp_path, log_path, state_path)
    script = harness.read_text(encoding="utf-8") + "\n" + body
    harness.write_text(script, encoding="utf-8")
    result = subprocess.run(  # noqa: S603 - fixed argv built by this module
        ["pwsh", "-NoLogo", "-NoProfile", "-NonInteractive", "-File", str(harness)],
        capture_output=True,
        text=True,
        timeout=120,
        cwd=harness.parent,
        env=fake_env,
    )
    events = _events(log_path)
    saved = json.loads(state_path.read_text(encoding="utf-8"))
    return result, events, saved


def test_remove_staging_volume_list_failure_returns_false(
    tmp_path: Path,
) -> None:
    """A failed volume list is a failure, never 'not present'."""
    state = {"fail_volume_ls_name": True}
    body = (
        "$result = Remove-AcceptanceStagingVolume -Name 'probe-staging'\n"
        'Write-Output ("RESULT=" + $result)\n'
    )
    result, events, _saved = _run_harness(tmp_path, body, state)
    output = result.stdout + result.stderr
    assert "RESULT=False" in output, output
    assert _volume_rm_events(events) == []


def test_initialize_created_then_failed_options_attempts_guarded_removal(
    tmp_path: Path,
) -> None:
    """Created=true survives an options failure so the caller removes the volume."""
    state = {
        "created_volume_options": {"type": "ext4"},
    }
    body = (
        "$res = Initialize-AcceptanceStagingVolume -Name 'probe-staging'\n"
        'Write-Output ("OK=" + $res.Ok)\n'
        'Write-Output ("CREATED=" + $res.Created)\n'
        "$provisioned = $false\n"
        "if ($res.Created) { $provisioned = $true }\n"
        "if ($provisioned) {\n"
        "    $removed = Remove-AcceptanceStagingVolume -Name 'probe-staging'\n"
        '    Write-Output ("REMOVED=" + $removed)\n'
        "}\n"
    )
    result, events, _saved = _run_harness(tmp_path, body, state)
    output = result.stdout + result.stderr
    assert "OK=False" in output, output
    assert "CREATED=True" in output, output
    assert "REMOVED=True" in output, output
    removals = _volume_rm_events(events)
    assert len(removals) == 1
    assert removals[0]["argv"] == ["volume", "rm", "probe-staging"]
    source = _MAKEFILE.read_text(encoding="utf-8")
    assert "if ($stagingResult.Created) { $provisioned = $true }" in source


def test_initialize_foreign_volume_is_not_removed(
    tmp_path: Path,
) -> None:
    """A foreign-labelled existing volume returns Ok=false, Created=false."""
    state = {
        "staging_volumes": {
            "probe-staging": {"labels": {_STAGING_LABEL: "foreign-checkout"}}
        }
    }
    body = (
        "$res = Initialize-AcceptanceStagingVolume -Name 'probe-staging'\n"
        'Write-Output ("OK=" + $res.Ok)\n'
        'Write-Output ("CREATED=" + $res.Created)\n'
    )
    result, events, saved = _run_harness(tmp_path, body, state)
    output = result.stdout + result.stderr
    assert "OK=False" in output, output
    assert "CREATED=False" in output, output
    assert _volume_rm_events(events) == []
    assert "probe-staging" in saved["staging_volumes"]
