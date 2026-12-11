"""Contract tests for the state-bearing task move helper.

``.agents/skills/implement-multiple-tasks/scripts/check_task_move.py`` previously
had no tests and compared the whole file digest, so a closure that changed
``status`` or added a ``closure`` block was indistinguishable from tampering.
These tests pin the two-digest contract:

* the five lifecycle fields may change and nothing else;
* a change to a protected field fails naming the field and both values;
* a destination collision, a wrong destination directory, a non-terminal status,
  an open prerequisite and a milestone disagreement are each refused;
* a research or audit closure needs a verdict and one disposition per source
  finding, with ``no-change`` distinguished from a ``no-go`` cancellation and a
  ``go-with-changes`` adjustment attributed before an open dependent may rely on
  it;
* a second identical verify is a no-op and a failed verify changes no byte.

Every test builds a miniature Git repository under ``tmp_path`` and drives the
shipping script through ``subprocess`` with the host Python and ``git``; no
application module is imported, so the suite runs on a host without
``libmagic``.  The ``roadmap.py check`` cases load the real module and assert
the ``closure-state`` class and its promotion owner.
"""

from __future__ import annotations

import importlib.util
import re
import shutil
import subprocess
import sys
import types
from pathlib import Path

import pytest
import yaml

_REPO_ROOT = Path(__file__).resolve().parents[1]
_SCRIPT = (
    _REPO_ROOT
    / ".agents"
    / "skills"
    / "implement-multiple-tasks"
    / "scripts"
    / "check_task_move.py"
)
_TOOLS = _REPO_ROOT / ".ai" / "tools"
_ROADMAP = _TOOLS / "roadmap.py"
_STATE = _TOOLS / "planning_state.py"

_TASK_RELATIVE = ".ai/tasks/todo/389-test-task.yaml"
_DIGEST = re.compile(r"^[0-9a-f]{64}$")

pytestmark = pytest.mark.skipif(
    shutil.which("git") is None,
    reason="git is required to exercise the task-move helper",
)


# ---------------------------------------------------------------------------
# Fixture builders
# ---------------------------------------------------------------------------


def _load(name: str, path: Path) -> types.ModuleType:
    """Load one tracked module, registering it before ``exec_module``."""
    if name in sys.modules:
        return sys.modules[name]
    if str(_TOOLS) not in sys.path:
        sys.path.insert(0, str(_TOOLS))
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _base_text(
    *,
    task_id: str = "389",
    task_type: str = "implementation",
    depends_on: str = "[]",
    source_findings: str = '["F-1"]',
) -> str:
    """Return one task record whose protected fields are all present."""
    return (
        f"id: '{task_id}'\n"
        'title: "Test task"\n'
        f"type: {task_type}\n"
        "status: pending\n"
        "priority: high\n"
        "roadmap_milestone: PWF-01\n"
        f"depends_on: {depends_on}\n"
        f"source_findings: {source_findings}\n"
        "\n"
        "description: >-\n"
        "  A task description.\n"
        "\n"
        "files:\n"
        "  - path: some/file.py\n"
        "    targets:\n"
        "      - type: function\n"
        "        name: run\n"
        "\n"
        "acceptance_criteria:\n"
        '  - "The behaviour is proven."\n'
        "\n"
        "acceptance_evidence:\n"
        '  - "The test output."\n'
        "\n"
        "tests_to_run:\n"
        '  - "pytest"\n'
        "\n"
        "out_of_scope:\n"
        '  - "Something else."\n'
    )


def _closure(state: str = "done", evidence: list[str] | None = None) -> dict[str, object]:
    """Return one closure block shaped like ``planning_state.ClosureRecord``."""
    return {
        "closure": {
            "state": state,
            "closed_by": "implementor",
            "closed_at": "2026-12-12",
            "revision": "a" * 40,
            "evidence": list(evidence if evidence is not None else ["the test output"]),
        }
    }


def _residual(identifier: str, disposition: str, **extra: object) -> dict[str, object]:
    """Return one residual item shaped like ``ResidualItemRecord``."""
    item: dict[str, object] = {"id": identifier, "disposition": disposition}
    item.update(extra)
    return item


def _closed(text: str, lifecycle: dict[str, object] | None, *, status: str = "done") -> str:
    """Return the record text with its status and lifecycle fields closed."""
    done_text = text.replace("status: pending", f"status: {status}", 1)
    if lifecycle:
        done_text = (
            done_text.rstrip("\n")
            + "\n\n"
            + yaml.safe_dump(lifecycle, sort_keys=False)
        )
    return done_text


def _done_relative(relative: str) -> str:
    """Return the terminal destination of one todo path."""
    path = Path(relative)
    return (
        path.parent.with_name("done") / f"{path.stem}_DONE{path.suffix}"
    ).as_posix()


def _write(repo: Path, relative: str, text: str) -> Path:
    """Write ``text`` at ``relative`` under ``repo`` and return the path."""
    path = repo / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def _git(repo: Path, *args: str) -> str:
    """Run git in ``repo`` and return its stdout, failing loudly."""
    completed = subprocess.run(  # noqa: S603 - fixed argv built by this module
        ["git", *args],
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


def _repository(tmp_path: Path) -> Path:
    """Create one empty Git repository with a local identity."""
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "config", "user.name", "Move Test")
    _git(repo, "config", "user.email", "move@example.com")
    return repo


def _run(repo: Path, *args: str) -> subprocess.CompletedProcess[str]:
    """Run the shipping script in ``repo``."""
    return subprocess.run(  # noqa: S603 - fixed argv built by this module
        [sys.executable, str(_SCRIPT), *args],
        capture_output=True,
        text=True,
        timeout=120,
        cwd=repo,
    )


def _digests(stdout: str) -> tuple[str, str]:
    """Return the record and protected digests from snapshot output."""
    record = protected = None
    for line in stdout.splitlines():
        if line.startswith("record "):
            record = line[len("record ") :].strip()
        elif line.startswith("protected "):
            protected = line[len("protected ") :].strip()
    assert record is not None and protected is not None, stdout
    assert _DIGEST.match(record), record
    assert _DIGEST.match(protected), protected
    return record, protected


def _move(
    repo: Path,
    original_text: str,
    done_text: str,
    *,
    milestone: str | None = "PWF-01",
    destination: str | None = None,
) -> tuple[subprocess.CompletedProcess[str], Path, str, str, str]:
    """Snapshot, move and verify one task; return the verify result and data."""
    original = _write(repo, _TASK_RELATIVE, original_text)
    snapshot = _run(repo, "snapshot", _TASK_RELATIVE)
    assert snapshot.returncode == 0, snapshot.stderr
    record, protected = _digests(snapshot.stdout)
    _commit(repo, "snapshot")
    done_relative = _done_relative(_TASK_RELATIVE)
    done_path = _write(repo, done_relative, done_text)
    original.unlink()
    commit = _commit(repo, "move")
    args = ["--milestone", milestone] if milestone is not None else []
    if destination is not None:
        args.extend(["--destination", destination])
    result = _run(
        repo, "verify", _TASK_RELATIVE, record, protected, commit, *args
    )
    return result, done_path, record, protected, commit


# ---------------------------------------------------------------------------
# The two-digest boundary
# ---------------------------------------------------------------------------


def test_snapshot_reports_both_digests(tmp_path: Path) -> None:
    """snapshot records the whole-file digest and the protected digest."""
    repo = _repository(tmp_path)
    _write(repo, _TASK_RELATIVE, _base_text())

    result = _run(repo, "snapshot", _TASK_RELATIVE)

    assert result.returncode == 0, result.stderr
    record, protected = _digests(result.stdout)
    assert record != protected


def test_lifecycle_only_closure_verifies(tmp_path: Path) -> None:
    """A closure that changes only the five lifecycle fields verifies."""
    repo = _repository(tmp_path)
    original = _base_text()
    done = _closed(original, _closure())

    result, _done_path, _record, _protected, _commit = _move(repo, original, done)

    assert result.returncode == 0, result.stderr
    assert "Verified task move" in result.stderr


@pytest.mark.parametrize(
    ("before", "after", "field", "old_token", "new_token"),
    [
        (
            "The behaviour is proven.",
            "The behaviour is merely asserted.",
            "acceptance_criteria",
            "The behaviour is proven.",
            "merely asserted",
        ),
        ("name: run", "name: other", "files", "run", "other"),
        ("depends_on: []", 'depends_on: ["901"]', "depends_on", "from []", "'901'"),
        ("Something else.", "Nothing else.", "out_of_scope", "Something else.", "Nothing else."),
        (
            "roadmap_milestone: PWF-01",
            "roadmap_milestone: PWF-02",
            "roadmap_milestone",
            "PWF-01",
            "PWF-02",
        ),
    ],
)
def test_protected_field_tamper_is_refused(
    tmp_path: Path,
    before: str,
    after: str,
    field: str,
    old_token: str,
    new_token: str,
) -> None:
    """One tamper per protected class fails naming the field and both values."""
    repo = _repository(tmp_path)
    original = _base_text()
    tampered = original.replace(before, after, 1)
    assert tampered != original
    done = _closed(tampered, _closure())

    result, _done_path, _record, _protected, _commit = _move(repo, original, done)

    assert result.returncode == 1
    assert "PROTECTED-FIELD" in result.stderr
    assert f"field {field!r}" in result.stderr
    assert old_token in result.stderr
    assert new_token in result.stderr


def test_destination_collision_is_refused(tmp_path: Path) -> None:
    """snapshot refuses a task whose terminal destination already exists."""
    repo = _repository(tmp_path)
    _write(repo, _TASK_RELATIVE, _base_text())
    _write(repo, _done_relative(_TASK_RELATIVE), "id: '389'\n")

    result = _run(repo, "snapshot", _TASK_RELATIVE)

    assert result.returncode == 1
    assert "DESTINATION-COLLISION" in result.stderr
    assert "already exists" in result.stderr


def test_wrong_destination_directory_is_refused(tmp_path: Path) -> None:
    """A destination outside the terminal queue is refused with its path."""
    repo = _repository(tmp_path)
    original = _base_text()
    done = _closed(original, _closure())

    result, _done_path, _record, _protected, _commit = _move(
        repo,
        original,
        done,
        destination=".ai/tasks/archive/389-test-task_DONE.yaml",
    )

    assert result.returncode == 1
    assert "WRONG-DIRECTORY" in result.stderr
    assert "archive" in result.stderr


def test_non_terminal_status_is_refused_and_bytes_are_unchanged(
    tmp_path: Path,
) -> None:
    """An unprovable terminal state keeps its visible status and its bytes."""
    repo = _repository(tmp_path)
    original = _base_text()
    done = _closed(original, _closure(), status="pending")

    first, done_path, record, protected, commit = _move(repo, original, done)
    before = done_path.read_bytes()
    second = _run(
        repo,
        "verify",
        _TASK_RELATIVE,
        record,
        protected,
        commit,
        "--milestone",
        "PWF-01",
    )

    assert first.returncode == 1
    assert "NON-TERMINAL-STATUS" in first.stderr
    assert "pending" in first.stderr
    assert second.returncode == 1
    assert done_path.read_bytes() == before


def test_open_prerequisite_is_refused(tmp_path: Path) -> None:
    """A dependency that is not terminal blocks the closure."""
    repo = _repository(tmp_path)
    _write(
        repo,
        ".ai/tasks/todo/900-prerequisite.yaml",
        "id: '900'\ntitle: \"Open\"\ntype: implementation\nstatus: pending\n",
    )
    original = _base_text(depends_on='["900"]')
    done = _closed(original, _closure())

    result, _done_path, _record, _protected, _commit = _move(repo, original, done)

    assert result.returncode == 1
    assert "OPEN-PREREQUISITE" in result.stderr
    assert "'900'" in result.stderr


def test_milestone_disagreement_is_refused(tmp_path: Path) -> None:
    """The record's milestone must agree with the one the reviewer passed."""
    repo = _repository(tmp_path)
    original = _base_text()
    done = _closed(original, _closure())

    result, _done_path, _record, _protected, _commit = _move(
        repo, original, done, milestone="OTHER"
    )

    assert result.returncode == 1
    assert "MILESTONE-MISMATCH" in result.stderr
    assert "PWF-01" in result.stderr and "OTHER" in result.stderr


def test_done_located_prerequisite_is_finished_by_location(tmp_path: Path) -> None:
    """A legacy ``done/`` prerequisite with a non-terminal status is not open."""
    repo = _repository(tmp_path)
    _write(
        repo,
        ".ai/tasks/done/900-prerequisite_DONE.yaml",
        "id: '900'\ntitle: \"Legacy\"\ntype: implementation\nstatus: pending\n",
    )
    original = _base_text(depends_on='["900"]')
    done = _closed(original, _closure())

    result, _done_path, _record, _protected, _commit = _move(repo, original, done)

    assert result.returncode == 0, result.stderr


def test_cancelled_prerequisite_is_refused(tmp_path: Path) -> None:
    """A cancelled prerequisite never satisfies a dependent."""
    repo = _repository(tmp_path)
    _write(
        repo,
        ".ai/tasks/done/900-prerequisite_DONE.yaml",
        "id: '900'\ntitle: \"Cancelled\"\ntype: implementation\nstatus: cancelled\n",
    )
    original = _base_text(depends_on='["900"]')
    done = _closed(original, _closure())

    result, _done_path, _record, _protected, _commit = _move(repo, original, done)

    assert result.returncode == 1
    assert "OPEN-PREREQUISITE" in result.stderr
    assert "cancelled" in result.stderr


def test_second_identical_verify_is_a_noop(tmp_path: Path) -> None:
    """A repeated verify passes and changes no byte."""
    repo = _repository(tmp_path)
    original = _base_text()
    done = _closed(original, _closure())

    first, done_path, record, protected, commit = _move(repo, original, done)
    before = done_path.read_bytes()
    second = _run(
        repo,
        "verify",
        _TASK_RELATIVE,
        record,
        protected,
        commit,
        "--milestone",
        "PWF-01",
    )

    assert first.returncode == 0, first.stderr
    assert second.returncode == 0, second.stderr
    assert done_path.read_bytes() == before


# ---------------------------------------------------------------------------
# Research and audit closure completeness
# ---------------------------------------------------------------------------


def test_research_closure_without_verdict_is_refused(tmp_path: Path) -> None:
    """A research closure records a verdict or it is refused."""
    repo = _repository(tmp_path)
    original = _base_text(task_type="research")
    done = _closed(original, _closure())

    result, _done_path, _record, _protected, _commit = _move(repo, original, done)

    assert result.returncode == 1
    assert "MISSING-VERDICT" in result.stderr
    assert "research_verdict" in result.stderr


def test_five_of_six_dispositions_refuses_the_omitted_finding(tmp_path: Path) -> None:
    """Five dispositions of six source findings refuse and name the sixth."""
    repo = _repository(tmp_path)
    six = ["F1", "F2", "F3", "F4", "F5", "F6"]
    original = _base_text(task_type="research", source_findings=str(six).replace("'", '"'))
    lifecycle = {
        **_closure(),
        "research_verdict": "go",
        "residual_items": [
            _residual(identifier, "implemented by 390") for identifier in six[:5]
        ],
    }
    done = _closed(original, lifecycle)

    result, _done_path, _record, _protected, _commit = _move(repo, original, done)

    assert result.returncode == 1
    assert "UNDISPOSED-FINDING" in result.stderr
    assert "'F6'" in result.stderr


def test_research_closure_with_all_dispositions_verifies(tmp_path: Path) -> None:
    """A complete research closure verifies."""
    repo = _repository(tmp_path)
    original = _base_text(task_type="research")
    lifecycle = {
        **_closure(),
        "research_verdict": "go",
        "residual_items": [_residual("F-1", "implemented by 390")],
    }
    done = _closed(original, lifecycle)

    result, _done_path, _record, _protected, _commit = _move(repo, original, done)

    assert result.returncode == 0, result.stderr


def test_no_change_disposition_is_not_a_no_go_cancellation(tmp_path: Path) -> None:
    """A no-change residual closes done; it is not a cancelled no-go."""
    repo = _repository(tmp_path)
    original = _base_text(task_type="research")
    lifecycle = {
        **_closure(),
        "research_verdict": "go",
        "residual_items": [_residual("F-1", "no-change")],
    }
    done = _closed(original, lifecycle)

    result, _done_path, _record, _protected, _commit = _move(repo, original, done)

    assert result.returncode == 0, result.stderr
    assert "NO-GO-NOT-CANCELLED" not in result.stderr


def test_owner_decision_disposition_requires_an_owner(tmp_path: Path) -> None:
    """An owner-decision disposition is a third state and needs its owner."""
    repo = _repository(tmp_path)
    original = _base_text(task_type="research")
    lifecycle = {
        **_closure(),
        "research_verdict": "go",
        "residual_items": [_residual("F-1", "owner-decision")],
    }
    done = _closed(original, lifecycle)

    result, _done_path, _record, _protected, _commit = _move(repo, original, done)

    assert result.returncode == 1
    assert "OWNER-DECISION-WITHOUT-OWNER" in result.stderr


def test_owner_decision_disposition_with_owner_verifies(tmp_path: Path) -> None:
    """A named owner distinguishes owner-decision from no-change."""
    repo = _repository(tmp_path)
    original = _base_text(task_type="research")
    lifecycle = {
        **_closure(),
        "research_verdict": "go",
        "residual_items": [
            _residual("F-1", "owner-decision", owner="maintainer")
        ],
    }
    done = _closed(original, lifecycle)

    result, _done_path, _record, _protected, _commit = _move(repo, original, done)

    assert result.returncode == 0, result.stderr


def test_no_go_is_recorded_as_a_cancellation(tmp_path: Path) -> None:
    """A no-go verdict must be a cancelled closure with reason and verdict."""
    repo = _repository(tmp_path)
    original = _base_text(task_type="research")
    done_text = _closed(
        original,
        {
            **_closure(
                state="cancelled",
                evidence=[
                    "reason: the approach was rejected",
                    "source verdict: no-go",
                ],
            ),
            "research_verdict": "no-go",
            "residual_items": [_residual("F-1", "approach rejected")],
        },
    )

    result, _done_path, _record, _protected, _commit = _move(repo, original, done_text)

    assert result.returncode == 0, result.stderr


def test_no_go_recorded_as_done_is_refused(tmp_path: Path) -> None:
    """A no-go verdict cannot close as done."""
    repo = _repository(tmp_path)
    original = _base_text(task_type="research")
    done_text = _closed(
        original,
        {
            **_closure(),
            "research_verdict": "no-go",
            "residual_items": [_residual("F-1", "approach rejected")],
        },
    )

    result, _done_path, _record, _protected, _commit = _move(repo, original, done_text)

    assert result.returncode == 1
    assert "NO-GO-NOT-CANCELLED" in result.stderr


def test_cancelled_closure_without_reason_is_refused(tmp_path: Path) -> None:
    """A cancellation records its reason and its source verdict."""
    repo = _repository(tmp_path)
    original = _base_text(task_type="research")
    done_text = _closed(
        original,
        {
            **_closure(state="cancelled", evidence=[]),
            "research_verdict": "no-go",
            "residual_items": [_residual("F-1", "approach rejected")],
        },
    )

    result, _done_path, _record, _protected, _commit = _move(repo, original, done_text)

    assert result.returncode == 1
    assert "CANCELLED-WITHOUT-REASON" in result.stderr
    assert "CANCELLED-WITHOUT-SOURCE-VERDICT" in result.stderr


def test_go_with_changes_without_amendment_is_refused(tmp_path: Path) -> None:
    """A go-with-changes adjustment needs its attributed amendment."""
    repo = _repository(tmp_path)
    original = _base_text(task_type="research")
    done_text = _closed(
        original,
        {
            **_closure(),
            "research_verdict": "go-with-changes",
            "residual_items": [_residual("F-1", "implemented by 390")],
        },
    )

    result, _done_path, _record, _protected, _commit = _move(repo, original, done_text)

    assert result.returncode == 1
    assert "GO-WITH-CHANGES-UNAMENDED" in result.stderr


def test_go_with_changes_conflicting_dependent_needs_the_amendment(
    tmp_path: Path,
) -> None:
    """An open dependent must carry the amendment before it may rely on the verdict."""
    repo = _repository(tmp_path)
    dependent_text = (
        "id: '390'\n"
        'title: "Dependent"\n'
        "type: implementation\n"
        "status: pending\n"
        "priority: high\n"
        "roadmap_milestone: PWF-01\n"
        'depends_on: ["389"]\n'
    )
    dependent = _write(
        repo, ".ai/tasks/todo/390-dependent.yaml", dependent_text
    )
    original = _base_text(task_type="research")
    amendment = {
        "actor": "tech-lead",
        "date": "2026-12-12",
        "rationale": "The conflict is resolved by the amended criterion.",
        "field": "acceptance_criteria",
    }
    done_text = _closed(
        original,
        {
            **_closure(),
            "research_verdict": "go-with-changes",
            "residual_items": [_residual("F-1", "implemented by 390")],
            "amendments": [amendment],
        },
    )

    first, _done_path, record, protected, commit = _move(repo, original, done_text)
    assert first.returncode == 1
    assert "GO-WITH-CHANGES-UNAMENDED" in first.stderr
    assert "'390'" in first.stderr

    dependent.write_text(
        dependent_text
        + "amendments:\n"
        + "  - actor: tech-lead\n"
        + "    date: 2026-12-12\n"
        + "    rationale: The conflict is resolved by the amended criterion.\n"
        + "    field: acceptance_criteria\n",
        encoding="utf-8",
    )
    second = _run(
        repo,
        "verify",
        _TASK_RELATIVE,
        record,
        protected,
        commit,
        "--milestone",
        "PWF-01",
    )
    assert second.returncode == 0, second.stderr


# ---------------------------------------------------------------------------
# roadmap.py check reads the closure state
# ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def planning_state_module() -> types.ModuleType:
    """Return the canonical planning model."""
    return _load("planning_state", _STATE)


@pytest.fixture(scope="module")
def roadmap_module(planning_state_module: types.ModuleType) -> types.ModuleType:
    """Return the roadmap CLI module."""
    return _load("roadmap", _ROADMAP)


def _task_record(state_module: types.ModuleType, **overrides: object) -> object:
    """Return one validated terminal task record."""
    data: dict[str, object] = {
        "id": "001",
        "title": "x",
        "type": "implementation",
        "status": "done",
        "roadmap_milestone": "M1",
        "source_path": ".ai/tasks/done/001-x_DONE.yaml",
    }
    data.update(overrides)
    return state_module.TaskRecord.model_validate(data)


def _task_file(roadmap_module: types.ModuleType, *, status: str) -> object:
    """Return the TaskFile row the check reads by path."""
    return roadmap_module.TaskFile(
        path=".ai/tasks/done/001-x_DONE.yaml",
        queue="done",
        prefix="001",
        number=1,
        identifier="001",
        title="x",
        status=status,
        milestone="M1",
    )


def test_check_keeps_done_status_for_a_non_terminal_record(
    planning_state_module: types.ModuleType,
    roadmap_module: types.ModuleType,
) -> None:
    """The pre-existing done-status class still reports a non-terminal record."""
    findings: list[object] = []
    roadmap_module._check_done_statuses(
        [_task_file(roadmap_module, status="pending")],
        findings,
        [_task_record(planning_state_module, status="pending")],
    )

    assert len(findings) == 1
    assert findings[0].check == "done-status"
    assert findings[0].level == "WARN"
    assert "pending" in findings[0].detail


def test_check_reports_incomplete_closure_with_promotion_owner(
    planning_state_module: types.ModuleType,
    roadmap_module: types.ModuleType,
) -> None:
    """A terminal record without a closure block is a closure-state warning."""
    findings: list[object] = []
    roadmap_module._check_done_statuses(
        [_task_file(roadmap_module, status="done")],
        findings,
        [_task_record(planning_state_module, type="research", status="done")],
    )

    assert len(findings) == 1
    assert findings[0].check == "closure-state"
    assert findings[0].level == "WARN"
    assert "closure block" in findings[0].detail
    assert "research_verdict" in findings[0].detail
    assert roadmap_module.CLOSURE_PROMOTION_OWNER in findings[0].detail


def test_check_passes_a_complete_terminal_record(
    planning_state_module: types.ModuleType,
    roadmap_module: types.ModuleType,
) -> None:
    """A terminal record with its closure and verdict produces no finding."""
    findings: list[object] = []
    roadmap_module._check_done_statuses(
        [_task_file(roadmap_module, status="done")],
        findings,
        [
            _task_record(
                planning_state_module,
                type="research",
                status="done",
                closure={
                    "state": "done",
                    "closed_by": "implementer",
                    "closed_at": "2026-12-12",
                    "revision": "a" * 40,
                    "evidence": ["the test output"],
                },
                research_verdict="go",
                residual_items=[{"id": "F-1", "disposition": "implemented"}],
                source_findings=["F-1"],
            )
        ],
    )

    assert findings == []
