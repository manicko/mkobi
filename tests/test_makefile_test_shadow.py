r"""Contract tests for the advisory ``test-shadow`` changed-path runner.

``.\Makefile.ps1 test-shadow`` answers one question locally and offline: *given
the paths this branch changed against a base, which reviewed test selection
covers them, and with which runner?* It is **advisory**: it never changes the
default suite scope, and the complete gate (``test`` / ``test-all``) stays a
separate command that the plan only names.

These tests pin the plan contract, not the internals:

* the plan names the candidate, the merge base, the changed paths, the mapped
  selection, the runner per selection and the complete commands;
* a rename contributes **both** its old and its new path;
* an unknown path, a missing merge base and a cross-cutting change all produce
  a **non-success ``full-required``** verdict instead of a silent empty pass;
* a selection whose import graph reaches ``services/file_processing.py`` is
  routed to the container runner (the Windows host has no ``libmagic``);
* an empty changed-path set never reports success.

Execution is bound to the checkout (task 107):

* the plan records the candidate **commit** and the checkout ``HEAD`` resolved
  from the repository that holds ``Makefile.ps1``, even when the target is
  launched from another working directory;
* ``--plan`` may inspect any ref without a checkout match, and a ``--paths``
  plan labels its selection source as ``explicit``;
* an executing run refuses -- before any test command -- when the checkout
  ``HEAD`` is not the candidate commit, or when the checkout is dirty (staged,
  unstaged or untracked changes outside the ignore rules);
* the published host command is replayable in PowerShell and applies the same
  ``Env`` and ``Argv`` the runner executes.

Each test runs the shipping ``test-shadow`` target of ``Makefile.ps1`` under
``pwsh`` in a scratch copy of the script, with ``--base`` and ``--paths``
overrides so no repository history is touched. Real git repositories are used
only for the merge-base and rename facts, built in ``tmp_path``.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[1]
_MAKEFILE = _REPO_ROOT / "Makefile.ps1"

# Machine-readable plan records. The human-readable block above them is for an
# operator; these lines are the contract these tests assert against.
_LABEL = "shadow:label="
_JSON = "shadow:plan="

pytestmark = pytest.mark.skipif(
    shutil.which("pwsh") is None or shutil.which("git") is None,
    reason="pwsh and git are required to exercise the test-shadow runner",
)


def _scratch_makefile(directory: Path) -> Path:
    """Copy the shipping script into ``directory`` and return its path.

    The script resolves its own repository from ``$PSScriptRoot`` (the
    directory that holds it), so the copy must live in the checkout the plan is
    about. A copy placed outside a Git repository is the "not a checkout" case,
    which is exercised on purpose by the binding tests.
    """
    assert _MAKEFILE.is_file(), f"Makefile.ps1 not found at {_MAKEFILE}"
    target = directory / "Makefile.ps1"
    target.write_text(_MAKEFILE.read_text(encoding="utf-8"), encoding="utf-8")
    return target


def _run_shadow(
    tmp_path: Path,
    *args: str,
    cwd: Path,
) -> subprocess.CompletedProcess[str]:
    """Run ``test-shadow --plan <args>`` through a copy living in ``cwd``.

    ``cwd`` is the checkout under test: the script copy is written there, so
    ``$PSScriptRoot`` names the same repository the plan is resolved against.
    Plan-only by construction: a plan-only run never reaches the reviewed
    commands (which need the repository's own test tree, not the scratch one).
    """
    script = cwd / "Makefile.ps1"
    if not script.is_file():
        script = _scratch_makefile(cwd)
    return subprocess.run(  # noqa: S603 - fixed argv built by this module
        [
            "pwsh",
            "-NoLogo",
            "-NoProfile",
            "-NonInteractive",
            "-File",
            str(script),
            "test-shadow",
            "--plan",
            *args,
        ],
        capture_output=True,
        text=True,
        timeout=120,
        cwd=cwd,
    )


def _plan(result: subprocess.CompletedProcess[str]) -> dict[str, Any]:
    """Return the last machine-readable plan record the runner emitted."""
    for line in reversed(result.stdout.splitlines()):
        if line.startswith(_JSON):
            parsed: Any = json.loads(line[len(_JSON) :])
            assert isinstance(parsed, dict), line
            return parsed
    raise AssertionError(f"no plan record in output:\n{result.stdout}\n{result.stderr}")


def _selections(plan: dict[str, Any]) -> list[dict[str, Any]]:
    """Return the plan's selection records, asserting they are well-formed."""
    selections = plan["selections"]
    assert isinstance(selections, list), selections
    for selection in selections:
        assert isinstance(selection, dict), selection
    return selections


def _strings(plan: dict[str, Any], key: str) -> list[str]:
    """Return a list-valued plan field, asserting every item is a string."""
    value = plan[key]
    assert isinstance(value, list), value
    assert all(isinstance(item, str) for item in value), value
    return list(value)


def _labels(result: subprocess.CompletedProcess[str]) -> list[str]:
    """Return the advisory verdict labels the runner emitted, in order."""
    return [
        line[len(_LABEL) :]
        for line in result.stdout.splitlines()
        if line.startswith(_LABEL)
    ]


def _binding_labels(result: subprocess.CompletedProcess[str]) -> list[str]:
    """Return the checkout-binding labels, e.g. ``["refused"]`` on a refusal."""
    prefix = "shadow:binding="
    return [
        line[len(prefix) :]
        for line in result.stdout.splitlines()
        if line.startswith(prefix)
    ]


def _git(repo: Path, *args: str) -> str:
    """Run git in ``repo`` and return its stdout, failing loudly on error."""
    completed = subprocess.run(  # noqa: S603 - fixed argv built by this module
        [
            "git",
            "-c",
            "user.name=Shadow Test",
            "-c",
            "user.email=shadow@example.com",
            *args,
        ],
        capture_output=True,
        text=True,
        timeout=60,
        cwd=repo,
    )
    assert completed.returncode == 0, completed.stdout + completed.stderr
    return completed.stdout


def _commit(repo: Path, message: str) -> str:
    """Stage everything and return the new commit's full hash."""
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", message)
    return _git(repo, "rev-parse", "HEAD").strip()


@pytest.fixture
def divergent_repo(tmp_path: Path) -> tuple[Path, str, str]:
    """A repository whose feature branch diverges from ``main``.

    The returned triple is ``(repo, base_commit, candidate_commit)``. The
    feature branch changes only ``README.md``, which is outside the reviewed
    map, so each test states its changed-path story explicitly: an override,
    or a rename, without depending on what the fixture itself changed.
    """
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    (repo / "tests").mkdir()
    # Large enough that a later ``git mv`` is detected as a rename rather than a
    # delete plus an add.
    (repo / "tests" / "test_validators.py").write_text(
        "".join(f"# line {number}\n" for number in range(40)), encoding="utf-8"
    )
    (repo / "README.md").write_text("base\n", encoding="utf-8")
    base = _commit(repo, "base")

    _git(repo, "checkout", "-q", "-b", "feature")
    (repo / "README.md").write_text("feature\n", encoding="utf-8")
    return repo, base, _commit(repo, "feature")


def test_plan_names_base_paths_selection_runner_and_commands(
    tmp_path: Path, divergent_repo: tuple[Path, str, str]
) -> None:
    """A known changed path produces a complete, actionable plan."""
    repo, base, candidate = divergent_repo

    result = _run_shadow(
        tmp_path,
        "--base",
        "main",
        "--candidate",
        candidate,
        "--paths",
        "tests/test_validators.py",
        cwd=repo,
    )

    plan = _plan(result)
    assert result.returncode == 0, result.stdout + result.stderr
    assert plan["verdict"] == "scoped"
    assert plan["base_ref"] == "main"
    assert plan["merge_base"] == base
    assert plan["candidate"] == candidate
    assert plan["changed_paths"] == ["tests/test_validators.py"]
    assert plan["unmapped_paths"] == []
    assert plan["escalation_reasons"] == []

    selections = plan["selections"]
    assert isinstance(selections, list) and len(selections) == 1
    selection = selections[0]
    assert selection["name"] == "host-unit"
    assert selection["runner"] == "host"
    assert selection["paths"] == ["tests/test_validators.py"]

    command = selection["command"]
    # The command is directly runnable and scoped to the selection's covered
    # files; the candidate and merge base are recorded as fields above, and the
    # selection's `paths` list is exactly what the command passes to pytest.
    assert "uv run --no-sync pytest" in command
    assert "tests/test_validators.py" in command
    for path in selection["paths"]:
        assert path in command

    # The complete gate is named and stays separate; nothing executes it.
    gate = plan["complete_gate"]
    assert ".\\Makefile.ps1 test" in gate
    assert ".\\Makefile.ps1 test-all" in gate

    # Advisory-only wording: hosted adoption is explicitly not evidenced.
    assert plan["advisory"] is True
    assert "not yet evidenced" in plan["evidence_status"]


def test_rename_contributes_both_paths_and_maps_them(
    tmp_path: Path, divergent_repo: tuple[Path, str, str]
) -> None:
    """A rename yields both its old and its new path, and both are mapped.

    The fixture's base already carries a large module, so ``git mv`` on the
    feature branch is a pure rename: git reports ``R100 old new``, and both
    sides must reach the plan. A modify-then-rename pair is a different shape
    (``M new`` plus an untracked new file) and is covered by the add/delete
    path: the deleted path is gone and the added path is unmapped, which is
    exactly why a scoped plan must not assume a rename was detected.
    """
    repo, base, candidate = divergent_repo
    _git(repo, "checkout", "-q", "-B", "rename", base)
    _git(repo, "mv", "tests/test_validators.py", "tests/test_pydantic_models.py")
    candidate = _commit(repo, "rename")

    result = _run_shadow(
        tmp_path,
        "--base",
        "main",
        "--candidate",
        candidate,
        cwd=repo,
    )

    plan = _plan(result)
    assert result.returncode == 0, result.stdout + result.stderr
    assert plan["merge_base"] == base
    changed = plan["changed_paths"]
    # README.md is the fixture's own feature change; both sides of the rename
    # must also be present.
    assert "tests/test_validators.py" in changed
    assert "tests/test_pydantic_models.py" in changed
    assert plan["verdict"] == "scoped"
    assert plan["unmapped_paths"] == []

    mapped = {
        path for selection in _selections(plan) for path in _strings(selection, "paths")
    }
    assert {"tests/test_validators.py", "tests/test_pydantic_models.py"} <= mapped


def test_unknown_path_produces_full_required(
    tmp_path: Path, divergent_repo: tuple[Path, str, str]
) -> None:
    """An unmapped path is an unresolved scope, never a silent empty pass."""
    repo, _base, candidate = divergent_repo

    result = _run_shadow(
        tmp_path,
        "--base",
        "main",
        "--candidate",
        candidate,
        "--paths",
        "tests/test_totally_unknown.py",
        cwd=repo,
    )

    plan = _plan(result)
    assert result.returncode == 2, result.stdout + result.stderr
    assert "full-required" in _labels(result)
    assert plan["verdict"] == "full-required"
    assert plan["unmapped_paths"] == ["tests/test_totally_unknown.py"]
    assert any(
        "no reviewed selection" in reason for reason in plan["escalation_reasons"]
    )
    assert plan["selections"] == []


def test_missing_merge_base_produces_full_required(tmp_path: Path) -> None:
    """A base without a shared ancestor is its own unresolved-scope reason."""
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    (repo / "tests").mkdir()
    (repo / "tests" / "test_validators.py").write_text("# base\n", encoding="utf-8")
    _commit(repo, "base")

    result = _run_shadow(
        tmp_path,
        "--base",
        "no-such-base-ref",
        "--paths",
        "tests/test_validators.py",
        cwd=repo,
    )

    plan = _plan(result)
    assert result.returncode == 2, result.stdout + result.stderr
    assert "full-required" in _labels(result)
    assert plan["verdict"] == "full-required"
    assert plan["merge_base"] is None
    assert any("merge base" in reason for reason in plan["escalation_reasons"])
    assert plan["selections"] == []


@pytest.mark.parametrize(
    "changed_path",
    [
        "tests/conftest.py",
        "pyproject.toml",
        "Makefile.ps1",
        "docker/docker-compose.test.yml",
    ],
)
def test_cross_cutting_path_produces_full_required(
    tmp_path: Path, divergent_repo: tuple[Path, str, str], changed_path: str
) -> None:
    """A path that changes the harness, config or images escalates the whole gate."""
    repo, _base, candidate = divergent_repo

    result = _run_shadow(
        tmp_path,
        "--base",
        "main",
        "--candidate",
        candidate,
        "--paths",
        changed_path,
        cwd=repo,
    )

    plan = _plan(result)
    assert result.returncode == 2, result.stdout + result.stderr
    assert "full-required" in _labels(result)
    assert plan["verdict"] == "full-required"
    assert changed_path in plan["changed_paths"]
    assert any(changed_path in reason for reason in plan["escalation_reasons"])
    assert plan["selections"] == []


def test_selection_reaching_file_processing_routes_to_the_container(
    tmp_path: Path, divergent_repo: tuple[Path, str, str]
) -> None:
    """The libmagic split is honoured: an app-importing selection runs in Docker."""
    repo, _base, candidate = divergent_repo

    result = _run_shadow(
        tmp_path,
        "--base",
        "main",
        "--candidate",
        candidate,
        "--paths",
        "tests/test_health.py",
        cwd=repo,
    )

    plan = _plan(result)
    assert result.returncode == 0, result.stdout + result.stderr
    assert plan["verdict"] == "scoped"
    selections = plan["selections"]
    assert isinstance(selections, list) and len(selections) == 1
    selection = selections[0]
    assert selection["name"] == "backend-suite"
    assert selection["runner"] == "container"
    # The container command is the one-shot `test-select` runs: the same compose
    # invocation, so a selection routed here is runnable exactly as printed.
    assert "docker compose" in selection["command"]
    assert "-p mkobi-test" in selection["command"]
    assert "test-app" in selection["command"]
    assert "pytest" in selection["command"]
    assert "tests/test_health.py" in selection["command"]

    # The printed plan says which runner each selection uses.
    assert re.search(r"backend-suite .*container", result.stdout)
    assert "reaches mkobi.services.file_processing" in result.stdout


def test_empty_selection_never_reports_success(
    tmp_path: Path, divergent_repo: tuple[Path, str, str]
) -> None:
    """No changed paths and no resolvable scope is reported as full-required."""
    repo, _base, candidate = divergent_repo

    result = _run_shadow(
        tmp_path,
        "--base",
        "main",
        "--candidate",
        candidate,
        "--paths",
        "",
        cwd=repo,
    )

    plan = _plan(result)
    assert result.returncode == 2, result.stdout + result.stderr
    assert "full-required" in _labels(result)
    assert plan["verdict"] == "full-required"
    assert plan["changed_paths"] == []
    assert any("empty" in reason for reason in plan["escalation_reasons"])
    assert plan["selections"] == []


# ---------------------------------------------------------------------------
# Checkout binding and execution refusal (task 107)
# ---------------------------------------------------------------------------
#
# Every case below builds its own scratch checkout in ``tmp_path`` with the
# shipping script copied into it, so ``$PSScriptRoot`` is the checkout under
# test and nothing in this repository is read, written or executed.


def _runtime_tree(tmp_path: Path, name: str = "runtime") -> Path:
    """A checkout that carries the script plus a recording runner.

    The ``uv`` on ``PATH`` is a scratch recorder, not the real tool, so a test
    can prove that a selection did (or did not) reach a test command without
    running any test at all. The recorder appends its ``argv``, working
    directory and ``COVERAGE_FILE`` to ``invocations.log`` in the checkout, and
    exits with ``UV_RECORDER_EXIT`` when that variable is set.
    """
    tree = tmp_path / name
    (tree / "tests").mkdir(parents=True)
    (tree / "Makefile.ps1").write_text(
        _MAKEFILE.read_text(encoding="utf-8"), encoding="utf-8"
    )
    (tree / "tests" / "test_validators.py").write_text("# base\n", encoding="utf-8")
    (tree / "tests" / "test_time_utils.py").write_text("# base\n", encoding="utf-8")
    _write_recorder(tree)
    return tree


def _write_recorder(tree: Path) -> None:
    """Write the ``uv`` recorder used as the runner on ``PATH``."""
    recorder = tree / "bin"
    recorder.mkdir(exist_ok=True)
    script = recorder / "uv.cmd"
    script.write_text(
        "@echo off\r\n"
        "echo argv=%* >> invocations.log\r\n"
        "echo cwd=%CD% >> invocations.log\r\n"
        "echo coverage=%COVERAGE_FILE% >> invocations.log\r\n"
        "if defined UV_RECORDER_EXIT exit /b %UV_RECORDER_EXIT%\r\n"
        "exit /b 0\r\n",
        encoding="ascii",
    )


def _path_env(tree: Path) -> dict[str, str]:
    """Return the process environment with the recorder in front of ``PATH``."""
    env = dict(os.environ)
    env["PATH"] = str(tree / "bin") + os.pathsep + env.get("PATH", "")
    return env


def _run_in_tree(
    tree: Path,
    *args: str,
    cwd: Path | None = None,
    extra_env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    """Run the executing target of the checkout's own script copy."""
    env = _path_env(tree)
    if extra_env:
        env.update(extra_env)
    return subprocess.run(  # noqa: S603 - fixed argv built by this module
        [
            "pwsh",
            "-NoLogo",
            "-NoProfile",
            "-NonInteractive",
            "-File",
            str(tree / "Makefile.ps1"),
            "test-shadow",
            *args,
        ],
        capture_output=True,
        text=True,
        timeout=120,
        cwd=cwd if cwd is not None else tree,
        env=env,
    )


def _init_tree_git(tree: Path) -> str:
    """Create a single-commit history and return the commit hash."""
    _git(tree, "init", "-q", "-b", "main")
    return _commit(tree, "base")


def _invocations(tree: Path) -> list[str]:
    """Return the recorder log lines, trimmed, or an empty list when nothing ran.

    ``cmd``'s ``echo`` leaves a trailing space before the newline, so each line
    is right-trimmed; three consecutive calls follow from three recorder lines.
    """
    log = tree / "invocations.log"
    if not log.is_file():
        return []
    return [
        line.rstrip()
        for line in log.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def _recorder_saw(calls: list[str], selection: dict[str, Any]) -> bool:
    """Whether the recorder observed this selection's argv.

    ``cmd`` records ``%*`` as the arguments it received, without the command
    name, so the recorded line is the selection's ``argv`` minus its tool.
    """
    return "argv=" + " ".join(selection["argv"][1:]) in calls


def test_plan_records_the_candidate_commit_and_the_checkout_head(
    tmp_path: Path,
) -> None:
    """The plan names the commit it inspected, not merely the ref string.

    ``--plan`` resolves the candidate ref to a full commit and separately
    records the checkout ``HEAD`` that an executing run would use, so a plan
    against a foreign ref is visibly a cross-reference rather than an execution.
    """
    tree = _runtime_tree(tmp_path)
    base = _init_tree_git(tree)
    (tree / "tests" / "test_validators.py").write_text("# moved on\n", encoding="utf-8")
    candidate = _commit(tree, "change")

    result = _run_in_tree(
        tree,
        "--plan",
        "--base",
        "main",
        "--candidate",
        base,
        "--paths",
        "tests/test_validators.py",
    )

    plan = _plan(result)
    assert result.returncode == 0, result.stdout + result.stderr
    assert plan["candidate"] == base
    assert plan["candidate_commit"] == base
    assert plan["checkout_head"] == candidate
    # A cross-referenced plan is still allowed to print selections.
    assert plan["verdict"] == "scoped"
    assert plan["selection_source"] == "explicit"
    assert plan["paths_from"] == "explicit"
    assert _invocations(tree) == []


def test_plan_resolves_from_the_script_repository_from_a_foreign_cwd(
    tmp_path: Path,
) -> None:
    """Launching the target from elsewhere still plans against the script's repo.

    The launch directory is not a Git repository at all, so resolving history
    from the process working directory cannot produce a merge base. On top of
    that, the scratch repository contains a nested repository named ``bin``:
    a runner that resolves the checkout from the *repository* root would plan
    against that nested repository alone. Naming the scratch commit as the
    merge base and the scratch root as the checkout root is only possible when
    every Git call ran in the repository that holds the script.
    """
    tree = _runtime_tree(tmp_path)
    base = _init_tree_git(tree)
    _git(tree, "init", "-q", str(tree / "bin"))
    (tree / "bin" / "README.md").write_text("nested\n", encoding="utf-8")
    _commit(tree / "bin", "nested")
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()

    result = _run_in_tree(
        tree,
        "--plan",
        "--base",
        "main",
        "--paths",
        "tests/test_validators.py",
        cwd=elsewhere,
    )

    plan = _plan(result)
    assert result.returncode == 0, result.stdout + result.stderr
    assert plan["merge_base"] == base
    assert plan["checkout_head"] == base
    assert Path(plan["checkout_root"]).resolve() == tree.resolve()


def test_matching_clean_checkout_runs_the_selection_and_propagates_success(
    tmp_path: Path,
) -> None:
    """A clean checkout at the candidate commit runs the same Argv the plan shows."""
    tree = _runtime_tree(tmp_path)
    _init_tree_git(tree)

    result = _run_in_tree(tree, "--base", "main", "--paths", "tests/test_validators.py")

    plan = _plan(result)
    assert result.returncode == 0, result.stdout + result.stderr
    assert plan["checkout_binding"] == {}
    selection = _selections(plan)[0]
    calls = _invocations(tree)
    assert calls, result.stdout + result.stderr
    # The recorder saw exactly the Argv and Env the plan published.
    assert _recorder_saw(calls, selection)
    assert f"coverage={selection['env']['COVERAGE_FILE']}" in calls


def test_matching_clean_checkout_propagates_a_failing_selection(tmp_path: Path) -> None:
    """A matching, clean checkout runs the selection and keeps its failure code."""
    tree = _runtime_tree(tmp_path)
    _init_tree_git(tree)

    result = _run_in_tree(
        tree,
        "--base",
        "main",
        "--paths",
        "tests/test_validators.py",
        extra_env={"UV_RECORDER_EXIT": "5"},
    )

    assert result.returncode == 5, result.stdout + result.stderr
    assert "Selection 'host-unit' failed (exit 5)" in result.stdout
    assert _invocations(tree)


def test_mismatched_candidate_refuses_before_running_any_command(
    tmp_path: Path,
) -> None:
    """An executed selection may not run when the checkout is not the candidate."""
    tree = _runtime_tree(tmp_path)
    base = _init_tree_git(tree)
    (tree / "tests" / "test_validators.py").write_text("# moved on\n", encoding="utf-8")
    _commit(tree, "change")

    result = _run_in_tree(
        tree,
        "--base",
        "main",
        "--candidate",
        base,
        "--paths",
        "tests/test_validators.py",
    )

    plan = _plan(result)
    assert result.returncode == 3, result.stdout + result.stderr
    assert _binding_labels(result) == ["refused"]
    assert "refused" in result.stdout.lower()
    assert plan["candidate_commit"] == base
    assert plan["checkout_head"] != base
    refusal = plan["checkout_binding"]
    assert isinstance(refusal, dict)
    assert refusal["reason"] == "candidate-mismatch"
    # Critically, no test command was reached.
    assert _invocations(tree) == []


@pytest.mark.parametrize(
    ("name", "dirty"),
    [
        (
            "unstaged",
            lambda tree: (tree / "tests" / "test_validators.py").write_text(
                "# unstaged\n", encoding="utf-8"
            ),
        ),
        ("staged", lambda tree: _stage_change(tree)),
        (
            "untracked",
            lambda tree: (tree / "scratch-notes.txt").write_text(
                "notes\n", encoding="utf-8"
            ),
        ),
    ],
)
def test_dirty_checkout_refuses_before_running_any_command(
    tmp_path: Path, name: str, dirty: Any
) -> None:
    """Staged, unstaged and untracked changes each block an executing run."""
    tree = _runtime_tree(tmp_path)
    _init_tree_git(tree)
    dirty(tree)

    result = _run_in_tree(tree, "--base", "main", "--paths", "tests/test_validators.py")

    plan = _plan(result)
    assert result.returncode == 3, result.stdout + result.stderr
    assert _binding_labels(result) == ["refused"]
    refusal = plan["checkout_binding"]
    assert isinstance(refusal, dict)
    assert refusal["reason"] == "dirty-checkout"
    assert f"uncommitted changes ({name})" in result.stdout
    assert _invocations(tree) == []


def _stage_change(tree: Path) -> None:
    """Stage a tracked-file modification and leave it uncommitted."""
    (tree / "tests" / "test_validators.py").write_text("# staged\n", encoding="utf-8")
    _git(tree, "add", "tests/test_validators.py")


def test_ignored_changes_do_not_block_execution(tmp_path: Path) -> None:
    """A change the ignore rules exclude is not a dirty checkout."""
    tree = _runtime_tree(tmp_path)
    _init_tree_git(tree)
    (tree / ".gitignore").write_text("artifacts/\n", encoding="utf-8")
    _commit(tree, "ignore artifacts")
    (tree / "artifacts").mkdir()
    (tree / "artifacts" / "report.txt").write_text("ignored\n", encoding="utf-8")

    result = _run_in_tree(tree, "--base", "main", "--paths", "tests/test_validators.py")

    plan = _plan(result)
    assert result.returncode == 0, result.stdout + result.stderr
    assert plan["checkout_binding"] == {}
    assert _invocations(tree)


def test_published_host_command_is_replayable_in_powershell(tmp_path: Path) -> None:
    """The plan's host ``Command`` runs verbatim and applies the same Env.

    The published line is replayed by a fresh ``pwsh`` in the checkout, with the
    same recording ``uv`` on ``PATH``: the replay must exit 0 and produce an
    invocation whose ``argv`` and ``COVERAGE_FILE`` equal the plan's ``Argv``
    and ``Env``. This fails against the former POSIX ``VAR=value cmd`` display.
    """
    tree = _runtime_tree(tmp_path)
    _init_tree_git(tree)

    plan_result = _run_in_tree(
        tree, "--plan", "--base", "main", "--paths", "tests/test_validators.py"
    )
    selection = _selections(_plan(plan_result))[0]
    command = selection["command"]
    assert "COVERAGE_FILE=" not in command.split(" ", 1)[0], command

    replay = subprocess.run(  # noqa: S603 - replaying the plan's own command
        ["pwsh", "-NoLogo", "-NoProfile", "-NonInteractive", "-Command", command],
        capture_output=True,
        text=True,
        timeout=120,
        cwd=tree,
        env=_path_env(tree),
    )

    assert replay.returncode == 0, replay.stdout + replay.stderr
    calls = _invocations(tree)
    assert _recorder_saw(calls, selection)
    assert f"coverage={selection['env']['COVERAGE_FILE']}" in calls


def test_paths_plan_is_labelled_explicit_and_advisory(tmp_path: Path) -> None:
    """``--paths`` names its selection source explicitly and never executes here."""
    tree = _runtime_tree(tmp_path)
    _init_tree_git(tree)

    result = _run_in_tree(
        tree, "--plan", "--base", "main", "--paths", "tests/test_validators.py"
    )

    plan = _plan(result)
    assert result.returncode == 0, result.stdout + result.stderr
    assert plan["paths_from"] == "explicit"
    assert plan["selection_source"] == "explicit"
    assert "explicit" in result.stdout


def test_rename_still_contributes_both_paths_under_the_binding(
    tmp_path: Path, divergent_repo: tuple[Path, str, str]
) -> None:
    """The checkout binding does not disturb rename detection in a plan."""
    repo, base, _candidate = divergent_repo
    _git(repo, "checkout", "-q", "-B", "rename", base)
    _git(repo, "mv", "tests/test_validators.py", "tests/test_pydantic_models.py")
    _commit(repo, "rename")

    result = _run_shadow(tmp_path, "--base", "main", "--candidate", "rename", cwd=repo)

    plan = _plan(result)
    assert result.returncode == 0, result.stdout + result.stderr
    changed = _strings(plan, "changed_paths")
    assert "tests/test_validators.py" in changed
    assert "tests/test_pydantic_models.py" in changed
    assert plan["verdict"] == "scoped"


def test_full_required_still_exits_two_under_the_binding(tmp_path: Path) -> None:
    """An unresolved scope keeps exit 2 and still runs nothing."""
    tree = _runtime_tree(tmp_path)
    _init_tree_git(tree)

    result = _run_in_tree(
        tree, "--base", "main", "--paths", "tests/test_totally_unknown.py"
    )

    plan = _plan(result)
    assert result.returncode == 2, result.stdout + result.stderr
    assert "full-required" in _labels(result)
    assert plan["verdict"] == "full-required"
    assert _invocations(tree) == []


def test_container_selection_matches_the_executed_one_shot(tmp_path: Path) -> None:
    """The container ``Command`` is the exact one-shot the runner would execute."""
    tree = _runtime_tree(tmp_path)
    _init_tree_git(tree)

    result = _run_in_tree(
        tree, "--plan", "--base", "main", "--paths", "tests/test_health.py"
    )

    selection = _selections(_plan(result))[0]
    assert selection["runner"] == "container"
    argv = selection["argv"]
    assert argv[0] == "docker"
    assert argv[1:3] == ["compose", "-p"]
    assert "test-app" in argv
    # The published line is the same invocation, so an operator can replay it.
    assert selection["command"].startswith("docker compose -p mkobi-test")
    assert selection["env"] == {}
