"""Contract tests for the live planning migration and its rollback.

The module under test is ``.ai/tools/planning_migrate.py`` and the CLI it backs,
``roadmap.py migrate``. Every case is a miniature planning repository under
``tmp_path``, initialised as a real git repository so the classification is
proven against actual commit history rather than a mocked log. The loader rule of
``tests/test_planning_state.py`` applies: ``.ai/tools`` goes on ``sys.path`` and
every module is registered in ``sys.modules`` before ``exec_module``.

The negative cases are the deliverable: a pending record in ``done/`` whose own
commit says the criterion is unmet never becomes ``done``; a dry run leaves every
digest unchanged; a rerun plans no write; an interrupted apply is completed by
the next mutating command; and rollback restores the recorded bytes.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import subprocess
import sys
import types
from datetime import date
from pathlib import Path
from typing import Any

import pytest
import yaml

_REPO_ROOT = Path(__file__).resolve().parents[1]
_TOOLS = _REPO_ROOT / ".ai" / "tools"
STATE_PATH = _TOOLS / "planning_state.py"
GRAPH_PATH = _TOOLS / "planning_graph.py"
WRITE_PATH = _TOOLS / "planning_write.py"
MIGRATE_PATH = _TOOLS / "planning_migrate.py"

REGISTRY_PATH = ".ai/roadmap.yaml"
OBJECTIVES_PATH = ".ai/objectives.yaml"
ARCHIVE_PATH = "docs/roadmap/archive/2026.md"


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


@pytest.fixture(scope="module")
def planning_state() -> types.ModuleType:
    """Return the canonical planning model."""
    return _load("planning_state", STATE_PATH)


@pytest.fixture(scope="module")
def planning_graph(planning_state: types.ModuleType) -> types.ModuleType:
    """Return the shared graph the migration reads."""
    return _load("planning_graph", GRAPH_PATH)


@pytest.fixture(scope="module")
def planning_write(planning_state: types.ModuleType) -> types.ModuleType:
    """Return the one write protocol the migration applies through."""
    return _load("planning_write", WRITE_PATH)


@pytest.fixture(scope="module")
def planning_migrate(
    planning_state: types.ModuleType,
    planning_graph: types.ModuleType,
    planning_write: types.ModuleType,
) -> types.ModuleType:
    """Return the migration module under test."""
    return _load("planning_migrate", MIGRATE_PATH)


# ---------------------------------------------------------------------------
# Fixture repository
# ---------------------------------------------------------------------------


def _write(root: Path, relative: str, text: str) -> Path:
    """Write one fixture file, creating its parents."""
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def _git(root: Path, *argv: str) -> str:
    """Run one git command in ``root`` and return its stdout."""
    completed = subprocess.run(
        ["git", "-C", str(root), *argv],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    assert completed.returncode == 0, completed.stderr
    return completed.stdout.strip()


def _init_git(root: Path) -> None:
    """Initialise ``root`` as a git repository with one tracked base commit."""
    _write(root, ".gitignore", ".ai/tmp/\n")
    _git(root, "init", "-q")
    _git(root, "config", "user.email", "test@example.com")
    _git(root, "config", "user.name", "Test")
    _git(root, "config", "commit.gpgsign", "false")
    # Keep the bytes the test wrote identical to the bytes git stores, so a
    # restored revision can be compared by digest.
    _git(root, "config", "core.autocrlf", "false")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "base: fixture")


def _commit(root: Path, message: str) -> str:
    """Commit every change under ``root`` and return the new revision."""
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", message)
    return _git(root, "rev-parse", "HEAD")


def _add_task(root: Path, queue: str, name: str, fields: dict[str, Any]) -> Path:
    """Write one task record into the queue."""
    return _write(
        root,
        f".ai/tasks/{queue}/{name}.yaml",
        yaml.safe_dump(fields, sort_keys=False),
    )


def _milestone(**overrides: Any) -> dict[str, Any]:
    """Return one registry milestone."""
    record: dict[str, Any] = {
        "id": "M1",
        "track": "tr",
        "title": "Fixture milestone",
        "status": "in-progress",
        "owner": "tech-lead",
        "accepts_when": ["C1 holds"],
    }
    record.update(overrides)
    return record


def _objective(**overrides: Any) -> dict[str, Any]:
    """Return one active objective bound to the fixture milestone."""
    record: dict[str, Any] = {
        "id": "OBJ-001",
        "statement": "Fixture objective",
        "owner": "tech-lead",
        "milestone": "M1",
        "kind": "product",
        "scope": "The fixture scope.",
        "state": "active",
        "criteria": [
            {"id": "C1", "statement": "C1 holds", "mandatory": True},
        ],
        "sources": [
            {"source": ".ai/plan.md", "section": "1", "findings": ["F1"]},
        ],
    }
    record.update(overrides)
    return record


def _task(**overrides: Any) -> dict[str, Any]:
    """Return one task record with the fields the contract needs."""
    record: dict[str, Any] = {
        "id": "42",
        "title": "Fixture task",
        "type": "implementation",
        "status": "pending",
        "priority": "high",
        "roadmap_milestone": "M1",
    }
    record.update(overrides)
    return record


def _repository(
    tmp_path: Path,
    *,
    tasks: tuple[tuple[str, str, dict[str, Any]], ...] = (),
    objectives: tuple[dict[str, Any], ...] = (),
    archive: str | None = None,
) -> Path:
    """Return a miniature planning repository, not yet committed."""
    root = tmp_path / "repo"
    _write(
        root,
        REGISTRY_PATH,
        yaml.safe_dump(
            {
                "version": 1,
                "updated": date(2026, 12, 12),
                "tracks": {"tr": "docs/roadmap/r-m1.md"},
                "milestones": [_milestone()],
            },
            sort_keys=False,
        ),
    )
    _write(
        root,
        OBJECTIVES_PATH,
        yaml.safe_dump(
            {"version": 1, "objectives": list(objectives) or [_objective()]},
            sort_keys=False,
        ),
    )
    _write(root, "docs/00-overview/doc-review.md", "# Review\n")
    _write(
        root,
        ARCHIVE_PATH,
        archive
        or (
            "# Accepted milestones - 2026\n\n"
            "| ID | Milestone | Accepted | Evidence |\n"
            "| --- | --- | --- | --- |\n"
        ),
    )
    for queue, name, fields in tasks:
        _write(
            root,
            f".ai/tasks/{queue}/{name}.yaml",
            yaml.safe_dump(fields, sort_keys=False),
        )
    return root


def _patch(
    monkeypatch: pytest.MonkeyPatch,
    planning_migrate: types.ModuleType,
    *,
    milestones: dict[str, str] | None = None,
    secondary: dict[str, str] | None = None,
    retrofits: tuple[Any, ...] | None = None,
    orphans: tuple[Any, ...] | None = None,
) -> None:
    """Bind the migration to the fixture's small mapping."""
    if milestones is not None:
        monkeypatch.setattr(
            planning_migrate, "MILESTONE_OBJECTIVES", milestones, raising=True
        )
    monkeypatch.setattr(planning_migrate, "SECONDARY_MEMBERSHIP", secondary or {})
    if retrofits is not None:
        monkeypatch.setattr(planning_migrate, "RETROFITS", retrofits)
        monkeypatch.setattr(
            planning_migrate,
            "MAPPED_VERDICTS",
            {spec.identifier: spec.verdict for spec in retrofits},
        )
    if orphans is not None:
        monkeypatch.setattr(planning_migrate, "ORPHAN_REPORTS", orphans)
    monkeypatch.setattr(planning_migrate, "ZERO_OPEN_MILESTONES", ("M1",))


def _digests(root: Path) -> dict[str, str]:
    """Return the SHA-256 digest of every file under ``root``."""
    return {
        path.relative_to(root).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(root.rglob("*"))
        if path.is_file() and ".git" not in path.parts
    }


def _report_counts(*, fail: int = 0, warn: int = 0) -> dict[str, int]:
    """Return one check-count pair for the report writer."""
    return {"fail": fail, "warn": warn}


# ---------------------------------------------------------------------------
# Classification
# ---------------------------------------------------------------------------


def test_a_pending_record_with_an_unmet_criterion_stays_unverified(
    planning_migrate: types.ModuleType,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """A commit that moves the task back to the queue is a refusal, not proof."""
    root = _repository(tmp_path)
    _init_git(root)
    _add_task(root, "done", "42-fixture-task_DONE", _task())
    _commit(
        root,
        "docs(tasks): 42 moves back to todo because its criterion is unmet",
    )
    _patch(monkeypatch, planning_migrate, milestones={"M1": "OBJ-001"})

    plan = planning_migrate.plan_migration(root)

    assert [row.identifier for row in plan.unverified] == ["42"]
    assert "unmet criterion" in plan.unverified[0].reason
    assert plan.unverified[0].owner == "maintainer"
    assert all(
        "closure" not in action.kind
        for action in plan.actions
        if action.subject == "42"
    )
    written = {write.path: write for write in plan.writes}
    assert (
        b"status: done"
        not in written[".ai/tasks/done/42-fixture-task_DONE.yaml"].content
    )


def test_a_completed_record_becomes_done_with_its_commit_as_revision(
    planning_migrate: types.ModuleType,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """A naming commit that wrote the record proves the closure."""
    root = _repository(tmp_path)
    _init_git(root)
    _write(
        root,
        ".ai/tasks/done/42-fixture-task_DONE.yaml",
        yaml.safe_dump(_task(status="pending"), sort_keys=False),
    )
    sha = _commit(root, "feat: implement the fixture widget (42)")
    _patch(monkeypatch, planning_migrate, milestones={"M1": "OBJ-001"})

    plan = planning_migrate.plan_migration(root)
    written = {write.path: write for write in plan.writes}
    path = ".ai/tasks/done/42-fixture-task_DONE.yaml"
    assert path in written
    text = written[path].content.decode("utf-8")
    assert "status: done" in text
    assert f"revision: {sha}" in text
    assert "closed_by: implementor" in text
    assert plan.unverified == ()


def test_every_unverified_record_names_the_maintainer(
    planning_migrate: types.ModuleType,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """An unproven record is visible with its owner, never terminalised."""
    root = _repository(tmp_path)
    _init_git(root)
    _add_task(root, "done", "42-fixture-task_DONE", _task())
    _commit(root, "chore: add an unproven fixture record")
    _patch(monkeypatch, planning_migrate, milestones={"M1": "OBJ-001"})

    plan = planning_migrate.plan_migration(root)

    assert [row.identifier for row in plan.unverified] == ["42"]
    assert all(row.owner == "maintainer" for row in plan.unverified)
    written = {write.path: write for write in plan.writes}
    content = written[".ai/tasks/done/42-fixture-task_DONE.yaml"].content
    assert b"closure:" not in content
    assert b"status: pending" in content


# ---------------------------------------------------------------------------
# Retrofit, membership and orphans
# ---------------------------------------------------------------------------


def test_a_research_record_is_retrofitted_from_its_report(
    planning_migrate: types.ModuleType,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """The verdict and the enumerated dispositions come from the report."""
    report = (
        "# 77 - Fixture research\n\n"
        "## 2. Disposition table\n\n"
        "| # | Finding | Disposition | Owner |\n"
        "| --- | --- | --- | --- |\n"
        "| F1 | one | `implemented by 80` | 80 |\n"
        "| F2 | two | `explicit unknown` | 80 |\n"
    )
    root = _repository(tmp_path)
    _write(root, ".ai/research/77-fixture.md", report)
    _init_git(root)
    _add_task(
        root,
        "done",
        "77-fixture-research_DONE",
        _task(
            id="77",
            type="research",
            source_reference=".ai/research/77-fixture.md",
            source_findings=["F1"],
        ),
    )
    sha = _commit(root, "research: close the fixture question (77)")
    spec = planning_migrate.RetrofitSpec(
        identifier="77",
        report=".ai/research/77-fixture.md",
        section="2",
        verdict="go-with-changes",
        expected=2,
        tables=(
            planning_migrate.TableSpec(
                heading="## 2. Disposition table",
                id_pattern=r"^F\d$",
                disposition_index=2,
                owner_index=3,
            ),
        ),
    )
    _patch(monkeypatch, planning_migrate, milestones={"M1": "OBJ-001"})
    monkeypatch.setattr(planning_migrate, "RETROFITS", (spec,))
    monkeypatch.setattr(planning_migrate, "MAPPED_VERDICTS", {"77": "go-with-changes"})

    plan = planning_migrate.plan_migration(root)
    written = {write.path: write for write in plan.writes}
    text = written[".ai/tasks/done/77-fixture-research_DONE.yaml"].content.decode(
        "utf-8"
    )

    assert "research_verdict: go-with-changes" in text
    assert 'id: "F1"' in text
    assert 'disposition: "implemented by 80"' in text
    assert 'id: "F2"' in text
    assert 'disposition: "explicit unknown"' in text
    assert f"revision: {sha}" in text
    assert plan.mapping == ()


def test_two_reports_reusing_one_local_finding_id_do_not_collide(
    planning_migrate: types.ModuleType,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """The same local id in two records stays two dispositions."""
    for identifier in ("77", "78"):
        report = (
            f"# {identifier} - Fixture research\n\n"
            "## 2. Disposition table\n\n"
            "| # | Finding | Disposition | Owner |\n"
            "| --- | --- | --- | --- |\n"
            "| O3 | shared id | `carried by 80` | 80 |\n"
        )
        root = _repository(tmp_path / identifier)
        _write(root, f".ai/research/{identifier}-fixture.md", report)
        _init_git(root)
        _add_task(
            root,
            "done",
            f"{identifier}-fixture-research_DONE",
            _task(id=identifier, type="research"),
        )
        _commit(root, f"research: close fixture {identifier}")
        spec = planning_migrate.RetrofitSpec(
            identifier=identifier,
            report=f".ai/research/{identifier}-fixture.md",
            section="2",
            verdict="go",
            expected=1,
            tables=(
                planning_migrate.TableSpec(
                    heading="## 2. Disposition table",
                    id_pattern=r"^O\d$",
                    disposition_index=2,
                    owner_index=3,
                ),
            ),
        )
        _patch(monkeypatch, planning_migrate, milestones={"M1": "OBJ-001"})
        monkeypatch.setattr(planning_migrate, "RETROFITS", (spec,))
        monkeypatch.setattr(planning_migrate, "MAPPED_VERDICTS", {identifier: "go"})
        plan = planning_migrate.plan_migration(root)
        text = "".join(write.content.decode("utf-8") for write in plan.writes)
        assert text.count('id: "O3"') == 1
        assert "carried by 80" in text


def test_an_orphan_report_is_disposed_and_not_deleted(
    planning_migrate: types.ModuleType,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """An orphan report is a disposition row; the file survives."""
    root = _repository(tmp_path)
    _write(root, ".ai/research/90-orphan.md", "# Orphan\n")
    _init_git(root)
    row = planning_migrate.ReconcileRow(
        ".ai/research/90-orphan.md", "retained: fixture evidence", "maintainer"
    )
    _patch(
        monkeypatch,
        planning_migrate,
        milestones={"M1": "OBJ-001"},
        orphans=(row,),
    )

    plan = planning_migrate.plan_migration(root)
    planning_migrate.apply_migration(root, plan)

    assert [entry.subject for entry in plan.reconciliations["orphan-reports"]] == [
        ".ai/research/90-orphan.md"
    ]
    assert (root / ".ai/research/90-orphan.md").is_file()


def test_membership_writes_one_objective_and_leaves_obj001_alone(
    planning_migrate: types.ModuleType,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """A milestone-bearing task gains its objective; a declared one is untouched."""
    root = _repository(
        tmp_path,
        objectives=(_objective(), _objective(id="OBJ-002")),
        tasks=(
            ("todo", "42-fixture-task", _task()),
            ("todo", "43-declared", _task(id="43", objective="OBJ-002")),
            ("todo", "44-two", _task(id="44")),
        ),
    )
    _init_git(root)
    _patch(
        monkeypatch,
        planning_migrate,
        milestones={"M1": "OBJ-001"},
        secondary={"44": "OBJ-002"},
    )

    plan = planning_migrate.plan_migration(root)
    written = {write.path: write for write in plan.writes}

    assert (
        b"objective: OBJ-001" in written[".ai/tasks/todo/42-fixture-task.yaml"].content
    )
    assert (
        b"objective: [OBJ-001, OBJ-002]"
        in written[".ai/tasks/todo/44-two.yaml"].content
    )
    assert ".ai/tasks/todo/43-declared.yaml" not in written
    assert sorted(task for task, _ in plan.membership) == ["42", "44"]


def test_a_legacy_reference_shape_is_read_and_classified(
    planning_migrate: types.ModuleType,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """The legacy ``blocked_by`` union and an unquoted id do not stop the migration."""
    legacy = _task(
        id="42",
        depends_on=[30],
        blocked_by="41",
        source_findings="F-9",
    )
    root = _repository(tmp_path)
    _init_git(root)
    _add_task(root, "done", "42-legacy_DONE", legacy)
    sha = _commit(root, "feat: deliver the legacy fixture (42)")
    _patch(monkeypatch, planning_migrate, milestones={"M1": "OBJ-001"})

    plan = planning_migrate.plan_migration(root)
    written = {write.path: write for write in plan.writes}
    text = written[".ai/tasks/done/42-legacy_DONE.yaml"].content.decode("utf-8")

    assert f"revision: {sha}" in text
    assert plan.unverified == ()


# ---------------------------------------------------------------------------
# Dry run, rerun, interruption, rollback
# ---------------------------------------------------------------------------


def test_the_dry_run_writes_nothing(
    planning_migrate: types.ModuleType,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """The plan is computed without touching a tracked file."""
    root = _repository(tmp_path)
    _init_git(root)
    _write(
        root,
        ".ai/tasks/done/42-fixture-task_DONE.yaml",
        yaml.safe_dump(_task(), sort_keys=False),
    )
    _commit(root, "feat: deliver the fixture (42)")
    _patch(monkeypatch, planning_migrate, milestones={"M1": "OBJ-001"})
    before = _digests(root)

    plan = planning_migrate.plan_migration(root)
    rendered = planning_migrate.render_dry_run(plan, _report_counts())

    assert "Migration dry run" in rendered
    assert plan.writes
    assert _digests(root) == before


def test_a_rerun_is_byte_identical(
    planning_migrate: types.ModuleType,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """After the apply the plan is empty and the files do not move."""
    root = _repository(
        tmp_path,
        tasks=(("todo", "42-fixture-task", _task()),),
    )
    _init_git(root)
    _patch(monkeypatch, planning_migrate, milestones={"M1": "OBJ-001"})
    first = planning_migrate.plan_migration(root)
    assert first.writes
    planning_migrate.apply_migration(root, first)
    applied = _digests(root)

    second = planning_migrate.plan_migration(root)
    result = planning_migrate.apply_migration(root, second)

    assert second.writes == ()
    assert result.noop is True
    assert _digests(root) == applied


def test_an_interrupted_apply_is_completed_by_the_next_mutation(
    planning_migrate: types.ModuleType,
    planning_write: types.ModuleType,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """A half-applied transaction replays to the recorded result."""
    root = _repository(
        tmp_path,
        tasks=(
            ("todo", "42-fixture-task", _task()),
            ("todo", "43-second", _task(id="43")),
        ),
    )
    _init_git(root)
    _patch(monkeypatch, planning_migrate, milestones={"M1": "OBJ-001"})
    plan = planning_migrate.plan_migration(root)
    target = ".ai/tasks/todo/43-second.yaml"
    real = planning_write._replace
    calls: list[str] = []

    def interrupt(source: Path, destination: Path) -> None:
        calls.append(destination.name)
        if destination.name == "43-second.yaml" and len(calls) > 1:
            raise PermissionError("destination held by a reader")
        real(source, destination)

    monkeypatch.setattr(planning_write, "_replace", interrupt)
    with pytest.raises(planning_write.WriteConflict) as caught:
        planning_migrate.apply_migration(root, plan)
    assert caught.value.code == "apply-interrupted"

    monkeypatch.setattr(planning_write, "_replace", real)
    recovered = planning_write.recover_pending(root)
    assert len(recovered) == 1
    assert b"objective: OBJ-001" in (root / target).read_bytes()
    assert planning_migrate.plan_migration(root).writes == ()


def test_rollback_restores_the_recorded_bytes(
    planning_migrate: types.ModuleType,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """The report pins the before/after digests; rollback restores the before."""
    root = _repository(
        tmp_path,
        tasks=(("todo", "42-fixture-task", _task()),),
    )
    _init_git(root)
    _patch(monkeypatch, planning_migrate, milestones={"M1": "OBJ-001"})
    base = _git(root, "rev-parse", "HEAD")
    before = _digests(root)
    plan = planning_migrate.plan_migration(root)
    result = planning_migrate.apply_migration(root, plan)
    planning_migrate.write_report(
        root,
        plan,
        transaction=result.transaction,
        before=_report_counts(fail=0, warn=1),
        after=_report_counts(),
        after_classes={},
        findings=(),
        idempotent=True,
    )
    _commit(root, "migration: apply the fixture migration")
    migrated = _digests(root)
    assert migrated != before

    planning_migrate.rollback(root, base)

    restored = _digests(root)
    for relative, digest in before.items():
        assert restored[relative] == digest


def test_rollback_refuses_a_file_that_moved_since_the_migration(
    planning_migrate: types.ModuleType,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """A later edit is a conflict, not something rollback silently discards."""
    root = _repository(
        tmp_path,
        tasks=(("todo", "42-fixture-task", _task()),),
    )
    _init_git(root)
    _patch(monkeypatch, planning_migrate, milestones={"M1": "OBJ-001"})
    base = _git(root, "rev-parse", "HEAD")
    plan = planning_migrate.plan_migration(root)
    result = planning_migrate.apply_migration(root, plan)
    planning_migrate.write_report(
        root,
        plan,
        transaction=result.transaction,
        before=_report_counts(),
        after=_report_counts(),
        after_classes={},
        findings=(),
        idempotent=True,
    )
    _write(
        root,
        ".ai/tasks/todo/42-fixture-task.yaml",
        "id: '42'\ntitle: later\nstatus: pending\n",
    )

    with pytest.raises(planning_migrate.MigrationRefused) as caught:
        planning_migrate.rollback(root, base)
    assert "no longer holds the migrated bytes" in caught.value.detail


def test_the_receipts_reader_accepts_the_397_block_shape(
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A fenced block in the 397 shape parses with its triple and revision."""
    root = tmp_path / "repo"
    _write(
        root,
        ARCHIVE_PATH,
        "# Accepted milestones - 2026\n\n"
        "```yaml\n"
        "milestone: M1\n"
        "satisfied_at: abc1234\n"
        "tasks:\n"
        "  - id: '42'\n"
        "    outcome: done\n"
        "    replaced_by: null\n"
        "```\n",
    )
    findings: list[Any] = []

    ledger = planning_state.load_receipts(root, findings)

    assert [entry.id for entry in ledger.entries] == ["42"]
    assert ledger.entries[0].satisfied_at == "abc1234"
    assert ledger.entries[0].satisfies is True
    assert findings == []


def test_an_objective_that_names_an_unknown_milestone_refuses_the_migration(
    planning_migrate: types.ModuleType,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """The ledger is validated, never repaired: a bad backfill stops the run."""
    root = _repository(tmp_path)
    _init_git(root)
    _patch(monkeypatch, planning_migrate, milestones={"M9": "OBJ-001"})

    with pytest.raises(planning_migrate.MigrationRefused) as caught:
        planning_migrate.plan_migration(root)
    assert "M9 names OBJ-001" in caught.value.detail


def test_a_record_named_as_unverified_is_not_proven_by_the_naming_commit(
    planning_migrate: types.ModuleType,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """The migration's own report of an unproven record is not its closure.

    Without this rule the commit that lists the unproven set would become the
    evidence that proves every record in it, and a rerun would no longer be a
    no-op.
    """
    root = _repository(tmp_path)
    _init_git(root)
    path = _add_task(root, "done", "42-fixture-task_DONE", _task())
    _commit(root, "chore: add an unproven fixture record")
    path.write_text(
        path.read_text(encoding="utf-8") + "\n# reviewed\n", encoding="utf-8"
    )
    _commit(root, "docs: 42 stays unverified-legacy with owner maintainer")
    _patch(monkeypatch, planning_migrate, milestones={"M1": "OBJ-001"})

    plan = planning_migrate.plan_migration(root)

    assert [row.identifier for row in plan.unverified] == ["42"]
    assert all(
        write.path != ".ai/tasks/done/42-fixture-task_DONE.yaml"
        or b"closure:" not in write.content
        for write in plan.writes
    )


def test_the_report_records_the_pinned_revision_and_every_write(
    planning_migrate: types.ModuleType,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """The report is the rollback record: revision, transaction and digests."""
    root = _repository(
        tmp_path,
        tasks=(("todo", "42-fixture-task", _task()),),
    )
    _init_git(root)
    _patch(monkeypatch, planning_migrate, milestones={"M1": "OBJ-001"})
    base = _git(root, "rev-parse", "HEAD")
    plan = planning_migrate.plan_migration(root)
    result = planning_migrate.apply_migration(root, plan)
    planning_migrate.write_report(
        root,
        plan,
        transaction=result.transaction,
        before=_report_counts(),
        after=_report_counts(),
        after_classes={},
        findings=(),
        idempotent=True,
    )

    recorded = planning_migrate.read_report_writes(root)

    assert recorded is not None
    revision, writes = recorded
    assert revision == base
    assert [(path, before, after) for path, before, after in writes] == [
        (write.path, write.before, write.after) for write in plan.writes
    ]
    document = json.loads(json.dumps({path: after for path, _, after in writes}))
    assert document[".ai/tasks/todo/42-fixture-task.yaml"]
