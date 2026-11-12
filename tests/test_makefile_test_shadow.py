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

Each test runs the shipping ``test-shadow`` target of ``Makefile.ps1`` under
``pwsh`` in a scratch copy of the script, with ``--base`` and ``--paths``
overrides so no repository history is touched. Real git repositories are used
only for the merge-base and rename facts, built in ``tmp_path``.
"""

from __future__ import annotations

import json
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


def _scratch_makefile(tmp_path: Path) -> Path:
    """Copy the shipping script to a scratch directory and return its path.

    The copy keeps ``$PSScriptRoot`` inside ``tmp_path``, so the runner's own
    path conventions resolve there; the overrides keep it away from the real
    repository history.
    """
    assert _MAKEFILE.is_file(), f"Makefile.ps1 not found at {_MAKEFILE}"
    target = tmp_path / "Makefile.ps1"
    target.write_text(_MAKEFILE.read_text(encoding="utf-8"), encoding="utf-8")
    return target


def _run_shadow(
    tmp_path: Path,
    *args: str,
    cwd: Path,
) -> subprocess.CompletedProcess[str]:
    """Run ``test-shadow --plan <args>`` through the scratch script copy.

    Plan-only by construction: the contract is the plan, and a plan-only run
    never reaches the reviewed commands (which need the repository's own test
    tree, not the scratch repository the test builds).
    """
    script = _scratch_makefile(tmp_path)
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


def _git(repo: Path, *args: str) -> str:
    """Run git in ``repo`` and return its stdout, failing loudly on error."""
    completed = subprocess.run(  # noqa: S603 - fixed argv built by this module
        ["git", "-c", "user.name=Shadow Test", "-c", "user.email=shadow@example.com", *args],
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
        path
        for selection in _selections(plan)
        for path in _strings(selection, "paths")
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
    assert any("no reviewed selection" in reason for reason in plan["escalation_reasons"])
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
