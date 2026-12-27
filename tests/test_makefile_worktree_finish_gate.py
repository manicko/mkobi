r"""Host-contract tests for pull-request delivery preparation and closing.

``worktree-finish`` selects the pull-request preparation path when its target
names the remote default branch resolved from ``refs/remotes/origin/HEAD``. The
tests drive the shipping ``Makefile.ps1`` in scratch Git repositories with a
local bare remote and:

- a fake ``git-wt.cmd`` selected through ``$env:WORKTRUNK_BIN`` that records
  ``step rebase``/``step push``, performs the rebase and the local fast-forward;
- a fake ``pwsh.cmd`` earlier on ``PATH`` that records the gate children
  (``check``, ``test``, ``fullclean``) and returns configured exit codes, so the
  full ~30+ minute gate never runs here;
- a recording fake ``docker.cmd`` on ``PATH``;
- a recording fake ``git.cmd`` on ``PATH`` that forwards to the real Git and
  can simulate an ancestry error or a failed ``git ls-remote`` query;
- the outer PowerShell invoked by its absolute path so the fake ``pwsh.cmd``
  only affects the child gate processes.

The exit-code contract is pinned: 0 success, 1 precondition, 10 rebase, 11
check, 12 test, 13 push, 14 evidence, 15 fullclean, 16 fetch, 17 merge-proof,
18 handoff.
The migration-check prerequisite is covered by extracting the shipping
functions and proving the test Redis secret files exist before the first
test-compose call.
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
_READINESS_DIR = Path(".ai") / "tmp" / "worktree-readiness-evidence"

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
    for env_name, field in (
        ("FAKE_EVIDENCE_PATH", "evidence_present"),
        ("FAKE_READINESS_PATH", "readiness_present"),
    ):
        watched = os.environ.get(env_name)
        if watched:
            entry[field] = os.path.exists(watched)
    if extra:
        entry.update(extra)
    with open(os.environ["FAKE_EVENTS_LOG"], "a", encoding="utf-8") as handle:
        handle.write(json.dumps(entry) + "\n")


if tool == "git":
    _log()
    if (
        os.environ.get("FAKE_GIT_ANCESTRY_EXIT")
        and "merge-base" in args
        and "--is-ancestor" in args
    ):
        raise SystemExit(int(os.environ["FAKE_GIT_ANCESTRY_EXIT"]))
    if os.environ.get("FAKE_GIT_LS_REMOTE_EXIT") and "ls-remote" in args:
        raise SystemExit(int(os.environ["FAKE_GIT_LS_REMOTE_EXIT"]))
    completed = subprocess.run([os.environ["FAKE_REAL_GIT"], *args])
    raise SystemExit(completed.returncode)

if tool == "docker":
    _log()
    raise SystemExit(0)

if tool == "git-wt":
    if "rebase" in args:
        checkout = args[args.index("-C") + 1]
        target = args[-1]
        _log({"step": "rebase", "target": target})
        code = int(os.environ.get("FAKE_REBASE_EXIT", "0") or "0")
        if code != 0:
            raise SystemExit(code)
        completed = subprocess.run(
            ["git", "-C", checkout, "rebase", "--no-verify", target],
            capture_output=True,
            text=True,
        )
        if completed.returncode != 0:
            sys.stdout.write(completed.stdout)
            sys.stderr.write(completed.stderr)
        raise SystemExit(completed.returncode)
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
        if code == 0 and os.environ.get("FAKE_PWSH_FULLCLEAN_REAL") == "1":
            completed = subprocess.run([os.environ["FAKE_REAL_PWSH"], *args])
            raise SystemExit(completed.returncode)
    else:
        code = 0
    if command in {"check", "test"} and code == 0 and os.environ.get("FAKE_PWSH_MOVE_HEAD") == "1":
        subprocess.run(
            ["git", "-C", os.getcwd(), "checkout", "-q", "--detach", "HEAD~1"],
            capture_output=True,
            text=True,
            check=True,
        )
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


def _ref_tips(path: Path) -> dict[str, str]:
    output = _git(
        path, "for-each-ref", "--format=%(refname) %(objectname)", "refs/heads"
    )
    tips: dict[str, str] = {}
    for line in output.splitlines():
        name, sha = line.split(" ", 1)
        tips[name] = sha
    return tips


def _remote_tips(path: Path) -> dict[str, str]:
    output = _git(path, "for-each-ref", "--format=%(refname) %(objectname)")
    tips: dict[str, str] = {}
    for line in output.splitlines():
        name, sha = line.split(" ", 1)
        tips[name] = sha
    return tips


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


def _commit_on(repo: Path, parent: str, message: str, *extra_parents: str) -> str:
    tree = _git(repo, "rev-parse", f"{parent}^{{tree}}")
    arguments = [
        "-c",
        "user.email=worktree@example.invalid",
        "-c",
        "user.name=worktree",
        "commit-tree",
        tree,
        "-p",
        parent,
    ]
    for extra in extra_parents:
        arguments.extend(["-p", extra])
    arguments.extend(["-m", message])
    return _git(repo, *arguments)


def _init_repo(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(_MAKEFILE, path / "Makefile.ps1")
    shutil.copyfile(_REPO_ROOT / ".env.example", path / ".env.example")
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
    _git(path, "branch", "feat/react")


def _init_bare_remote(path: Path, default_branch: str) -> Path:
    subprocess.run(  # noqa: S603 - fixed argv built by this module
        ["git", "init", "-q", "--bare", "-b", default_branch, str(path)],
        capture_output=True,
        text=True,
        timeout=60,
        check=True,
    )
    return path


def _setup(
    tmp_path: Path,
    *,
    ahead: bool = True,
    remote_base: bool = True,
    default_branch: str = "main",
) -> tuple[Path, Path, Path, str, str, str]:
    """Create a repo with a local bare remote.

    The local default branch stays one commit behind the fetched remote default
    branch. With ``remote_base`` the linked source branch starts at the fetched
    remote default tip so a correct rebase onto it is a no-op.
    """
    repo = tmp_path / "main-repo"
    _init_repo(repo)
    base = _git(repo, "rev-parse", "refs/heads/main")
    remote = _init_bare_remote(tmp_path / "origin.git", default_branch)
    _git(repo, "remote", "add", "origin", str(remote))
    _git(repo, "push", "-q", "origin", f"refs/heads/main:refs/heads/{default_branch}")
    _git(repo, "fetch", "-q", "origin")
    _git(repo, "remote", "set-head", "origin", default_branch)
    advanced = _commit_on(repo, base, "advance remote default branch")
    _git(repo, "push", "-q", "origin", f"{advanced}:refs/heads/{default_branch}")
    _git(repo, "fetch", "-q", "origin")
    _git(repo, "remote", "set-head", "origin", default_branch)
    linked = tmp_path / "finish-wt"
    if remote_base:
        _git(
            repo,
            "worktree",
            "add",
            "-q",
            "-b",
            "feature",
            str(linked),
            f"refs/remotes/origin/{default_branch}",
        )
        feature_tip = advanced
    else:
        _git(repo, "worktree", "add", "-q", "-b", "feature", str(linked))
        feature_tip = base
    if ahead:
        feature_tip = _commit_file(linked, "feature.txt", "feature work")
    return repo, remote, linked, base, advanced, feature_tip


def _setup_close(
    tmp_path: Path,
    *,
    merged: bool = True,
    remote_branch: bool = False,
    dirty: bool = False,
) -> tuple[Path, Path, Path, str, str, str]:
    repo, remote, linked, base, remote_tip, feature_tip = _setup(
        tmp_path, ahead=True, remote_base=False
    )
    if merged:
        tree = _git(repo, "rev-parse", f"{feature_tip}^{{tree}}")
        merged_tip = _git(
            repo,
            "-c",
            "user.email=worktree@example.invalid",
            "-c",
            "user.name=worktree",
            "commit-tree",
            tree,
            "-p",
            remote_tip,
            "-p",
            feature_tip,
            "-m",
            "merge pull request",
        )
        _git(repo, "push", "-q", "origin", f"{merged_tip}:refs/heads/main")
        remote_tip = merged_tip
    if remote_branch:
        _git(repo, "push", "-q", "origin", "refs/heads/feature:refs/heads/feature")
    if dirty:
        (linked / "untracked.txt").touch()
    return repo, remote, linked, base, remote_tip, feature_tip


def _fake_env(
    tmp_path: Path,
    *,
    extra_env: dict[str, str] | None = None,
    evidence_path: Path | None = None,
) -> tuple[dict[str, str], Path]:
    assert _REAL_GIT is not None and _REAL_PWSH is not None
    bin_dir = tmp_path / "fake-bin"
    bin_dir.mkdir(exist_ok=True)
    helper = bin_dir / "fake_tool.py"
    helper.write_text(_FAKE_TOOL_PY, encoding="utf-8")
    for name in ("git", "git-wt", "pwsh", "docker"):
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
    env["FAKE_REAL_GIT"] = _REAL_GIT
    env["FAKE_REAL_PWSH"] = _REAL_PWSH
    if evidence_path is not None:
        env["FAKE_EVIDENCE_PATH"] = str(evidence_path)
    if extra_env:
        env.update(extra_env)
    return env, events_log


def _run_command(
    checkout: Path, env: dict[str, str], *target_args: str
) -> subprocess.CompletedProcess[str]:
    """Run the Makefile through a wrapper that puts the fake tools on PATH."""
    assert _REAL_PWSH is not None
    bin_dir = Path(env["WORKTRUNK_BIN"]).parent
    makefile = str(checkout / "Makefile.ps1").replace("'", "''")
    quoted = " ".join("'" + item.replace("'", "''") + "'" for item in target_args)
    wrapper = checkout.parent / "run-target-wrapper.ps1"
    wrapper.write_text(
        f"$env:PATH = '{bin_dir.as_posix()};' + $env:PATH\n"
        f"& '{makefile}' {quoted}\n"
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
        cwd=checkout,
        env=env,
    )


def _run_finish(
    linked: Path, env: dict[str, str], target: str
) -> subprocess.CompletedProcess[str]:
    return _run_command(linked, env, "worktree-finish", target)


def _run_close(checkout: Path, env: dict[str, str]) -> subprocess.CompletedProcess[str]:
    return _run_command(checkout, env, "worktree-close")


def _run_real(
    checkout: Path, *args: str, env: dict[str, str] | None = None
) -> subprocess.CompletedProcess[str]:
    assert _REAL_PWSH is not None
    return subprocess.run(  # noqa: S603 - fixed argv built by this module
        [
            _REAL_PWSH,
            "-NoLogo",
            "-NoProfile",
            "-NonInteractive",
            "-File",
            str(checkout / "Makefile.ps1"),
            *args,
        ],
        capture_output=True,
        text=True,
        timeout=180,
        cwd=checkout,
        env=env if env is not None else _clean_env(),
    )


def _events(log_path: Path) -> list[dict[str, Any]]:
    if not log_path.is_file():
        return []
    return [
        json.loads(line)
        for line in log_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def _tool_sequence(events: list[dict[str, Any]]) -> list[tuple[str, Any]]:
    return [
        (entry["tool"], entry.get("step") or entry.get("command"))
        for entry in events
        if entry["tool"] in ("git-wt", "pwsh", "docker")
    ]


def _git_subcommand(argv: list[str]) -> str | None:
    index = 0
    while index < len(argv):
        if argv[index] == "-C":
            index += 2
            continue
        if argv[index].startswith("-c"):
            index += 2
            continue
        return argv[index]
    return None


def _git_calls(events: list[dict[str, Any]]) -> list[list[str]]:
    return [entry["argv"] for entry in events if entry["tool"] == "git"]


def _git_commands(events: list[dict[str, Any]]) -> list[str | None]:
    return [_git_subcommand(argv) for argv in _git_calls(events)]


def _stage_results(
    output: str, tool: str = "worktree-finish"
) -> list[tuple[str, str, int]]:
    import re

    return [
        (stage, result, int(code))
        for stage, result, code in re.findall(
            rf"{re.escape(tool)} stage=([\w-]+) result=([\w-]+) exit=(\d+)", output
        )
    ]


def _inventory(repo: Path, tmp_path: Path) -> dict[str, Any]:
    assert _REAL_PWSH is not None
    harness = tmp_path / "inventory-harness.ps1"
    engine = (repo / ".ai" / "tools" / "docker_resource_lifecycle.ps1").as_posix()
    config = (repo / "docker" / "resource-lifecycle.json").as_posix()
    repo_posix = repo.as_posix()
    harness.write_text(
        "$ErrorActionPreference = 'Stop'\n"
        f". '{engine}'\n"
        f"$config = Read-DockerResourceLifecycleConfig -Path '{config}'\n"
        f"$inventory = Get-GitNativeInventory -Config $config -CheckoutRoot '{repo_posix}'\n"
        "Write-Output (ConvertTo-DockerLifecycleJson -Value $inventory)\n",
        encoding="utf-8",
    )
    result = subprocess.run(  # noqa: S603 - fixed argv built by this module
        [
            _REAL_PWSH,
            "-NoLogo",
            "-NoProfile",
            "-NonInteractive",
            "-File",
            str(harness),
        ],
        capture_output=True,
        text=True,
        timeout=120,
        cwd=tmp_path,
        env=_clean_env(),
    )
    output = result.stdout + result.stderr
    assert result.returncode == 0, output
    for line in output.splitlines():
        if line.startswith("{"):
            return json.loads(line)
    pytest.fail(f"inventory produced no JSON record:\n{output}")


def _readiness_record(repo: Path, branch: str = "feature") -> dict[str, Any]:
    path = repo / _READINESS_DIR / f"{branch}.json"
    assert path.is_file(), f"readiness record missing: {path}"
    return json.loads(path.read_text(encoding="utf-8"))


# ---------------------------------------------------------------------------
# Pull-request preparation path (default branch)
# ---------------------------------------------------------------------------


def test_default_path_success_stages_readiness_and_handoff(tmp_path: Path) -> None:
    repo, remote, linked, base, remote_tip, feature_tip = _setup(
        tmp_path, ahead=True, remote_base=True
    )
    env, log_path = _fake_env(tmp_path)
    refs_before = _ref_tips(repo)
    remote_before = _remote_tips(remote)

    result = _run_finish(linked, env, "main")
    output = result.stdout + result.stderr

    assert result.returncode == 0, output
    assert _stage_results(output) == [
        ("fetch", "passed", 0),
        ("rebase", "passed", 0),
        ("check", "passed", 0),
        ("test", "passed", 0),
        ("evidence", "recorded", 0),
        ("handoff", "passed", 0),
    ]
    stages = [stage for stage, _result, _code in _stage_results(output)]
    assert "push" not in stages
    assert "fullclean" not in stages
    assert _ref_tips(repo) == refs_before
    assert _remote_tips(remote) == remote_before
    assert linked.is_dir()
    assert _git(repo, "rev-parse", "refs/heads/feature") == feature_tip
    assert _git(repo, "rev-parse", "refs/heads/main") == base
    assert _git(repo, "rev-parse", "refs/heads/feat/react") == base
    assert not _ref_exists(repo, "refs/mkobi/integrated/feature")
    assert not (repo / _EVIDENCE_DIR / "feature.json").exists()
    assert _git(repo, "rev-parse", "refs/mkobi/ready/feature") == feature_tip
    record = _readiness_record(repo)
    assert record["branch"] == "feature"
    assert record["source_tip"] == feature_tip
    assert record["base_ref"] == "refs/remotes/origin/main"
    assert record["base_tip"] == remote_tip
    assert record["check"] == "passed"
    assert record["test"] == "passed"
    assert record["recorded_at"]

    events = _events(log_path)
    assert _tool_sequence(events) == [
        ("git-wt", "rebase"),
        ("pwsh", "check"),
        ("pwsh", "test"),
    ]
    rebase_event = next(
        entry
        for entry in events
        if entry["tool"] == "git-wt" and entry.get("step") == "rebase"
    )
    assert rebase_event["target"] == "refs/remotes/origin/main"
    git_commands = _git_commands(events)
    assert "fetch" in git_commands
    assert "push" not in git_commands
    fetch_index = next(
        index
        for index, entry in enumerate(events)
        if entry["tool"] == "git" and _git_subcommand(entry["argv"]) == "fetch"
    )
    rebase_index = next(
        index
        for index, entry in enumerate(events)
        if entry["tool"] == "git-wt" and entry.get("step") == "rebase"
    )
    assert fetch_index < rebase_index
    assert not any(entry["tool"] == "docker" for entry in events)
    for argv in _git_calls(events):
        subcommand = _git_subcommand(argv)
        assert not (subcommand == "branch" and ("-d" in argv or "-D" in argv))
        assert not (subcommand == "worktree" and "remove" in argv)

    assert f"Verified source tip: {feature_tip}" in output
    assert "git push -u origin feature" in output
    assert "gh pr create --base main --head feature" in output
    assert "worktree and its stacks are kept" in output


def test_default_path_dirty_tree_precondition_refusal_exits_1(
    tmp_path: Path,
) -> None:
    repo, _remote, linked, _base, _remote_tip, _feature_tip = _setup(
        tmp_path, ahead=True, remote_base=True
    )
    (linked / "untracked.txt").touch()
    env, log_path = _fake_env(tmp_path)
    refs_before = _ref_tips(repo)

    result = _run_finish(linked, env, "main")
    output = result.stdout + result.stderr

    assert result.returncode == 1, output
    assert _stage_results(output) == [("precondition", "failed", 1)]
    assert "Commit the intended worktree changes" in result.stderr
    events = _events(log_path)
    assert _tool_sequence(events) == []
    assert "fetch" not in _git_commands(events)
    assert _ref_tips(repo) == refs_before
    assert (linked / "untracked.txt").exists()
    assert not _ref_exists(repo, "refs/mkobi/ready/feature")


@pytest.mark.parametrize("target", ["main", "origin/main", "refs/remotes/origin/main"])
def test_default_path_accepts_every_default_branch_name(
    tmp_path: Path, target: str
) -> None:
    repo, _remote, linked, base, remote_tip, feature_tip = _setup(
        tmp_path, ahead=True, remote_base=True
    )
    env, log_path = _fake_env(tmp_path)
    refs_before = _ref_tips(repo)

    result = _run_finish(linked, env, target)
    output = result.stdout + result.stderr

    assert result.returncode == 0, output
    assert [stage for stage, _r, _c in _stage_results(output)] == [
        "fetch",
        "rebase",
        "check",
        "test",
        "evidence",
        "handoff",
    ]
    assert _ref_tips(repo) == refs_before
    assert _git(repo, "rev-parse", "refs/mkobi/ready/feature") == feature_tip
    record = _readiness_record(repo)
    assert record["base_ref"] == "refs/remotes/origin/main"
    assert record["base_tip"] == remote_tip
    assert _git(repo, "rev-parse", "refs/heads/main") == base
    rebase_event = next(
        entry
        for entry in _events(log_path)
        if entry["tool"] == "git-wt" and entry.get("step") == "rebase"
    )
    assert rebase_event["target"] == "refs/remotes/origin/main"


def test_default_path_remote_default_branch_name_is_not_hardcoded(
    tmp_path: Path,
) -> None:
    repo, _remote, linked, base, remote_tip, feature_tip = _setup(
        tmp_path, ahead=True, remote_base=True, default_branch="trunk"
    )
    env, log_path = _fake_env(tmp_path)
    refs_before = _ref_tips(repo)

    result = _run_finish(linked, env, "trunk")
    output = result.stdout + result.stderr

    assert result.returncode == 0, output
    assert _ref_tips(repo) == refs_before
    assert _git(repo, "rev-parse", "refs/mkobi/ready/feature") == feature_tip
    record = _readiness_record(repo)
    assert record["base_ref"] == "refs/remotes/origin/trunk"
    assert record["base_tip"] == remote_tip
    assert _git(repo, "rev-parse", "refs/heads/main") == base
    assert "gh pr create --base trunk --head feature" in output
    rebase_event = next(
        entry
        for entry in _events(log_path)
        if entry["tool"] == "git-wt" and entry.get("step") == "rebase"
    )
    assert rebase_event["target"] == "refs/remotes/origin/trunk"


def test_default_path_fetch_failure_exits_16_and_runs_nothing(
    tmp_path: Path,
) -> None:
    repo, _remote, linked, _base, _remote_tip, _feature_tip = _setup(
        tmp_path, ahead=True, remote_base=True
    )
    env, log_path = _fake_env(tmp_path)
    _git(repo, "remote", "set-url", "origin", str(tmp_path / "missing-origin.git"))
    refs_before = _ref_tips(repo)

    result = _run_finish(linked, env, "main")
    output = result.stdout + result.stderr

    assert result.returncode == 16, output
    assert _stage_results(output) == [("fetch", "failed", 16)]
    assert "Could not fetch 'origin'" in output
    assert "Nothing else ran" in output
    events = _events(log_path)
    assert _tool_sequence(events) == []
    assert "fetch" in _git_commands(events)
    assert _ref_tips(repo) == refs_before
    assert not _ref_exists(repo, "refs/mkobi/ready/feature")
    assert not (repo / _READINESS_DIR / "feature.json").exists()
    assert linked.is_dir()


def test_default_path_rebase_failure_exits_10(tmp_path: Path) -> None:
    repo, _remote, linked, _base, _remote_tip, feature_tip = _setup(
        tmp_path, ahead=True, remote_base=True
    )
    env, log_path = _fake_env(tmp_path, extra_env={"FAKE_REBASE_EXIT": "1"})
    refs_before = _ref_tips(repo)

    result = _run_finish(linked, env, "main")
    output = result.stdout + result.stderr

    assert result.returncode == 10, output
    assert _stage_results(output) == [
        ("fetch", "passed", 0),
        ("rebase", "failed", 10),
    ]
    assert "failed or left a conflict" in output
    assert _tool_sequence(_events(log_path)) == [("git-wt", "rebase")]
    rebase_event = next(
        entry
        for entry in _events(log_path)
        if entry["tool"] == "git-wt" and entry.get("step") == "rebase"
    )
    assert rebase_event["target"] == "refs/remotes/origin/main"
    assert _ref_tips(repo) == refs_before
    assert _git(repo, "rev-parse", "refs/heads/feature") == feature_tip
    assert not _ref_exists(repo, "refs/mkobi/ready/feature")
    assert not (repo / _READINESS_DIR / "feature.json").exists()
    assert linked.is_dir()


def test_default_path_check_failure_exits_11(tmp_path: Path) -> None:
    repo, _remote, linked, _base, _remote_tip, feature_tip = _setup(
        tmp_path, ahead=True, remote_base=True
    )
    env, log_path = _fake_env(tmp_path, extra_env={"FAKE_PWSH_CHECK_EXIT": "1"})
    refs_before = _ref_tips(repo)

    result = _run_finish(linked, env, "main")
    output = result.stdout + result.stderr

    assert result.returncode == 11, output
    assert _stage_results(output) == [
        ("fetch", "passed", 0),
        ("rebase", "passed", 0),
        ("check", "failed", 11),
    ]
    assert "gate failed on the rebased tip" in output
    assert _tool_sequence(_events(log_path)) == [
        ("git-wt", "rebase"),
        ("pwsh", "check"),
    ]
    assert _ref_tips(repo) == refs_before
    assert _git(repo, "rev-parse", "refs/heads/feature") == feature_tip
    assert not _ref_exists(repo, "refs/mkobi/ready/feature")
    assert not (repo / _READINESS_DIR / "feature.json").exists()
    assert linked.is_dir()


def test_default_path_test_failure_exits_12(tmp_path: Path) -> None:
    repo, _remote, linked, _base, _remote_tip, feature_tip = _setup(
        tmp_path, ahead=True, remote_base=True
    )
    env, log_path = _fake_env(tmp_path, extra_env={"FAKE_PWSH_TEST_EXIT": "1"})
    refs_before = _ref_tips(repo)

    result = _run_finish(linked, env, "main")
    output = result.stdout + result.stderr

    assert result.returncode == 12, output
    assert _stage_results(output) == [
        ("fetch", "passed", 0),
        ("rebase", "passed", 0),
        ("check", "passed", 0),
        ("test", "failed", 12),
    ]
    assert "full Python test suite failed on the rebased tip" in output
    assert _tool_sequence(_events(log_path)) == [
        ("git-wt", "rebase"),
        ("pwsh", "check"),
        ("pwsh", "test"),
    ]
    assert _ref_tips(repo) == refs_before
    assert _git(repo, "rev-parse", "refs/heads/feature") == feature_tip
    assert not _ref_exists(repo, "refs/mkobi/ready/feature")
    assert not (repo / _READINESS_DIR / "feature.json").exists()
    assert linked.is_dir()


def test_default_path_head_changed_during_gate_exits_14_without_recording(
    tmp_path: Path,
) -> None:
    repo, _remote, linked, _base, _remote_tip, feature_tip = _setup(
        tmp_path, ahead=True, remote_base=True
    )
    env, log_path = _fake_env(tmp_path, extra_env={"FAKE_PWSH_MOVE_HEAD": "1"})
    refs_before = _ref_tips(repo)

    result = _run_finish(linked, env, "main")
    output = result.stdout + result.stderr

    assert result.returncode == 14, output
    assert _stage_results(output) == [
        ("fetch", "passed", 0),
        ("rebase", "passed", 0),
        ("check", "passed", 0),
        ("test", "passed", 0),
        ("evidence", "failed", 14),
    ]
    assert "HEAD changed from the verified rebased tip" in output
    assert _ref_tips(repo) == refs_before
    assert _git(repo, "rev-parse", "refs/heads/feature") == feature_tip
    assert not _ref_exists(repo, "refs/mkobi/ready/feature")
    assert not (repo / _READINESS_DIR / "feature.json").exists()
    assert not _ref_exists(repo, "refs/mkobi/integrated/feature")
    assert linked.is_dir()


def test_default_path_readiness_write_failure_exits_14(tmp_path: Path) -> None:
    repo, _remote, linked, _base, _remote_tip, feature_tip = _setup(
        tmp_path, ahead=True, remote_base=True
    )
    blocker = repo / ".ai" / "tmp" / "worktree-readiness-evidence"
    blocker.parent.mkdir(parents=True, exist_ok=True)
    blocker.write_text("block readiness directory creation\n", encoding="utf-8")
    env, _log_path = _fake_env(tmp_path)
    refs_before = _ref_tips(repo)

    result = _run_finish(linked, env, "main")
    output = result.stdout + result.stderr

    assert result.returncode == 14, output
    assert _stage_results(output) == [
        ("fetch", "passed", 0),
        ("rebase", "passed", 0),
        ("check", "passed", 0),
        ("test", "passed", 0),
        ("evidence", "failed", 14),
    ]
    assert "Recording readiness evidence failed" in output
    assert _ref_tips(repo) == refs_before
    assert not _ref_exists(repo, "refs/mkobi/ready/feature")
    assert not (repo / _READINESS_DIR / "feature.json").exists()
    assert linked.is_dir()


def test_default_path_already_contained_skips_gate_and_names_close(
    tmp_path: Path,
) -> None:
    repo, _remote, linked, _base, _remote_tip, feature_tip = _setup(
        tmp_path, ahead=False, remote_base=True
    )
    env, log_path = _fake_env(tmp_path)
    refs_before = _ref_tips(repo)

    result = _run_finish(linked, env, "main")
    output = result.stdout + result.stderr

    assert result.returncode == 0, output
    assert _stage_results(output) == [
        ("fetch", "passed", 0),
        ("handoff", "already-contained", 0),
    ]
    assert "already contained in the fetched remote default branch" in output
    assert "nothing is prepared" in output
    assert "gate and readiness evidence are skipped" in output
    assert "pull request has merged" in output
    assert "worktree-close" in output
    events = _events(log_path)
    assert _tool_sequence(events) == []
    assert "fetch" in _git_commands(events)
    assert "push" not in _git_commands(events)
    assert _ref_tips(repo) == refs_before
    assert _git(repo, "rev-parse", "refs/heads/feature") == feature_tip
    assert not _ref_exists(repo, "refs/mkobi/ready/feature")
    assert not (repo / _READINESS_DIR / "feature.json").exists()
    assert not _ref_exists(repo, "refs/mkobi/integrated/feature")
    assert linked.is_dir()


def test_default_path_already_ancestor_skips_preparation(tmp_path: Path) -> None:
    repo, _remote, linked, _base, remote_tip, feature_tip = _setup(
        tmp_path, ahead=False, remote_base=True
    )
    advanced = _commit_on(repo, remote_tip, "remote advances past source")
    _git(repo, "push", "-q", "origin", f"{advanced}:refs/heads/main")
    env, log_path = _fake_env(tmp_path)
    refs_before = _ref_tips(repo)

    result = _run_finish(linked, env, "main")
    output = result.stdout + result.stderr

    assert result.returncode == 0, output
    assert _stage_results(output) == [
        ("fetch", "passed", 0),
        ("handoff", "already-contained", 0),
    ]
    assert "already contained in the fetched remote default branch" in output
    assert _ref_tips(repo) == refs_before
    assert _git(repo, "rev-parse", "refs/heads/feature") == feature_tip
    assert not _ref_exists(repo, "refs/mkobi/ready/feature")
    assert not (repo / _READINESS_DIR / "feature.json").exists()
    assert _tool_sequence(_events(log_path)) == []


def test_readiness_evidence_never_counts_as_integration(tmp_path: Path) -> None:
    repo, _remote, linked, _base, _remote_tip, feature_tip = _setup(
        tmp_path, ahead=True, remote_base=True
    )
    env, _log_path = _fake_env(tmp_path)

    result = _run_finish(linked, env, "main")
    output = result.stdout + result.stderr
    assert result.returncode == 0, output
    assert _ref_exists(repo, "refs/mkobi/ready/feature")
    record = _readiness_record(repo)
    assert record["source_tip"] == feature_tip

    guard = _run_real(linked, "fullclean", "--worktree-only", "--check")
    guard_output = guard.stdout + guard.stderr
    assert guard.returncode == 1, guard_output
    assert "unmerged worktree" in guard_output
    assert "worktree-close" in guard_output
    assert "guard passed" not in guard_output

    inventory = _inventory(repo, tmp_path)
    worktree = next(
        item for item in inventory["Worktrees"] if item["Branch"] == "feature"
    )
    assert worktree["Integrated"] is False
    branch = next(item for item in inventory["Branches"] if item["Name"] == "feature")
    assert branch["Integrated"] is False
    assert inventory["IntegrationRefs"] == []
    assert inventory["IntegrationRecords"] == []

    _git(repo, "worktree", "remove", "--force", str(linked))
    purge = _run_real(repo, "worktree-purge", "feature")
    purge_output = purge.stdout + purge.stderr
    assert purge.returncode != 0, purge_output
    assert "no recorded integration evidence" in purge_output
    assert _ref_exists(repo, "refs/heads/feature")
    assert _ref_exists(repo, "refs/mkobi/ready/feature")


# ---------------------------------------------------------------------------
# Local-target path (unchanged stages and exit codes)
# ---------------------------------------------------------------------------


def test_local_target_path_green_order_is_rebase_check_test_push_evidence_fullclean(
    tmp_path: Path,
) -> None:
    repo, remote, linked, base, _remote_tip, feature_tip = _setup(
        tmp_path, ahead=True, remote_base=False
    )
    evidence_path = repo / _EVIDENCE_DIR / "feature.json"
    env, log_path = _fake_env(tmp_path, evidence_path=evidence_path)
    remote_before = _remote_tips(remote)

    result = _run_finish(linked, env, "feat/react")
    output = result.stdout + result.stderr

    assert result.returncode == 0, output
    assert _tool_sequence(_events(log_path)) == [
        ("git-wt", "rebase"),
        ("pwsh", "check"),
        ("pwsh", "test"),
        ("git-wt", "push"),
        ("pwsh", "fullclean"),
    ]
    events = _events(log_path)
    fullclean_event = events[-1]
    assert fullclean_event["evidence_present"] is True
    assert "fetch" not in _git_commands(events)
    assert "push" not in _git_commands(events)

    results = _stage_results(output)
    stages = [stage for stage, _result, _code in results]
    for expected in ("rebase", "check", "test", "push", "evidence", "fullclean"):
        assert expected in stages, results
    assert _git(repo, "rev-parse", "refs/heads/feat/react") == feature_tip
    assert _git(repo, "rev-parse", "refs/heads/main") == base
    assert _remote_tips(remote) == remote_before
    record = json.loads(evidence_path.read_text(encoding="utf-8"))
    assert record["source_tip"] == feature_tip
    assert record["target_before"] == base
    assert record["target_after"] == feature_tip
    assert record["target"] == "feat/react"
    assert _git(repo, "rev-parse", "refs/mkobi/integrated/feature") == feature_tip
    assert not _ref_exists(repo, "refs/mkobi/ready/feature")


def test_local_target_path_check_failure_blocks_push_with_exit_11(
    tmp_path: Path,
) -> None:
    repo, _remote, linked, base, _remote_tip, _feature_tip = _setup(
        tmp_path, ahead=True, remote_base=False
    )
    evidence_path = repo / _EVIDENCE_DIR / "feature.json"
    env, log_path = _fake_env(
        tmp_path,
        extra_env={"FAKE_PWSH_CHECK_EXIT": "1"},
        evidence_path=evidence_path,
    )

    result = _run_finish(linked, env, "feat/react")
    output = result.stdout + result.stderr

    assert result.returncode == 11, output
    assert "stage=check result=failed exit=11" in output
    assert _tool_sequence(_events(log_path)) == [
        ("git-wt", "rebase"),
        ("pwsh", "check"),
    ]
    assert _git(repo, "rev-parse", "refs/heads/feat/react") == base
    assert not evidence_path.exists()
    assert not _ref_exists(repo, "refs/mkobi/integrated/feature")


def test_local_target_path_test_failure_blocks_push_with_exit_12(
    tmp_path: Path,
) -> None:
    repo, _remote, linked, base, _remote_tip, _feature_tip = _setup(
        tmp_path, ahead=True, remote_base=False
    )
    evidence_path = repo / _EVIDENCE_DIR / "feature.json"
    env, log_path = _fake_env(
        tmp_path,
        extra_env={"FAKE_PWSH_TEST_EXIT": "1"},
        evidence_path=evidence_path,
    )

    result = _run_finish(linked, env, "feat/react")
    output = result.stdout + result.stderr

    assert result.returncode == 12, output
    assert "stage=test result=failed exit=12" in output
    assert _tool_sequence(_events(log_path)) == [
        ("git-wt", "rebase"),
        ("pwsh", "check"),
        ("pwsh", "test"),
    ]
    assert _git(repo, "rev-parse", "refs/heads/feat/react") == base
    assert not evidence_path.exists()
    assert not _ref_exists(repo, "refs/mkobi/integrated/feature")


def test_local_target_path_rebase_failure_stops_with_exit_10(
    tmp_path: Path,
) -> None:
    repo, _remote, linked, base, _remote_tip, _feature_tip = _setup(
        tmp_path, ahead=True, remote_base=False
    )
    evidence_path = repo / _EVIDENCE_DIR / "feature.json"
    env, log_path = _fake_env(
        tmp_path,
        extra_env={"FAKE_REBASE_EXIT": "1"},
        evidence_path=evidence_path,
    )

    result = _run_finish(linked, env, "feat/react")
    output = result.stdout + result.stderr

    assert result.returncode == 10, output
    assert "stage=rebase result=failed exit=10" in output
    assert _tool_sequence(_events(log_path)) == [("git-wt", "rebase")]
    assert _git(repo, "rev-parse", "refs/heads/feat/react") == base
    assert not evidence_path.exists()


def test_local_target_path_push_refusal_leaves_target_untouched_with_exit_13(
    tmp_path: Path,
) -> None:
    repo, _remote, linked, base, _remote_tip, _feature_tip = _setup(
        tmp_path, ahead=True, remote_base=False
    )
    evidence_path = repo / _EVIDENCE_DIR / "feature.json"
    env, log_path = _fake_env(
        tmp_path,
        extra_env={"FAKE_PUSH_EXIT": "1"},
        evidence_path=evidence_path,
    )

    result = _run_finish(linked, env, "feat/react")
    output = result.stdout + result.stderr

    assert result.returncode == 13, output
    assert "stage=push result=failed exit=13" in output
    assert _tool_sequence(_events(log_path)) == [
        ("git-wt", "rebase"),
        ("pwsh", "check"),
        ("pwsh", "test"),
        ("git-wt", "push"),
    ]
    assert _git(repo, "rev-parse", "refs/heads/feat/react") == base
    assert not evidence_path.exists()


def test_local_target_path_evidence_failure_after_push_exits_14(
    tmp_path: Path,
) -> None:
    repo, _remote, linked, _base, _remote_tip, feature_tip = _setup(
        tmp_path, ahead=True, remote_base=False
    )
    blocker = repo / ".git" / "refs" / "mkobi" / "integrated"
    blocker.parent.mkdir(parents=True, exist_ok=True)
    blocker.write_text("block integration ref creation\n", encoding="utf-8")
    evidence_path = repo / _EVIDENCE_DIR / "feature.json"
    env, log_path = _fake_env(tmp_path, evidence_path=evidence_path)

    result = _run_finish(linked, env, "feat/react")
    output = result.stdout + result.stderr

    assert result.returncode == 14, output
    assert "stage=evidence result=failed exit=14" in output
    assert ("pwsh", "fullclean") not in _tool_sequence(_events(log_path))
    assert _git(repo, "rev-parse", "refs/heads/feat/react") == feature_tip


def test_local_target_path_fullclean_failure_after_evidence_exits_15(
    tmp_path: Path,
) -> None:
    repo, _remote, linked, _base, _remote_tip, feature_tip = _setup(
        tmp_path, ahead=True, remote_base=False
    )
    evidence_path = repo / _EVIDENCE_DIR / "feature.json"
    env, log_path = _fake_env(
        tmp_path,
        extra_env={"FAKE_PWSH_FULLCLEAN_EXIT": "1"},
        evidence_path=evidence_path,
    )

    result = _run_finish(linked, env, "feat/react")
    output = result.stdout + result.stderr

    assert result.returncode == 15, output
    assert "stage=fullclean result=failed exit=15" in output
    assert "Retry" in output
    assert _tool_sequence(_events(log_path))[-1] == ("pwsh", "fullclean")
    assert _git(repo, "rev-parse", "refs/heads/feat/react") == feature_tip
    assert evidence_path.exists()


def test_local_target_path_already_ancestor_skips_gate_and_exits_0(
    tmp_path: Path,
) -> None:
    repo, _remote, linked, base, _remote_tip, _feature_tip = _setup(
        tmp_path, ahead=False, remote_base=False
    )
    evidence_path = repo / _EVIDENCE_DIR / "feature.json"
    env, log_path = _fake_env(tmp_path, evidence_path=evidence_path)

    result = _run_finish(linked, env, "feat/react")
    output = result.stdout + result.stderr

    assert result.returncode == 0, output
    assert "already an ancestor" in output
    assert "nothing is being integrated" in output
    assert "gate is skipped" in output
    assert _tool_sequence(_events(log_path)) == [("pwsh", "fullclean")]
    assert _git(repo, "rev-parse", "refs/heads/feat/react") == base
    record = json.loads(evidence_path.read_text(encoding="utf-8"))
    assert record["source_tip"] == base
    assert record["target_before"] == base
    assert record["target_after"] == base
    assert record["target"] == "feat/react"


@pytest.mark.parametrize(
    "protected", ["codex/experiment", "worktree/mkobi-lucky-circuit-68f39df0"]
)
def test_local_target_path_refuses_protected_targets_except_feat_react(
    tmp_path: Path, protected: str
) -> None:
    repo, _remote, linked, base, _remote_tip, _feature_tip = _setup(
        tmp_path, ahead=True, remote_base=False
    )
    _git(repo, "branch", protected, base)
    env, log_path = _fake_env(tmp_path)
    refs_before = _ref_tips(repo)

    result = _run_finish(linked, env, protected)
    output = result.stdout + result.stderr

    assert result.returncode == 1, output
    assert _stage_results(output) == [("precondition", "failed", 1)]
    assert "refuses protected branch" in output
    assert "feat/react" in output
    assert _tool_sequence(_events(log_path)) == []
    assert "fetch" not in _git_commands(_events(log_path))
    assert _ref_tips(repo) == refs_before


def test_local_target_path_refuses_local_default_branch_when_remote_default_differs(
    tmp_path: Path,
) -> None:
    repo, _remote, linked, base, _remote_tip, _feature_tip = _setup(
        tmp_path, ahead=True, remote_base=False, default_branch="trunk"
    )
    env, log_path = _fake_env(tmp_path)
    refs_before = _ref_tips(repo)

    result = _run_finish(linked, env, "main")
    output = result.stdout + result.stderr

    assert result.returncode == 1, output
    assert _stage_results(output) == [("precondition", "failed", 1)]
    assert "refuses protected branch 'main'" in output
    assert _tool_sequence(_events(log_path)) == []
    assert _ref_tips(repo) == refs_before
    assert _git(repo, "rev-parse", "refs/heads/main") == base


def test_local_target_path_refuses_case_variant_of_remote_default_branch(
    tmp_path: Path,
) -> None:
    repo, remote, linked, base, _remote_tip, _feature_tip = _setup(
        tmp_path, ahead=True, remote_base=False, default_branch="trunk"
    )
    _git(repo, "branch", "trunk", base)
    env, log_path = _fake_env(tmp_path)
    refs_before = _ref_tips(repo)
    remote_before = _remote_tips(remote)
    case_insensitive = _ref_exists(repo, "refs/heads/TRUNK")

    result = _run_finish(linked, env, "TRUNK")
    output = result.stdout + result.stderr

    assert result.returncode == 1, output
    assert _stage_results(output) == [("precondition", "failed", 1)]
    if case_insensitive:
        assert "refuses the default branch 'trunk'" in output
    else:
        assert "The target must be an existing local branch." in output
    events = _events(log_path)
    assert _tool_sequence(events) == []
    git_commands = _git_commands(events)
    assert "fetch" not in git_commands
    assert "push" not in git_commands
    assert "update-ref" not in git_commands
    assert _ref_tips(repo) == refs_before
    assert _remote_tips(remote) == remote_before
    assert _git(repo, "rev-parse", "refs/heads/trunk") == base
    assert not _ref_exists(repo, "refs/mkobi/ready/feature")
    assert not _ref_exists(repo, "refs/mkobi/integrated/feature")
    assert not (repo / _READINESS_DIR / "feature.json").exists()
    assert not (repo / _EVIDENCE_DIR / "feature.json").exists()
    assert linked.is_dir()
    assert _git(linked, "branch", "--show-current") == "feature"


@pytest.mark.parametrize("target", ["main", "feat/react"])
def test_unresolvable_remote_default_head_refuses_every_target(
    tmp_path: Path, target: str
) -> None:
    repo, _remote, linked, _base, _remote_tip, _feature_tip = _setup(
        tmp_path, ahead=True, remote_base=False
    )
    _git(repo, "symbolic-ref", "-d", "refs/remotes/origin/HEAD")
    env, log_path = _fake_env(tmp_path)
    refs_before = _ref_tips(repo)

    result = _run_finish(linked, env, target)
    output = result.stdout + result.stderr

    assert result.returncode == 1, output
    assert _stage_results(output) == [("precondition", "failed", 1)]
    assert "refs/remotes/origin/HEAD" in output
    assert "git remote set-head origin --auto" in output
    assert "Neither the pull-request path nor the local-target path" in output
    events = _events(log_path)
    assert _tool_sequence(events) == []
    assert "fetch" not in _git_commands(events)
    assert _ref_tips(repo) == refs_before
    assert not _ref_exists(repo, "refs/mkobi/ready/feature")
    assert linked.is_dir()


# ---------------------------------------------------------------------------
# Closing step: worktree-close
# ---------------------------------------------------------------------------


def test_worktree_close_success_merged_prints_handoff_and_keeps_environment(
    tmp_path: Path,
) -> None:
    repo, remote, linked, base, _remote_tip, feature_tip = _setup_close(
        tmp_path, merged=True, remote_branch=True
    )
    env, log_path = _fake_env(tmp_path, extra_env={"FAKE_PWSH_FULLCLEAN_REAL": "1"})
    refs_before = _ref_tips(repo)
    remote_before = _remote_tips(remote)

    result = _run_close(linked, env)
    output = result.stdout + result.stderr

    assert result.returncode == 0, output
    assert _stage_results(output, "worktree-close") == [
        ("precondition", "passed", 0),
        ("fetch", "passed", 0),
        ("merge-proof", "passed", 0),
        ("fullclean", "passed", 0),
        ("handoff", "passed", 0),
    ]
    assert "worktree removal and branch purge are now allowed" in output
    assert "dev: nothing to remove" in output
    assert "worktree-purge feature" in output
    assert "git push origin --delete feature" in output
    assert "already gone" not in output
    assert linked.is_dir()
    assert _ref_exists(repo, "refs/heads/feature")
    assert _ref_tips(repo) == refs_before
    assert _remote_tips(remote) == remote_before
    events = _events(log_path)
    git_commands = _git_commands(events)
    assert "fetch" in git_commands
    assert "ls-remote" in git_commands
    assert "push" not in git_commands
    for argv in _git_calls(events):
        subcommand = _git_subcommand(argv)
        assert not (subcommand == "branch" and ("-d" in argv or "-D" in argv))
        assert not (subcommand == "worktree" and "remove" in argv)
    assert ("pwsh", "fullclean") in _tool_sequence(events)
    assert _git(repo, "rev-parse", "refs/heads/feature") == feature_tip
    assert _git(repo, "rev-parse", "refs/heads/main") == base


def test_worktree_close_reports_remote_branch_already_gone(tmp_path: Path) -> None:
    repo, remote, linked, _base, _remote_tip, _feature_tip = _setup_close(
        tmp_path, merged=True, remote_branch=False
    )
    env, log_path = _fake_env(tmp_path)
    refs_before = _ref_tips(repo)
    remote_before = _remote_tips(remote)

    result = _run_close(linked, env)
    output = result.stdout + result.stderr

    assert result.returncode == 0, output
    assert _stage_results(output, "worktree-close") == [
        ("precondition", "passed", 0),
        ("fetch", "passed", 0),
        ("merge-proof", "passed", 0),
        ("fullclean", "passed", 0),
        ("handoff", "passed", 0),
    ]
    assert "already gone; nothing to delete" in output
    assert "git push origin --delete" not in output
    assert linked.is_dir()
    assert _ref_exists(repo, "refs/heads/feature")
    assert _ref_tips(repo) == refs_before
    assert _remote_tips(remote) == remote_before
    assert "push" not in _git_commands(_events(log_path))


def test_worktree_close_failed_remote_query_exits_18_and_makes_no_absence_claim(
    tmp_path: Path,
) -> None:
    repo, remote, linked, base, _remote_tip, feature_tip = _setup_close(
        tmp_path, merged=True, remote_branch=True
    )
    env, log_path = _fake_env(
        tmp_path,
        extra_env={
            "FAKE_PWSH_FULLCLEAN_REAL": "1",
            "FAKE_GIT_LS_REMOTE_EXIT": "128",
        },
    )
    refs_before = _ref_tips(repo)
    remote_before = _remote_tips(remote)

    result = _run_close(linked, env)
    output = result.stdout + result.stderr

    assert result.returncode == 18, output
    assert _stage_results(output, "worktree-close") == [
        ("precondition", "passed", 0),
        ("fetch", "passed", 0),
        ("merge-proof", "passed", 0),
        ("fullclean", "passed", 0),
        ("handoff", "failed", 18),
    ]
    assert "already gone" not in output
    assert "worktree-close stage=handoff result=passed exit=0" not in output
    assert "worktree removal and branch purge are now allowed" not in output
    assert "git push origin --delete" not in output
    assert "worktree-purge" not in output
    assert "The remote-branch state is undetermined" in output
    assert "exited 128" in output
    assert "The remote branch was not deleted" in output
    assert "performed no remote write" in output
    assert "removed no worktree" in output
    assert "purged no branch" in output
    assert "git ls-remote --heads origin feature" in output
    assert linked.is_dir()
    assert _ref_exists(repo, "refs/heads/feature")
    assert _ref_tips(repo) == refs_before
    assert _remote_tips(remote) == remote_before
    events = _events(log_path)
    git_commands = _git_commands(events)
    assert "fetch" in git_commands
    assert "ls-remote" in git_commands
    assert "push" not in git_commands
    for argv in _git_calls(events):
        subcommand = _git_subcommand(argv)
        assert not (subcommand == "branch" and ("-d" in argv or "-D" in argv))
        assert not (subcommand == "worktree" and "remove" in argv)
    assert _git(repo, "rev-parse", "refs/heads/feature") == feature_tip
    assert _git(repo, "rev-parse", "refs/heads/main") == base


def test_worktree_close_requires_linked_worktree(tmp_path: Path) -> None:
    repo, _remote, _linked, _base, _remote_tip, _feature_tip = _setup_close(
        tmp_path, merged=True
    )
    env, log_path = _fake_env(tmp_path)

    result = _run_close(repo, env)
    output = result.stdout + result.stderr

    assert result.returncode == 1, output
    assert _stage_results(output, "worktree-close") == [("precondition", "failed", 1)]
    assert "requires a linked Git worktree" in output
    events = _events(log_path)
    assert _tool_sequence(events) == []
    assert "fetch" not in _git_commands(events)


def test_worktree_close_refuses_dirty_linked_worktree(tmp_path: Path) -> None:
    _repo, _remote, linked, _base, _remote_tip, _feature_tip = _setup_close(
        tmp_path, merged=True, dirty=True
    )
    env, log_path = _fake_env(tmp_path)

    result = _run_close(linked, env)
    output = result.stdout + result.stderr

    assert result.returncode == 1, output
    assert _stage_results(output, "worktree-close") == [("precondition", "failed", 1)]
    assert "Commit or discard the worktree changes" in output
    events = _events(log_path)
    assert _tool_sequence(events) == []
    assert "fetch" not in _git_commands(events)


def test_worktree_close_refuses_detached_source_branch(tmp_path: Path) -> None:
    _repo, _remote, linked, _base, _remote_tip, _feature_tip = _setup_close(
        tmp_path, merged=True
    )
    _git(linked, "checkout", "-q", "--detach")
    env, log_path = _fake_env(tmp_path)

    result = _run_close(linked, env)
    output = result.stdout + result.stderr

    assert result.returncode == 1, output
    assert _stage_results(output, "worktree-close") == [("precondition", "failed", 1)]
    assert "Attach a source branch" in output
    assert "fetch" not in _git_commands(_events(log_path))


def test_worktree_close_refuses_unresolvable_remote_default_head(
    tmp_path: Path,
) -> None:
    repo, _remote, linked, _base, _remote_tip, _feature_tip = _setup_close(
        tmp_path, merged=True
    )
    _git(repo, "symbolic-ref", "-d", "refs/remotes/origin/HEAD")
    env, log_path = _fake_env(tmp_path)

    result = _run_close(linked, env)
    output = result.stdout + result.stderr

    assert result.returncode == 1, output
    assert _stage_results(output, "worktree-close") == [("precondition", "failed", 1)]
    assert "refs/remotes/origin/HEAD" in output
    assert "git remote set-head origin --auto" in output
    assert "fetch" not in _git_commands(_events(log_path))


def test_worktree_close_fetch_failure_exits_16(tmp_path: Path) -> None:
    repo, remote, linked, _base, _remote_tip, _feature_tip = _setup_close(
        tmp_path, merged=True
    )
    _git(repo, "remote", "set-url", "origin", str(tmp_path / "missing-origin.git"))
    env, log_path = _fake_env(tmp_path)
    refs_before = _ref_tips(repo)
    remote_before = _remote_tips(remote)

    result = _run_close(linked, env)
    output = result.stdout + result.stderr

    assert result.returncode == 16, output
    assert _stage_results(output, "worktree-close") == [
        ("precondition", "passed", 0),
        ("fetch", "failed", 16),
    ]
    assert "Could not fetch 'origin'" in output
    assert "Nothing else ran" in output
    events = _events(log_path)
    assert _tool_sequence(events) == []
    assert "fetch" in _git_commands(events)
    assert _ref_tips(repo) == refs_before
    assert _remote_tips(remote) == remote_before
    assert linked.is_dir()


def test_worktree_close_not_merged_exits_17_and_preserves_environment(
    tmp_path: Path,
) -> None:
    repo, remote, linked, _base, _remote_tip, _feature_tip = _setup_close(
        tmp_path, merged=False
    )
    env, log_path = _fake_env(tmp_path)
    refs_before = _ref_tips(repo)
    remote_before = _remote_tips(remote)

    result = _run_close(linked, env)
    output = result.stdout + result.stderr

    assert result.returncode == 17, output
    assert _stage_results(output, "worktree-close") == [
        ("precondition", "passed", 0),
        ("fetch", "passed", 0),
        ("merge-proof", "failed", 17),
    ]
    assert "not contained in the fetched remote default branch" in output
    assert "nothing was cleaned, removed or deleted" in output
    assert "--allow-unmerged" in output
    assert _tool_sequence(_events(log_path)) == []
    assert linked.is_dir()
    assert _ref_exists(repo, "refs/heads/feature")
    assert _ref_tips(repo) == refs_before
    assert _remote_tips(remote) == remote_before


def test_worktree_close_ancestry_error_exits_17_and_preserves_environment(
    tmp_path: Path,
) -> None:
    repo, remote, linked, _base, _remote_tip, _feature_tip = _setup_close(
        tmp_path, merged=True
    )
    env, log_path = _fake_env(tmp_path, extra_env={"FAKE_GIT_ANCESTRY_EXIT": "2"})
    refs_before = _ref_tips(repo)
    remote_before = _remote_tips(remote)

    result = _run_close(linked, env)
    output = result.stdout + result.stderr

    assert result.returncode == 17, output
    assert _stage_results(output, "worktree-close") == [
        ("precondition", "passed", 0),
        ("fetch", "passed", 0),
        ("merge-proof", "failed", 17),
    ]
    assert "Could not verify whether the source tip is contained" in output
    assert "nothing was cleaned, removed or deleted" in output
    assert _tool_sequence(_events(log_path)) == []
    assert linked.is_dir()
    assert _ref_exists(repo, "refs/heads/feature")
    assert _ref_tips(repo) == refs_before
    assert _remote_tips(remote) == remote_before


def test_worktree_close_fullclean_failure_exits_15_with_retry_rule(
    tmp_path: Path,
) -> None:
    repo, remote, linked, _base, _remote_tip, _feature_tip = _setup_close(
        tmp_path, merged=True
    )
    env, log_path = _fake_env(tmp_path, extra_env={"FAKE_PWSH_FULLCLEAN_EXIT": "1"})
    refs_before = _ref_tips(repo)
    remote_before = _remote_tips(remote)

    result = _run_close(linked, env)
    output = result.stdout + result.stderr

    assert result.returncode == 15, output
    assert _stage_results(output, "worktree-close") == [
        ("precondition", "passed", 0),
        ("fetch", "passed", 0),
        ("merge-proof", "passed", 0),
        ("fullclean", "failed", 15),
    ]
    assert "Retry" in output
    assert "once, then stop" in output
    assert ("pwsh", "fullclean") in _tool_sequence(_events(log_path))
    assert linked.is_dir()
    assert _ref_exists(repo, "refs/heads/feature")
    assert _ref_tips(repo) == refs_before
    assert _remote_tips(remote) == remote_before


def test_help_documents_both_paths_worktree_close_and_exit_codes() -> None:
    result = _run_real(_REPO_ROOT, "help")
    output = result.stdout + result.stderr

    assert result.returncode == 0, output
    assert "Pull-request path" in output
    assert "Local-target path" in output
    assert "worktree-close" in output
    assert "16 fetch, 17 merge-proof" in output
    assert "refs/mkobi/ready/*" in output
    assert ".ai/tmp/worktree-readiness-evidence/" in output
    assert "refs/remotes/origin/HEAD" in output
    assert "fast-forward, record evidence, clean stacks" not in output
    assert "fast-forward of the default branch" not in output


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
