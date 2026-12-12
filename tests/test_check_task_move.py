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

import hashlib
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
_GRAPH = _TOOLS / "planning_graph.py"
_VALIDATION_REPORT = ".ai/tasks/validation/408-report.md"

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


def _closure(
    state: str = "done",
    evidence: list[str] | None = None,
    closed_by: str = "implementor",
) -> dict[str, object]:
    """Return one closure block shaped like ``planning_state.ClosureRecord``."""
    return {
        "closure": {
            "state": state,
            "closed_by": closed_by,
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


def _batch_text(
    *,
    task_id: str = "389",
    executor: str = "tech-lead",
    criteria: tuple[str, ...] = ("The integrated behaviour is proven.",),
) -> str:
    """Return one ``type: batch`` parent whose acceptance criteria are positional."""
    lines = [
        f"id: '{task_id}'",
        'title: "Batch parent"',
        "type: batch",
        "status: pending",
        "priority: high",
        "roadmap_milestone: PWF-01",
        f"executor: {executor}",
        "depends_on: []",
        "source_findings: []",
        "",
        "acceptance_criteria:",
    ]
    lines.extend(f'  - "{criterion}"' for criterion in criteria)
    lines.extend(["", "tests_to_run:", '  - "pytest"'])
    return "\n".join(lines) + "\n"


def _batch_closure(
    evidence: list[str],
    *,
    closed_by: str = "validator",
    state: str = "done",
) -> dict[str, object]:
    """Return one batch parent closure block with an independent acceptor."""
    return _closure(state=state, evidence=evidence, closed_by=closed_by)


def _mapped_evidence(
    count: int,
    *,
    report: str = _VALIDATION_REPORT,
) -> list[str]:
    """Return one ``AC<n>:`` evidence entry per acceptance criterion."""
    return [
        f"AC{index}: {report} at {'a' * 40} proves criterion {index}"
        for index in range(1, count + 1)
    ]


def _member_text(
    member_id: str,
    *,
    batch_parent: str = "389",
    status: str = "done",
    task_type: str = "implementation",
    executor: str = "implementor",
    verifies: tuple[str, ...] = (),
    research_verdict: str | None = None,
    source_findings: tuple[str, ...] = (),
    residual_ids: tuple[str, ...] = (),
    milestone: str = "PWF-01",
    objective: str | None = None,
) -> str:
    """Return one batch member document with only the fields a case needs."""
    lines = [
        f"id: '{member_id}'",
        'title: "Batch member"',
        f"type: {task_type}",
        f"status: {status}",
        "priority: high",
        f"roadmap_milestone: {milestone}",
        f"batch_parent: '{batch_parent}'",
        f"executor: {executor}",
    ]
    if objective is not None:
        lines.append(f"objective: {objective}")
    if verifies:
        lines.append('verifies: ["' + '", "'.join(verifies) + '"]')
    if research_verdict is not None:
        lines.append(f"research_verdict: {research_verdict}")
    if source_findings:
        lines.append('source_findings: ["' + '", "'.join(source_findings) + '"]')
    if residual_ids:
        lines.append("residual_items:")
        for identifier in residual_ids:
            lines.append(f"  - id: '{identifier}'")
            lines.append("    disposition: implemented")
    return "\n".join(lines) + "\n"


def _write_valid_validation_report(repo: Path) -> None:
    """Write the one durable validation artefact a valid closure names."""
    _write(repo, _VALIDATION_REPORT, "# Validation report\n\nAccepted.\n")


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
    repo.mkdir(parents=True)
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
# The render pin the closing commit must move with the region (task 426)
# ---------------------------------------------------------------------------

_ROADMAP_DOCUMENT = "docs/ROADMAP.md"
_RENDER_PIN_SOURCE = "tests/test_roadmap_render.py"
_NO_PIN = "0" * 64


def _roadmap_document(*region: str) -> str:
    """Return a roadmap document carrying one marker-delimited region."""
    return "\n".join([
        "# Roadmap",
        "",
        "<!-- BEGIN:roadmap-tree -->",
        *region,
        "<!-- END:roadmap-tree -->",
        "",
        "## Hand prose",
        "",
    ])


def _pin_source(pin: str | None) -> str:
    """Return a render module carrying one ``LIVE_REGION_SHA256`` pin, or none."""
    if pin is None:
        return '"""A render module without a pin."""\n'
    return (
        '"""A render module with one pinned region."""\n'
        "\n"
        "LIVE_REGION_SHA256 = (\n"
        f'    "{pin}"\n'
        ")\n"
    )


def _region_digest(*region: str) -> str:
    """Return the digest the regression control pins for a marker-wrapped region."""
    body = "\n".join([
        "<!-- BEGIN:roadmap-tree -->",
        *region,
        "<!-- END:roadmap-tree -->",
    ])
    return hashlib.sha256(body.encode("utf-8")).hexdigest()


def _pin_repository(repo: Path, *, region: tuple[str, ...], pin: str | None) -> None:
    """Write the roadmap document and the render module the move will read."""
    _write(repo, _ROADMAP_DOCUMENT, _roadmap_document(*region))
    _write(repo, _RENDER_PIN_SOURCE, _pin_source(pin))


def test_a_stale_render_pin_refuses_the_move(tmp_path: Path) -> None:
    """A region that differs from its pin is refused with both digests named."""
    repo = _repository(tmp_path)
    region = ("flowchart TD", "    t_389[stale]")
    _pin_repository(repo, region=region, pin=_NO_PIN)
    original = _base_text()

    result, *_ = _move(repo, original, _closed(original, _closure()))

    assert result.returncode == 1
    assert "RENDER-PIN-STALE" in result.stderr
    assert _region_digest(*region) in result.stderr
    assert _NO_PIN in result.stderr
    assert "render" in result.stderr


def test_a_region_rendered_and_re_pinned_in_the_closing_commit_verifies(
    tmp_path: Path,
) -> None:
    """The render and the re-pin land in the move commit, so the pin matches there."""
    repo = _repository(tmp_path)
    region = ("flowchart TD", "    t_389[current]")
    _pin_repository(repo, region=region, pin=_NO_PIN)
    original = _base_text()
    _write(repo, _TASK_RELATIVE, original)
    snapshot = _run(repo, "snapshot", _TASK_RELATIVE)
    assert snapshot.returncode == 0, snapshot.stderr
    record, protected = _digests(snapshot.stdout)
    _commit(repo, "snapshot")
    # The closing commit regenerates the region and re-pins it in one write.
    _pin_repository(repo, region=region, pin=_region_digest(*region))
    _write(repo, _done_relative(_TASK_RELATIVE), _closed(original, _closure()))
    (repo / _TASK_RELATIVE).unlink()
    commit = _commit(repo, "move")

    result = _run(
        repo,
        "verify",
        _TASK_RELATIVE,
        record,
        protected,
        commit,
        "--milestone",
        "PWF-01",
    )

    assert result.returncode == 0, result.stderr
    assert "Verified task move" in result.stderr


def test_a_region_that_already_matches_the_pin_verifies(tmp_path: Path) -> None:
    """A closure whose region already equals the pin is unaffected by the guard."""
    repo = _repository(tmp_path)
    region = ("flowchart TD", "    t_389[current]")
    _pin_repository(repo, region=region, pin=_region_digest(*region))
    original = _base_text()

    result, *_ = _move(repo, original, _closed(original, _closure()))

    assert result.returncode == 0, result.stderr


def test_the_render_guard_is_inert_without_the_pin_constant(tmp_path: Path) -> None:
    """A render module with no ``LIVE_REGION_SHA256`` leaves the guard inert."""
    repo = _repository(tmp_path)
    _pin_repository(repo, region=("flowchart TD", "    t_389[current]"), pin=None)
    original = _base_text()

    result, *_ = _move(repo, original, _closed(original, _closure()))

    assert result.returncode == 0, result.stderr


def test_the_render_guard_is_inert_without_the_document(tmp_path: Path) -> None:
    """A repository with no ``docs/ROADMAP.md`` leaves the guard inert."""
    repo = _repository(tmp_path)
    _write(repo, _RENDER_PIN_SOURCE, _pin_source(_NO_PIN))
    original = _base_text()

    result, *_ = _move(repo, original, _closed(original, _closure()))

    assert result.returncode == 0, result.stderr


def test_the_guard_uses_the_renderers_markers_and_the_controls_pin(
    planning_state_module: types.ModuleType,
    planning_graph_module: types.ModuleType,
    roadmap_module: types.ModuleType,
) -> None:
    """The guard's markers, document and digest are the renderer's and the control's."""
    helper = _load("check_task_move_direct", _SCRIPT)
    planning_render = _load("planning_render", _TOOLS / "planning_render.py")
    control = _load(
        "test_roadmap_render_peer",
        _REPO_ROOT / "tests" / "test_roadmap_render.py",
    )
    document = (_REPO_ROOT / _ROADMAP_DOCUMENT).read_text(encoding="utf-8")
    lines, _newline, _trailing = roadmap_module.read_document(
        _REPO_ROOT / _ROADMAP_DOCUMENT
    )
    region = roadmap_module.region_between(
        lines, planning_render.BEGIN_MARKER, planning_render.END_MARKER
    )
    assert region is not None
    body = "\n".join(lines[region.start : region.stop])

    assert helper.ROADMAP_TREE_BEGIN == planning_render.BEGIN_MARKER
    assert helper.ROADMAP_TREE_END == planning_render.END_MARKER
    assert helper.ROADMAP_DOCUMENT == control.ROADMAP_DOC
    assert helper.region_digest(document) == hashlib.sha256(
        body.encode("utf-8")
    ).hexdigest()
    pinned = getattr(control, helper.RENDER_PIN_NAME)
    assert helper.region_digest(document) == pinned
    control_source = (_REPO_ROOT / _RENDER_PIN_SOURCE).read_text(encoding="utf-8")
    assert helper.live_region_pin(control_source) == pinned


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
# Batch parent closure is an integrated acceptance
# ---------------------------------------------------------------------------


def _batch_move(
    repo: Path,
    *,
    criteria: tuple[str, ...] = ("The integrated behaviour is proven.",),
    evidence: list[str] | None = None,
    closed_by: str = "validator",
    executor: str = "tech-lead",
) -> tuple[subprocess.CompletedProcess[str], Path]:
    """Move one batch parent whose closure block is the accepted evidence."""
    original = _batch_text(executor=executor, criteria=criteria)
    if evidence is None:
        evidence = _mapped_evidence(len(criteria))
    done = _closed(original, _batch_closure(evidence, closed_by=closed_by))
    result, done_path, _record, _protected, _commit = _move(repo, original, done)
    return result, done_path


def test_a_valid_batch_parent_closes_with_integrated_acceptance(tmp_path: Path) -> None:
    """Terminal members, mapped criteria, a validator and a durable report pass."""
    repo = _repository(tmp_path)
    _write_valid_validation_report(repo)
    _write(repo, ".ai/tasks/done/500-member_DONE.yaml", _member_text("500"))
    _write(repo, ".ai/tasks/done/501-member_DONE.yaml", _member_text("501"))

    result, _done_path = _batch_move(
        repo,
        criteria=("Criterion one.", "Criterion two."),
        evidence=_mapped_evidence(2),
    )

    assert result.returncode == 0, result.stderr


def test_an_open_member_refuses_the_parent_and_names_it(tmp_path: Path) -> None:
    """Refusal one: a member in ``todo/`` is open whatever its status reads."""
    repo = _repository(tmp_path)
    _write_valid_validation_report(repo)
    _write(
        repo,
        ".ai/tasks/todo/500-member.yaml",
        _member_text("500", status="pending"),
    )

    result, _done_path = _batch_move(repo)

    assert result.returncode == 1
    assert "BATCH-MEMBER-OPEN" in result.stderr
    assert "'500'" in result.stderr


@pytest.mark.parametrize(
    ("criteria", "evidence", "tokens"),
    [
        (
            ("Criterion one.", "Criterion two."),
            _mapped_evidence(1),
            ("AC2", "Criterion two."),
        ),
        (
            ("Criterion one.", "Criterion two."),
            [*_mapped_evidence(2), _mapped_evidence(1)[0]],
            ("AC1", "mapped 2 times"),
        ),
        (
            ("Only criterion.",),
            [*_mapped_evidence(1), f"AC2: {_VALIDATION_REPORT} at rev"],
            ("AC2", "outside"),
        ),
    ],
)
def test_an_unmapped_acceptance_criterion_refuses_the_parent(
    tmp_path: Path,
    criteria: tuple[str, ...],
    evidence: list[str],
    tokens: tuple[str, ...],
) -> None:
    """Refusal two: a missing, duplicated or out-of-range index is refused."""
    repo = _repository(tmp_path)
    _write_valid_validation_report(repo)
    _write(repo, ".ai/tasks/done/500-member_DONE.yaml", _member_text("500"))

    result, _done_path = _batch_move(
        repo, criteria=criteria, evidence=evidence
    )

    assert result.returncode == 1
    assert "BATCH-CRITERION-UNMAPPED" in result.stderr
    for token in tokens:
        assert token in result.stderr


@pytest.mark.parametrize(
    ("closed_by", "executor", "token"),
    [
        ("tech-lead", "tech-lead", "'tech-lead'"),
        ("implementor", "tech-lead", "acceptance role"),
    ],
)
def test_a_self_acceptance_refuses_the_parent(
    tmp_path: Path,
    closed_by: str,
    executor: str,
    token: str,
) -> None:
    """Refusal three: the acceptor is independent of the executor by construction."""
    repo = _repository(tmp_path)
    _write_valid_validation_report(repo)
    _write(repo, ".ai/tasks/done/500-member_DONE.yaml", _member_text("500"))

    result, _done_path = _batch_move(
        repo, closed_by=closed_by, executor=executor
    )

    assert result.returncode == 1
    assert "BATCH-SELF-ACCEPTANCE" in result.stderr
    assert token in result.stderr


@pytest.mark.parametrize(
    "report",
    [".ai/tmp/408-report.md", ".ai/tasks/validation/absent.md"],
)
def test_a_missing_durable_validation_report_refuses_the_parent(
    tmp_path: Path,
    report: str,
) -> None:
    """Refusal four: a tmp lane report or an absent path is never the artefact."""
    repo = _repository(tmp_path)
    _write(repo, ".ai/tasks/done/500-member_DONE.yaml", _member_text("500"))

    result, _done_path = _batch_move(
        repo, evidence=[f"AC1: {report} at rev proves it"]
    )

    assert result.returncode == 1
    assert "BATCH-VALIDATION-ARTEFACT-MISSING" in result.stderr


def test_a_research_member_without_a_verdict_refuses_the_parent(
    tmp_path: Path,
) -> None:
    """Refusal five: a closed research member carries its verdict and residuals."""
    repo = _repository(tmp_path)
    _write_valid_validation_report(repo)
    _write(
        repo,
        ".ai/tasks/done/500-member_DONE.yaml",
        _member_text("500", task_type="research", source_findings=("F-1",)),
    )

    result, _done_path = _batch_move(repo)

    assert result.returncode == 1
    assert "BATCH-MEMBER-UNDISPOSED" in result.stderr
    assert "'500'" in result.stderr


def test_a_verification_member_of_the_same_executor_refuses_the_parent(
    tmp_path: Path,
) -> None:
    """Refusal six: ``verifies`` cannot point from an executor to itself."""
    repo = _repository(tmp_path)
    _write_valid_validation_report(repo)
    _write(
        repo,
        ".ai/tasks/done/500-member_DONE.yaml",
        _member_text("500", executor="lane-a", verifies=("501",)),
    )
    _write(
        repo,
        ".ai/tasks/done/501-member_DONE.yaml",
        _member_text("501", executor="lane-a"),
    )

    result, _done_path = _batch_move(repo)

    assert result.returncode == 1
    assert "BATCH-VERIFIER-NOT-INDEPENDENT" in result.stderr
    assert "'500'" in result.stderr and "'501'" in result.stderr


def test_a_cancelled_member_needs_an_owner_amendment(tmp_path: Path) -> None:
    """Refusal seven: cancellation narrows scope only with its authorisation."""
    repo = _repository(tmp_path)
    _write_valid_validation_report(repo)
    _write(
        repo,
        ".ai/tasks/done/500-member_DONE.yaml",
        _member_text("500", status="cancelled"),
    )

    refused, _done_path = _batch_move(repo)

    assert refused.returncode == 1
    assert "BATCH-CANCELLED-UNAMENDED" in refused.stderr
    assert "'500'" in refused.stderr

    amended_repo = _repository(tmp_path / "amended")
    _write_valid_validation_report(amended_repo)
    _write(
        amended_repo,
        ".ai/tasks/done/500-member_DONE.yaml",
        _member_text("500", status="cancelled"),
    )
    accepted, _done_path = _batch_move(
        amended_repo,
        evidence=[
            *_mapped_evidence(1),
            "AMENDMENT: .ai/tasks/validation/408-amendment.md",
        ],
    )

    assert accepted.returncode == 0, accepted.stderr


def test_a_reopened_member_is_reported_by_check(
    tmp_path: Path,
    planning_state_module: types.ModuleType,
    planning_graph_module: types.ModuleType,
    roadmap_module: types.ModuleType,
) -> None:
    """Refusal eight: a settled done parent with an open member is closure-state."""
    repo = _repository(tmp_path)
    _write_valid_validation_report(repo)
    parent = {
        "id": "408",
        "title": "Batch parent",
        "type": "batch",
        "status": "done",
        "priority": "high",
        "roadmap_milestone": "M1",
        "objective": "OBJ-001",
        "executor": "tech-lead",
        "acceptance_criteria": ["Criterion one."],
        "closure": {
            "state": "done",
            "closed_by": "validator",
            "closed_at": "2026-12-12",
            "revision": "a" * 40,
            "evidence": _mapped_evidence(1),
        },
    }
    _write(
        repo,
        ".ai/tasks/done/408-batch_DONE.yaml",
        yaml.safe_dump(parent, sort_keys=False),
    )
    _write(
        repo,
        ".ai/tasks/todo/500-member.yaml",
        _member_text(
            "500",
            batch_parent="408",
            status="pending",
            milestone="M1",
            objective="OBJ-001",
        ),
    )
    corpus = planning_state_module.load_corpus(repo)
    graph = planning_graph_module.build_graph(corpus)
    findings: list[object] = []

    roadmap_module._check_batch_closure_state(repo, graph, findings)

    assert len(findings) == 1
    assert findings[0].check == "closure-state"
    assert "BATCH-MEMBER-REOPENED" in findings[0].detail
    assert "'500'" in findings[0].detail


def test_a_non_batch_closure_keeps_its_existing_findings() -> None:
    """A compatibility check: a non-batch record returns exactly its old list."""
    helper = _load("check_task_move_direct", _SCRIPT)
    record = {
        "id": "389",
        "type": "implementation",
        **_closure(),
    }

    assert helper.closure_findings(record, {}) == []

    research = {
        "id": "390",
        "type": "research",
        **_closure(evidence=["the report"]),
    }
    assert helper.closure_findings(research, {}) == [
        "MISSING-VERDICT: research task has research_verdict None"
    ]


# ---------------------------------------------------------------------------
# roadmap.py check reads the closure state
# ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def planning_state_module() -> types.ModuleType:
    """Return the canonical planning model."""
    return _load("planning_state", _STATE)


@pytest.fixture(scope="module")
def planning_graph_module(
    planning_state_module: types.ModuleType,
) -> types.ModuleType:
    """Return the derived graph the batch state invariant reads."""
    return _load("planning_graph", _GRAPH)


@pytest.fixture(scope="module")
def roadmap_module(
    planning_state_module: types.ModuleType,
    planning_graph_module: types.ModuleType,
) -> types.ModuleType:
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
