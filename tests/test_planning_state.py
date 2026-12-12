"""Contract tests for the canonical planning model in ``.ai/tools/planning_state.py``.

The module is loaded with ``importlib.util.spec_from_file_location`` and
registered in ``sys.modules`` before ``exec_module``, because a dataclass
resolves its module by name (the same requirement ``tests/test_renovate_report.py``
records). Every fixture is a miniature repository under ``tmp_path``: a
registry, an objective ledger, a task queue and an archive of receipts. No
application module is imported, so the suite runs on a host without
``libmagic``.

The negative cases are the deliverable. A loader that has only ever seen valid
input is unproven, so each test here reproduces one way the previous
``yaml.safe_load`` path accepted something it should have refused: a duplicate
mapping key, a duplicate id, a retired id, an unknown field, an integer id, an
unknown version, a malformed union, a multi-document record and every way an
objective can fall off its canonical shape.
"""

from __future__ import annotations

import importlib.util
import sys
import textwrap
import types
from datetime import date
from pathlib import Path
from typing import Any

import pytest
import yaml

_REPO_ROOT = Path(__file__).resolve().parents[1]
_TOOL_PATH = _REPO_ROOT / ".ai" / "tools" / "planning_state.py"

REGISTRY_PATH = ".ai/roadmap.yaml"
OBJECTIVES_PATH = ".ai/objectives.yaml"
ARCHIVE_PATH = "docs/roadmap/archive/2026.md"
TASK_PATH = ".ai/tasks/todo/001-a-task.yaml"


def _load_module() -> types.ModuleType:
    """Load the tracked module from ``.ai/tools`` in-process."""
    if not _TOOL_PATH.is_file():
        raise RuntimeError(f"missing the planning model at {_TOOL_PATH}")
    spec = importlib.util.spec_from_file_location("planning_state", _TOOL_PATH)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load the planning model at {_TOOL_PATH}")
    module = importlib.util.module_from_spec(spec)
    # Dataclasses resolve their module by name; register it before executing.
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def planning_state() -> types.ModuleType:
    """Return the loaded planning model module."""
    return _load_module()


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


def _write(root: Path, relative: str, text: str) -> Path:
    """Write ``text`` at ``relative`` under ``root`` and return the path."""
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(textwrap.dedent(text).lstrip("\n"), encoding="utf-8")
    return path


def _milestone(**overrides: Any) -> dict[str, Any]:
    """Return one registry milestone row in the live shape."""
    record: dict[str, Any] = {
        "id": "PWF-01",
        "track": "pwf",
        "title": "Outcome-driven planning workflow",
        "status": "in-progress",
        "owner": "tech-lead",
        "review_by": date(2027, 1, 15),
        "accepts_when": ["C1 · an objective exists before its findings do"],
    }
    record.update(overrides)
    return record


def _criterion(**overrides: Any) -> dict[str, Any]:
    """Return one objective criterion in the live shape."""
    record: dict[str, Any] = {
        "id": "C1",
        "statement": "One criterion the objective is accepted against.",
        "mandatory": True,
        "requires_discovery": False,
    }
    record.update(overrides)
    return record


def _objective(**overrides: Any) -> dict[str, Any]:
    """Return one objective in the canonical shape."""
    record: dict[str, Any] = {
        "id": "OBJ-001",
        "statement": "One durable objective.",
        "owner": "tech-lead",
        "milestone": "PWF-01",
        "kind": "product",
        "scope": "The planning tooling.",
        "state": "active",
        "criteria": [_criterion()],
        "sources": [],
        "amendments": [],
    }
    record.update(overrides)
    return record


def _task(**overrides: Any) -> dict[str, Any]:
    """Return one task record in the live shape."""
    record: dict[str, Any] = {
        "id": "001",
        "title": "A task",
        "type": "implementation",
        "status": "pending",
        "priority": "high",
    }
    record.update(overrides)
    return record


def _dump(document: Any) -> str:
    """Return one YAML document as text, preserving the author's key order."""
    return yaml.safe_dump(document, sort_keys=False)


def _repository(
    tmp_path: Path,
    *,
    registry: dict[str, Any] | None = None,
    objectives: dict[str, Any] | None = None,
    task: dict[str, Any] | None = None,
    task_text: str | None = None,
) -> Path:
    """Build a miniature repository and return its root."""
    root = tmp_path / "repo"
    milestone_rows = [_milestone()] if registry is None else registry["milestones"]
    objective_rows = (
        [_objective()] if objectives is None else objectives["objectives"]
    )
    task_document = _task() if task is None else task
    _write(
        root,
        REGISTRY_PATH,
        _dump({
            "version": 1,
            "updated": date(2026, 12, 11),
            "tracks": {"pwf": "docs/roadmap/r-06-planning-workflow.md"},
            "milestones": milestone_rows,
        }),
    )
    _write(
        root,
        OBJECTIVES_PATH,
        _dump({"version": 1, "objectives": objective_rows}),
    )
    _write(
        root,
        TASK_PATH,
        task_text if task_text is not None else _dump(task_document),
    )
    return root


def _findings(module: types.ModuleType, root: Path) -> list[Any]:
    """Return the findings of one full corpus load."""
    return module.check_corpus(root)


def _details(findings: list[Any], check: str) -> list[str]:
    """Return the details of the findings of one class."""
    return [finding.detail for finding in findings if finding.check == check]


def _receipts(root: Path, text: str) -> Path:
    """Write one archive file of dependency receipts."""
    return _write(root, ARCHIVE_PATH, text)


# ---------------------------------------------------------------------------
# Layer 1: the strict loader
# ---------------------------------------------------------------------------


def test_safe_load_silently_keeps_the_last_duplicate_key() -> None:
    """The pre-change observation this loader exists to remove."""
    assert yaml.safe_load("id: A\nid: B") == {"id": "B"}


def test_duplicate_key_is_refused_with_the_key_named(
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A repeated mapping key is a ``ConstructorError`` naming the key."""
    path = _write(
        tmp_path,
        "duplicate.yaml",
        """
        id: 'A'
        title: A task
        id: 'B'
        """,
    )
    with pytest.raises(planning_state.RecordSchemaError) as excinfo:
        planning_state.load_record(path, "task")
    assert excinfo.value.check == planning_state.CHECK_DUPLICATE_KEY
    assert "duplicate key 'id'" in str(excinfo.value)
    assert "line 1" in str(excinfo.value)


def test_merge_key_still_parses(
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """``flatten_mapping`` runs first, so a merge key is not a refusal."""
    path = _write(
        tmp_path,
        "merge.yaml",
        """
        base: &base
          track: pwf
          owner: tech-lead
        milestone:
          <<: *base
          title: Merged row
        """,
    )
    documents = planning_state.load_documents(path)
    assert documents[0]["milestone"] == {
        "track": "pwf",
        "owner": "tech-lead",
        "title": "Merged row",
    }


def test_merge_override_keeps_the_explicit_key(
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """An explicit key overrides a merged one and wins, with no finding.

    YAML merge semantics: ``<<: *anchor`` contributes pairs, and a key the
    mapping states itself overrides the contributed one instead of repeating it.
    """
    path = _write(
        tmp_path,
        "override.yaml",
        """
        base: &base
          a: 1
          b: 2
        child:
          <<: *base
          b: 3
        """,
    )
    documents = planning_state.load_documents(path)
    assert documents[0]["child"] == {"a": 1, "b": 3}

    # The same construct inside a record file produces no finding at all.
    root = tmp_path / "merge-repo"
    _write(
        root,
        REGISTRY_PATH,
        """
        version: 1
        milestones:
          - &row
            id: PWF-01
            track: pwf
            title: Outcome-driven planning workflow
            status: in-progress
            owner: tech-lead
          - <<: *row
            id: PWF-02
            title: A second milestone
        """,
    )
    _write(root, OBJECTIVES_PATH, _dump({"version": 1, "objectives": [_objective()]}))
    _write(root, TASK_PATH, _dump(_task()))
    corpus = planning_state.load_corpus(root)
    assert corpus.findings == ()
    assert [row.id for row in corpus.registry.milestones] == ["PWF-01", "PWF-02"]
    merged = corpus.registry.milestones[1]
    assert merged.track == "pwf"
    assert merged.title == "A second milestone"


def test_literal_repeat_beside_a_merge_is_still_refused(
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """Skipping the merge indicator must not mask a real repeat beside it."""
    path = _write(
        tmp_path,
        "override-duplicate.yaml",
        """
        base: &base
          track: pwf
        milestone:
          <<: *base
          track: trr
          track: dai
        """,
    )
    with pytest.raises(planning_state.RecordSchemaError) as excinfo:
        planning_state.load_documents(path)
    assert excinfo.value.check == planning_state.CHECK_DUPLICATE_KEY
    assert "duplicate key 'track'" in str(excinfo.value)
    assert "line 5" in str(excinfo.value)


def test_multi_document_record_file_is_refused_with_the_count(
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A record file holds exactly one document; the count is in the message."""
    path = _write(
        tmp_path,
        "stream.yaml",
        """
        id: 'A'
        ---
        id: 'B'
        """,
    )
    with pytest.raises(planning_state.RecordSchemaError) as excinfo:
        planning_state.load_record(path, "task")
    assert excinfo.value.check == planning_state.CHECK_MULTI_DOCUMENT
    assert "2 YAML documents" in str(excinfo.value)


def test_template_is_a_two_document_stream(planning_state: types.ModuleType) -> None:
    """The task template is a fixture of two documents, not silently truncated."""
    documents = planning_state.load_documents(_REPO_ROOT / planning_state.TEMPLATE_PATH)
    assert len(documents) == 2
    assert all(isinstance(document, dict) for document in documents)
    assert str(documents[0]["id"]) == "task_template"
    with pytest.raises(planning_state.RecordSchemaError) as excinfo:
        planning_state.load_record(_REPO_ROOT / planning_state.TEMPLATE_PATH, "task")
    assert excinfo.value.check == planning_state.CHECK_MULTI_DOCUMENT
    assert "2 YAML documents" in str(excinfo.value)


# ---------------------------------------------------------------------------
# Layer 2: the typed records
# ---------------------------------------------------------------------------


def test_unknown_field_warns_with_path_and_key(
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """An undeclared field is a warning that names the file and the key."""
    root = _repository(tmp_path, task=_task(wobble="kept"))
    findings: list[Any] = []
    records = planning_state.load_tasks(root, findings)
    assert len(records) == 1
    warnings = _details(findings, planning_state.CHECK_UNKNOWN_FIELD)
    assert len(warnings) == 1
    assert TASK_PATH in warnings[0]
    assert "'wobble'" in warnings[0]
    # Never dropped: the undeclared field survives verbatim.
    assert records[0].legacy["wobble"] == "kept"


def test_integer_id_is_refused_with_the_quote_it_message(
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """An unquoted numeric id is refused and the message says to quote it."""
    root = _repository(
        tmp_path,
        task_text="""
        id: 384
        title: A task
        type: implementation
        status: pending
        priority: high
        """,
    )
    findings: list[Any] = []
    records = planning_state.load_tasks(root, findings)
    assert records == ()
    shapes = _details(findings, planning_state.CHECK_RECORD_SHAPE)
    assert len(shapes) == 1
    assert TASK_PATH in shapes[0]
    assert "id" in shapes[0]
    assert "quote" in shapes[0]


def test_wrong_version_is_refused(
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A version this loader does not know is a ``FAIL`` naming the version."""
    root = _repository(tmp_path, task=_task(version=2))
    findings = _findings(planning_state, root)
    versions = _details(findings, planning_state.CHECK_UNKNOWN_VERSION)
    assert len(versions) == 1
    assert "unknown version 2" in versions[0]
    assert TASK_PATH in versions[0]


def test_blocked_by_string_is_normalised_to_a_list(
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """The legacy ``list | str`` union is accepted and normalised to a tuple."""
    root = _repository(tmp_path, task=_task(blocked_by="342"))
    findings: list[Any] = []
    records = planning_state.load_tasks(root, findings)
    assert findings == []
    assert records[0].blocked_by == ("342",)
    root = _repository(tmp_path / "second", task=_task(blocked_by=["342", "343"]))
    records = planning_state.load_tasks(root)
    assert records[0].blocked_by == ("342", "343")


def test_malformed_blocked_by_warns_with_the_field_named(
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A mapping where ``list | str`` belongs is refused with the field named."""
    root = _repository(tmp_path, task=_task(blocked_by={"task": "342"}))
    findings: list[Any] = []
    records = planning_state.load_tasks(root, findings)
    assert records == ()
    shapes = _details(findings, planning_state.CHECK_RECORD_SHAPE)
    assert len(shapes) == 1
    assert "blocked_by" in shapes[0]
    assert TASK_PATH in shapes[0]


def test_missing_required_field_warns(
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A missing ``type`` is the contract's field, warned while the window is open."""
    root = _repository(
        tmp_path,
        task={"id": "001", "title": "A task", "status": "pending", "priority": "high"},
    )
    findings = _findings(planning_state, root)
    missing = _details(findings, planning_state.CHECK_MISSING_FIELD)
    assert len(missing) == 1
    assert TASK_PATH in missing[0]
    assert "'type'" in missing[0]


def test_task_status_outside_the_vocabulary_warns(
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A status outside the closed set names the value and the correction."""
    root = _repository(tmp_path, task=_task(status="in_progress"))
    findings = _findings(planning_state, root)
    statuses = _details(findings, planning_state.CHECK_TASK_STATUS)
    assert len(statuses) == 1
    assert "'in_progress'" in statuses[0]
    assert "'in-progress'" in statuses[0]


def test_objective_string_is_normalised_to_a_one_item_list(
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """``objective: OBJ-001`` becomes a sequence of one, and membership derives."""
    root = _repository(tmp_path, task=_task(objective="OBJ-001"))
    corpus = planning_state.load_corpus(root)
    assert corpus.tasks[0].objective == ("OBJ-001",)
    assert [task.id for task in corpus.members("OBJ-001")] == ["001"]


def test_one_task_serves_two_objectives_without_a_second_store(
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A02: two references are preserved and derived under both objectives."""
    root = _repository(
        tmp_path,
        objectives={"objectives": [
            _objective(),
            _objective(id="OBJ-002", statement="A second objective."),
        ]},
        task=_task(objective=["OBJ-001", "OBJ-002"]),
    )
    corpus = planning_state.load_corpus(root)
    assert corpus.findings == ()
    record = corpus.tasks[0]
    assert record.objective == ("OBJ-001", "OBJ-002")
    assert [task.id for task in corpus.members("OBJ-001")] == ["001"]
    assert [task.id for task in corpus.members("OBJ-002")] == ["001"]
    # Derived, never stored: the objective record holds no inverse task list.
    assert not hasattr(corpus.objective("OBJ-001"), "tasks")


# ---------------------------------------------------------------------------
# Layer 3: uniqueness and the retired-id ledger
# ---------------------------------------------------------------------------


def test_duplicate_milestone_id_is_refused(
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """Two rows with one milestone id are a ``FAIL`` naming the id."""
    root = _repository(
        tmp_path,
        registry={"milestones": [_milestone(), _milestone(title="A second row")]},
    )
    findings = _findings(planning_state, root)
    details = _details(findings, planning_state.CHECK_DUPLICATE_ID)
    assert len(details) == 1
    assert "milestone id 'PWF-01'" in details[0]
    assert REGISTRY_PATH in details[0]


def test_duplicate_task_id_is_refused(
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """Two task files with one id are a ``FAIL`` naming both paths."""
    root = _repository(tmp_path)
    _write(
        root,
        ".ai/tasks/todo/002-another-task.yaml",
        _dump(_task(title="Another task")),
    )
    findings = _findings(planning_state, root)
    details = _details(findings, planning_state.CHECK_DUPLICATE_ID)
    assert len(details) == 1
    assert "task id '001'" in details[0]
    assert TASK_PATH in details[0]
    assert ".ai/tasks/todo/002-another-task.yaml" in details[0]


def test_duplicate_objective_id_is_refused(
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """Two objectives with one id are a ``FAIL`` naming the id."""
    root = _repository(
        tmp_path,
        objectives={"objectives": [
            _objective(),
            _objective(statement="A second statement."),
        ]},
    )
    findings = _findings(planning_state, root)
    details = _details(findings, planning_state.CHECK_DUPLICATE_ID)
    assert len(details) == 1
    assert "objective id 'OBJ-001'" in details[0]


def test_retired_id_reuse_is_refused(
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """An id an archive receipt retired cannot be reused by a live task."""
    root = _repository(tmp_path)
    _receipts(root, """
        # Accepted milestones — 2026

        ```yaml
        milestone: PWF-01
        satisfied_at: b3eff308
        tasks:
          - id: '001'
            outcome: done
            replaced_by: null
        ```
        """)
    corpus = planning_state.load_corpus(root)
    assert corpus.receipts.retired_ids == frozenset({"001"})
    assert corpus.receipts.satisfies("001") is True
    retirements = [
        finding for finding in corpus.findings
        if finding.check == planning_state.CHECK_RETIRED_ID
    ]
    assert len(retirements) == 1
    assert "task id '001'" in retirements[0].detail
    assert "retired" in retirements[0].detail


def test_cancelled_receipt_never_satisfies(
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A ``cancelled`` outcome retires the id and satisfies nothing."""
    root = _repository(tmp_path)
    _receipts(root, """
        ```yaml
        milestone: PWF-01
        satisfied_at: b3eff308
        tasks:
          - id: '001'
            outcome: cancelled
            replaced_by: '002'
        ```
        """)
    corpus = planning_state.load_corpus(root)
    assert corpus.receipts.satisfies("001") is False
    assert corpus.receipts.resolve("001").replaced_by == "002"
    assert corpus.receipts.retired_ids == frozenset({"001"})


def test_malformed_receipts_block_is_a_failure(
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A receipts block without ``satisfied_at`` is a ``FAIL``, not a skip."""
    root = _repository(tmp_path)
    _receipts(root, """
        ```yaml
        milestone: PWF-01
        tasks:
          - id: '001'
            outcome: done
        ```
        """)
    findings = _findings(planning_state, root)
    details = _details(findings, planning_state.CHECK_ARCHIVE_RECEIPTS)
    assert len(details) == 1
    assert ARCHIVE_PATH in details[0]
    assert "satisfied_at" in details[0]


# ---------------------------------------------------------------------------
# The objective ledger's canonical shape
# ---------------------------------------------------------------------------


def _objective_findings(
    planning_state: types.ModuleType,
    root: Path,
) -> list[str]:
    """Return the objective-shape details of one corpus load."""
    return _details(
        _findings(planning_state, root),
        planning_state.CHECK_OBJECTIVE_SHAPE,
    )


def test_objective_missing_result_when_achieved_is_refused(
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """``achieved`` without ``result`` is refused."""
    root = _repository(
        tmp_path,
        objectives={"objectives": [_objective(
            state="achieved",
            disposition={
                "decided_by": "validator",
                "decided_at": date(2026, 12, 12),
                "rationale": "Every criterion is evidenced.",
            },
        )]},
    )
    details = _objective_findings(planning_state, root)
    assert len(details) == 1
    assert "requires 'result'" in details[0]


def test_objective_with_result_while_active_is_refused(
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """An ``active`` objective must not carry ``result``."""
    root = _repository(
        tmp_path,
        objectives={"objectives": [_objective(result={"summary": "Done."})]},
    )
    details = _objective_findings(planning_state, root)
    assert len(details) == 1
    assert "must not carry 'result'" in details[0]


def test_deferred_without_reentry_or_review_is_refused(
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A deferral needs both the re-entry condition and the review date."""
    root = _repository(
        tmp_path,
        objectives={"objectives": [_objective(
            state="deferred",
            disposition={
                "decided_by": "maintainer",
                "decided_at": date(2026, 12, 12),
                "rationale": "Awaiting the owner's ruling.",
            },
        )]},
    )
    details = _objective_findings(planning_state, root)
    assert len(details) == 1
    assert "'reentry_when'" in details[0]
    assert "'review_by'" in details[0]


def test_superseded_without_successor_is_refused(
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A supersession must name its successor."""
    root = _repository(
        tmp_path,
        objectives={"objectives": [_objective(
            state="superseded",
            disposition={
                "decided_by": "maintainer",
                "decided_at": date(2026, 12, 12),
                "rationale": "Replaced by a narrower objective.",
            },
        )]},
    )
    details = _objective_findings(planning_state, root)
    assert len(details) == 1
    assert "requires disposition 'successor'" in details[0]


def test_superseded_successor_must_exist(
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A successor that is not an objective in the ledger is refused."""
    root = _repository(
        tmp_path,
        objectives={"objectives": [_objective(
            state="superseded",
            disposition={
                "decided_by": "maintainer",
                "decided_at": date(2026, 12, 12),
                "rationale": "Replaced by a narrower objective.",
                "successor": "OBJ-002",
            },
        )]},
    )
    details = _objective_findings(planning_state, root)
    assert len(details) == 1
    assert "OBJ-002" in details[0]
    assert "not an objective in the ledger" in details[0]


def test_superseded_successor_cycle_is_refused(
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """Two objectives that supersede each other form a refused cycle."""
    disposition = {
        "decided_by": "maintainer",
        "decided_at": date(2026, 12, 12),
        "rationale": "Replaced.",
    }
    root = _repository(
        tmp_path,
        objectives={"objectives": [
            _objective(
                state="superseded",
                disposition={**disposition, "successor": "OBJ-002"},
            ),
            _objective(
                id="OBJ-002",
                statement="A second objective.",
                state="superseded",
                disposition={**disposition, "successor": "OBJ-001"},
            ),
        ]},
    )
    details = _objective_findings(planning_state, root)
    assert len(details) == 1
    assert "forms a cycle" in details[0]
    assert "OBJ-001 -> OBJ-002 -> OBJ-001" in details[0]


def test_null_milestone_needs_an_authorising_note(
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A non-milestone objective is admissible only with its authorisation."""
    root = _repository(
        tmp_path,
        objectives={"objectives": [_objective(milestone=None)]},
    )
    details = _objective_findings(planning_state, root)
    assert len(details) == 1
    assert "'milestone_authorisation'" in details[0]


def test_criterion_requiring_discovery_needs_an_action(
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A discovery criterion carries the action that resolves it."""
    root = _repository(
        tmp_path,
        objectives={"objectives": [_objective(
            criteria=[_criterion(requires_discovery=True)],
        )]},
    )
    details = _objective_findings(planning_state, root)
    assert len(details) == 1
    assert "'resolution_action'" in details[0]


def test_criterion_ids_inside_one_objective_are_unique(
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A repeated criterion id is a duplicate-id ``FAIL`` naming the objective."""
    root = _repository(
        tmp_path,
        objectives={"objectives": [_objective(
            criteria=[_criterion(), _criterion(statement="Repeated id.")],
        )]},
    )
    details = _details(
        _findings(planning_state, root),
        planning_state.CHECK_DUPLICATE_ID,
    )
    assert len(details) == 1
    assert "'C1'" in details[0]
    assert "OBJ-001" in details[0]


# ---------------------------------------------------------------------------
# A02: source-qualified finding identity
# ---------------------------------------------------------------------------


def test_two_reports_with_the_same_local_finding_id_stay_distinct(
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """Two reports may both use ``O3``; the identity is the qualified pair."""
    audit = ".ai/audit/2026-12-01-planning-audit.md"
    research = ".ai/research/383-planning-workflow-model.md"
    root = _repository(
        tmp_path,
        objectives={"objectives": [_objective(sources=[
            {"source": audit, "section": "Findings", "findings": ["O3"]},
            {"source": research, "section": "Verdict", "findings": ["O3"]},
        ])]},
    )
    corpus = planning_state.load_corpus(root)
    assert corpus.findings == ()
    objective = corpus.objective("OBJ-001")
    identities = {
        planning_state.finding_identity(source.source, finding)
        for source in objective.sources
        for finding in source.findings
    }
    assert identities == {
        planning_state.finding_identity(audit, "O3"),
        planning_state.finding_identity(research, "O3"),
    }
    assert len(identities) == 2


def test_repeated_finding_in_one_source_is_refused(
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """Inside one report a local finding id is unique, so a repeat is refused."""
    source = ".ai/audit/2026-12-01-planning-audit.md"
    root = _repository(
        tmp_path,
        objectives={"objectives": [_objective(sources=[
            {"source": source, "section": "Findings", "findings": ["O3", "O3"]},
        ])]},
    )
    details = _details(
        _findings(planning_state, root),
        planning_state.CHECK_DUPLICATE_ID,
    )
    assert len(details) == 1
    assert "'O3'" in details[0]
    assert "'O3' of OBJ-001" in details[0]


# ---------------------------------------------------------------------------
# The live corpus
# ---------------------------------------------------------------------------


def test_live_corpus_loads_without_a_failure(planning_state: types.ModuleType) -> None:
    """Every live record loads, and no record class fails."""
    corpus = planning_state.load_corpus(_REPO_ROOT)
    assert corpus.failures == ()
    assert corpus.registry is not None
    assert corpus.objectives is not None
    assert corpus.tasks


def test_live_task_count_matches_the_tree(planning_state: types.ModuleType) -> None:
    """The record count equals the files on disk: no record is silently skipped."""
    expected = planning_state.task_paths(_REPO_ROOT)
    corpus = planning_state.load_corpus(_REPO_ROOT)
    assert len(corpus.tasks) == len(expected)
    assert {task.source_path for task in corpus.tasks} == {
        path.relative_to(_REPO_ROOT).as_posix() for path in expected
    }


def test_live_corpus_finding_classes_are_the_declared_ones(
    planning_state: types.ModuleType,
) -> None:
    """The window tolerates the declared legacy classes and nothing else."""
    corpus = planning_state.load_corpus(_REPO_ROOT)
    tolerated = {
        planning_state.CHECK_MISSING_FIELD,
        planning_state.CHECK_UNKNOWN_FIELD,
        planning_state.CHECK_RECORD_SHAPE,
        planning_state.CHECK_TASK_STATUS,
    }
    assert {finding.check for finding in corpus.findings} <= tolerated
    assert all(
        finding.level == planning_state.LEVEL_WARN for finding in corpus.findings
    )


def test_live_registry_and_ledger_load(planning_state: types.ModuleType) -> None:
    """The registry parses a YAML date and the ledger validates as one record.

    The ledger half is deliberately growth-tolerant. This test used to pin the
    live ledger to exactly ``["OBJ-001"]``; the cutover of task ``395``
    (``fc01ec46``) admitted ``OBJ-002`` .. ``OBJ-013`` beside the seeded
    objective, and any later legitimate admission moves the list again. The
    production behaviour that was always intended is that the ledger validates,
    that the seeded objective survives with its ten criteria, and that the ids
    stay unique - so the test proves those rather than a snapshot that reddens
    on every lawful admission.
    """
    registry = planning_state.load_record(
        _REPO_ROOT / planning_state.REGISTRY_PATH,
        "registry",
    )
    assert registry.milestones
    assert all(isinstance(row.review_by, date) for row in registry.milestones)
    findings: list[Any] = []
    ledger = planning_state.load_objectives(_REPO_ROOT, findings)
    assert findings == []
    ids = [objective.id for objective in ledger.objectives]
    assert "OBJ-001" in ids
    assert len(set(ids)) == len(ids)
    seeded = next(
        objective for objective in ledger.objectives if objective.id == "OBJ-001"
    )
    assert [criterion.id for criterion in seeded.criteria] == [
        f"C{number}" for number in range(1, 11)
    ]


def test_live_objective_ledger_has_ten_mandatory_criteria(
    planning_state: types.ModuleType,
) -> None:
    """``OBJ-001``'s ten criteria are all mandatory, as the plan requires."""
    findings: list[Any] = []
    ledger = planning_state.load_objectives(_REPO_ROOT, findings)
    assert findings == []
    objective = ledger.objectives[0]
    assert objective.id == "OBJ-001"
    assert [criterion.id for criterion in objective.criteria] == [
        f"C{number}" for number in range(1, 11)
    ]
    assert all(criterion.mandatory for criterion in objective.criteria)


def test_live_corpus_reports_its_classes(planning_state: types.ModuleType) -> None:
    """The class counts are derived, so the corpus may grow as PWF tasks close."""
    corpus = planning_state.load_corpus(_REPO_ROOT)
    counts = corpus.counts()
    assert all(isinstance(count, int) and count > 0 for count in counts.values())
    assert sum(counts.values()) == len(corpus.findings)
