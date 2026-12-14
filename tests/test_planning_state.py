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

Layer 4 is the execution-batch schema of task 406: one negative fixture per
structural refusal class, the batch context block, and the compatibility proof
that a record without ``batch_parent`` is not a finding.

Layer 5 is the criterion-replacement amendment of task 416: the legacy
four-field amendment stays a scope authorisation, a replacement is its own kind
that refuses ``field``, every refusal names the criterion and the next action,
and the effective text and its fingerprint are derived from the admitted text
plus the ordered history rather than from the date.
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
_TOOLS = _REPO_ROOT / ".ai" / "tools"
_TOOL_PATH = _TOOLS / "planning_state.py"

REGISTRY_PATH = ".ai/roadmap.yaml"
OBJECTIVES_PATH = ".ai/objectives.yaml"
ARCHIVE_PATH = "docs/roadmap/archive/2026.md"
TASK_PATH = ".ai/tasks/todo/001-a-task.yaml"


def _load_module() -> types.ModuleType:
    """Load the tracked module from ``.ai/tools`` in-process.

    ``.ai/tools`` joins ``sys.path`` first, because the loader imports the leaf
    authority policy (``planning_authority``) and a record's role rule is that
    one matrix rather than a second copy here.
    """
    if not _TOOL_PATH.is_file():
        raise RuntimeError(f"missing the planning model at {_TOOL_PATH}")
    if str(_TOOLS) not in sys.path:
        sys.path.insert(0, str(_TOOLS))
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


@pytest.fixture(scope="module")
def planning_authority_module(
    planning_state: types.ModuleType,
) -> types.ModuleType:
    """Return the leaf authority policy the loader asks."""
    return sys.modules["planning_authority"]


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
    objective_rows = [_objective()] if objectives is None else objectives["objectives"]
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


def _single_refusal(findings: list[Any], check: str) -> str:
    """Return the detail of the one ``FAIL`` of class ``check``."""
    matched = [finding for finding in findings if finding.check == check]
    assert [finding.level for finding in matched] == ["FAIL"], matched
    assert len(matched) == 1, matched
    return matched[0].detail


def _receipts(root: Path, text: str) -> Path:
    """Write one archive file of dependency receipts."""
    return _write(root, ARCHIVE_PATH, text)


def _task_repository(
    tmp_path: Path,
    tasks: list[dict[str, Any]],
    *,
    objectives: list[dict[str, Any]] | None = None,
    milestones: list[dict[str, Any]] | None = None,
) -> Path:
    """Build a repository whose queue holds ``tasks``, one file per record."""
    root = tmp_path / "repo"
    milestone_rows = [_milestone()] if milestones is None else milestones
    objective_rows = (
        [
            _objective(),
            _objective(id="OBJ-002", statement="A second objective."),
        ]
        if objectives is None
        else objectives
    )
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
    _write(root, OBJECTIVES_PATH, _dump({"version": 1, "objectives": objective_rows}))
    for task in tasks:
        _write(root, f".ai/tasks/todo/{task['id']}-a-task.yaml", _dump(task))
    return root


def _batch(**overrides: Any) -> dict[str, Any]:
    """Return one batch parent in the shape the schema asks an author for."""
    record = _task(
        id="010",
        title="A batch",
        type="batch",
        status="in-progress",
        roadmap_milestone="PWF-01",
        objective=["OBJ-001", "OBJ-002"],
        acceptance_criteria=["The integrated outcome is accepted once."],
        batch_context={
            "objectives": ["OBJ-001", "OBJ-002"],
            "acceptance_criteria": ["The integrated outcome is accepted once."],
            "constraints": ["One implementor at a time."],
            "findings": ["Every member returns one state delta."],
            "decisions": ["Membership is derived from batch_parent."],
            "expected_evidence": ["One pinned revision per criterion."],
        },
    )
    record.update(overrides)
    return record


def _member(identifier: str, parent: str, **overrides: Any) -> dict[str, Any]:
    """Return one batch member naming its parent."""
    record = _task(
        id=identifier,
        title=f"Member {identifier}",
        status="pending",
        roadmap_milestone="PWF-01",
        objective=["OBJ-001"],
        batch_parent=parent,
    )
    record.update(overrides)
    return record


def _amendment(**overrides: Any) -> dict[str, Any]:
    """Return one legacy scope amendment in the live shape."""
    record: dict[str, Any] = {
        "actor": "tech-lead",
        "date": date(2026, 12, 12),
        "rationale": "Scope reduced until the dependency lands.",
        "field": "criteria",
    }
    record.update(overrides)
    return record


def _replacement(**overrides: Any) -> dict[str, Any]:
    """Return one approved criterion replacement carrying every fact it needs.

    ``authority`` names the instrument the change rests on and ``approved_by``
    the role that approved it; the fixture never puts a role in ``authority``.
    """
    record: dict[str, Any] = {
        "actor": "tech-lead",
        "date": date(2026, 12, 12),
        "rationale": "The batch reading needs an explicit clause.",
        "kind": "replacement",
        "state": "approved",
        "criterion": "C1",
        "replacement": "One criterion the objective is accepted against, revised.",
        "classification": "clarifies",
        "authority": "AM-1",
        "approved_by": "validator",
        "approved_at": date(2026, 12, 12),
    }
    record.update(overrides)
    return record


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
        objectives={
            "objectives": [
                _objective(),
                _objective(id="OBJ-002", statement="A second objective."),
            ]
        },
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
        objectives={
            "objectives": [
                _objective(),
                _objective(statement="A second statement."),
            ]
        },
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
    _receipts(
        root,
        """
        # Accepted milestones — 2026

        ```yaml
        milestone: PWF-01
        satisfied_at: b3eff308
        tasks:
          - id: '001'
            outcome: done
            replaced_by: null
        ```
        """,
    )
    corpus = planning_state.load_corpus(root)
    assert corpus.receipts.retired_ids == frozenset({"001"})
    assert corpus.receipts.satisfies("001") is True
    retirements = [
        finding
        for finding in corpus.findings
        if finding.check == planning_state.CHECK_RETIRED_ID
    ]
    assert len(retirements) == 1
    assert "task id '001'" in retirements[0].detail
    assert "retired" in retirements[0].detail


def _retired_record_repository(
    tmp_path: Path,
    *,
    status: str,
    closure_state: str | None = None,
    receipt_outcome: str = "done",
) -> Path:
    """Build the post-apply state: one retired id, its record and its receipt.

    The acceptance dry run writes no receipts, so this fixture writes the state
    an apply leaves behind directly: a ``done/`` record and the receipts block
    that names its id with an outcome. Only a live apply, or a fixture like this
    one, reaches the seam between the retirement and the record it describes.
    """
    root = _task_repository(tmp_path, [])
    record = _task(
        id="383",
        title="A retained research record",
        type="research",
        status=status,
        roadmap_milestone="PWF-01",
        objective=["OBJ-001"],
        research_verdict="go-with-changes",
    )
    if closure_state is not None:
        record["closure"] = {
            "state": closure_state,
            "closed_by": "implementor",
            "closed_at": date(2026, 12, 12),
            "revision": "b3eff308",
            "evidence": ["the retained record's own closure"],
        }
    _write(
        root,
        ".ai/tasks/done/383-a-retained-research-record_DONE.yaml",
        _dump(record),
    )
    _receipts(
        root,
        f"""
        ```yaml
        milestone: PWF-01
        satisfied_at: b3eff308
        tasks:
          - id: '383'
            outcome: {receipt_outcome}
            replaced_by: null
        ```
        """,
    )
    return root


def test_retained_terminal_record_is_the_record_its_receipt_describes(
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A terminal record a receipt names with the same outcome is not a reuse."""
    root = _retired_record_repository(
        tmp_path,
        status="done",
        closure_state="done",
    )
    corpus = planning_state.load_corpus(root)
    assert corpus.receipts.retired_ids == frozenset({"383"})
    assert corpus.receipts.resolve("383").outcome == "done"
    assert _details(corpus.findings, planning_state.CHECK_RETIRED_ID) == []
    assert [f for f in corpus.findings if f.level == "FAIL"] == []


def test_non_terminal_record_reusing_a_retired_id_is_refused(
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A pending record cannot be the record a receipt describes."""
    root = _retired_record_repository(tmp_path, status="pending")
    corpus = planning_state.load_corpus(root)
    detail = _single_refusal(corpus.findings, planning_state.CHECK_RETIRED_ID)
    assert "task id '383'" in detail
    assert ".ai/tasks/done/383-a-retained-research-record_DONE.yaml" in detail
    assert "carries no terminal outcome" in detail
    assert "outcome 'done'" in detail
    assert "PWF-01" in detail


def test_terminal_record_with_a_disagreeing_outcome_is_refused(
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A closed record whose state differs from the receipt's is still a reuse."""
    root = _retired_record_repository(
        tmp_path,
        status="done",
        closure_state="cancelled",
    )
    corpus = planning_state.load_corpus(root)
    detail = _single_refusal(corpus.findings, planning_state.CHECK_RETIRED_ID)
    assert "task id '383'" in detail
    assert ".ai/tasks/done/383-a-retained-research-record_DONE.yaml" in detail
    assert "carries outcome 'cancelled'" in detail
    assert "outcome 'done'" in detail
    assert "PWF-01" in detail


def test_cancelled_receipt_never_satisfies(
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A ``cancelled`` outcome retires the id and satisfies nothing."""
    root = _repository(tmp_path)
    _receipts(
        root,
        """
        ```yaml
        milestone: PWF-01
        satisfied_at: b3eff308
        tasks:
          - id: '001'
            outcome: cancelled
            replaced_by: '002'
        ```
        """,
    )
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
    _receipts(
        root,
        """
        ```yaml
        milestone: PWF-01
        tasks:
          - id: '001'
            outcome: done
        ```
        """,
    )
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
        objectives={
            "objectives": [
                _objective(
                    state="achieved",
                    disposition={
                        "decided_by": "validator",
                        "decided_at": date(2026, 12, 12),
                        "rationale": "Every criterion is evidenced.",
                    },
                )
            ]
        },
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
        objectives={
            "objectives": [
                _objective(
                    state="deferred",
                    disposition={
                        "decided_by": "maintainer",
                        "decided_at": date(2026, 12, 12),
                        "rationale": "Awaiting the owner's ruling.",
                    },
                )
            ]
        },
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
        objectives={
            "objectives": [
                _objective(
                    state="superseded",
                    disposition={
                        "decided_by": "maintainer",
                        "decided_at": date(2026, 12, 12),
                        "rationale": "Replaced by a narrower objective.",
                    },
                )
            ]
        },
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
        objectives={
            "objectives": [
                _objective(
                    state="superseded",
                    disposition={
                        "decided_by": "maintainer",
                        "decided_at": date(2026, 12, 12),
                        "rationale": "Replaced by a narrower objective.",
                        "successor": "OBJ-002",
                    },
                )
            ]
        },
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
        objectives={
            "objectives": [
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
            ]
        },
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
        objectives={
            "objectives": [
                _objective(
                    criteria=[_criterion(requires_discovery=True)],
                )
            ]
        },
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
        objectives={
            "objectives": [
                _objective(
                    criteria=[_criterion(), _criterion(statement="Repeated id.")],
                )
            ]
        },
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
        objectives={
            "objectives": [
                _objective(
                    sources=[
                        {"source": audit, "section": "Findings", "findings": ["O3"]},
                        {"source": research, "section": "Verdict", "findings": ["O3"]},
                    ]
                )
            ]
        },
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
        objectives={
            "objectives": [
                _objective(
                    sources=[
                        {
                            "source": source,
                            "section": "Findings",
                            "findings": ["O3", "O3"],
                        },
                    ]
                )
            ]
        },
    )
    details = _details(
        _findings(planning_state, root),
        planning_state.CHECK_DUPLICATE_ID,
    )
    assert len(details) == 1
    assert "'O3'" in details[0]
    assert "'O3' of OBJ-001" in details[0]


# ---------------------------------------------------------------------------
# Layer 4: the execution-batch schema (task 406)
# ---------------------------------------------------------------------------


def test_batch_fields_are_typed_and_not_legacy(
    planning_state: types.ModuleType,
) -> None:
    """``batch_parent`` and ``batch_context`` are typed, never undeclared keys."""
    assert {"batch_parent", "batch_context"} <= planning_state._TYPED_TASK_FIELDS
    assert not {"batch_parent", "batch_context"} & planning_state.LEGACY_TASK_FIELDS
    assert {"batch_parent", "batch_context"} <= planning_state.TASK_FIELDS


def test_batch_parent_absent_is_silent(
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A record with no ``batch_parent`` is not a member and not a finding."""
    root = _repository(tmp_path)
    corpus = planning_state.load_corpus(root)
    assert corpus.findings == ()
    assert corpus.tasks[0].batch_parent is None
    assert corpus.tasks[0].batch_context is None
    assert corpus.children_of("001") == ()


def test_batch_type_parses_without_a_finding(
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """``type: batch`` is a declared value, so the record loads untouched."""
    root = _repository(tmp_path, task=_task(type="batch"))
    findings: list[Any] = []
    records = planning_state.load_tasks(root, findings)
    assert len(records) == 1
    assert records[0].type == "batch"
    assert findings == []
    assert planning_state.TASK_TYPES == {
        "implementation",
        "verification",
        "operational",
        "research",
        "documentation",
        "audit",
        "bugfix",
        "batch",
    }


def test_unknown_type_warns_once_and_never_fails(
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A value outside the vocabulary is exactly one ``task-type`` warning."""
    root = _repository(tmp_path, task=_task(type="batchh"))
    findings: list[Any] = []
    records = planning_state.load_tasks(root, findings)
    assert len(records) == 1
    details = _details(findings, planning_state.CHECK_TASK_TYPE)
    assert len(details) == 1
    assert TASK_PATH in details[0]
    assert "'batchh'" in details[0]
    assert "|batch|" in details[0]
    assert all(finding.level == planning_state.LEVEL_WARN for finding in findings)

    # A spelling the vocabulary knows after normalisation names the correction.
    root = _repository(tmp_path / "second", task=_task(type="Batch"))
    findings = []
    planning_state.load_tasks(root, findings)
    details = _details(findings, planning_state.CHECK_TASK_TYPE)
    assert len(details) == 1
    assert "write 'batch'" in details[0]


def test_absent_type_keeps_its_one_missing_field_warning(
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """An absent ``type`` is one ``schema-missing-field``, not a second warning."""
    root = _repository(
        tmp_path,
        task={"id": "001", "title": "A task", "status": "pending", "priority": "high"},
    )
    findings = _findings(planning_state, root)
    assert _details(findings, planning_state.CHECK_TASK_TYPE) == []
    missing = _details(findings, planning_state.CHECK_MISSING_FIELD)
    assert len(missing) == 1
    assert "'type'" in missing[0]


def test_a_valid_two_objective_batch_validates(
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A parent and one member per objective validate end to end."""
    root = _task_repository(
        tmp_path,
        [
            _batch(id="010"),
            _member("011", "010"),
            _member("012", "010", objective=["OBJ-002"]),
        ],
    )
    corpus = planning_state.load_corpus(root)
    assert corpus.findings == ()
    assert [task.id for task in corpus.children_of("010")] == ["011", "012"]
    assert [task.id for task in corpus.members("OBJ-001")] == ["010", "011"]
    assert [task.id for task in corpus.members("OBJ-002")] == ["010", "012"]


def test_a_member_objective_subset_validates(
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A member may serve a subset of its parent's objectives, even all of them."""
    root = _task_repository(
        tmp_path,
        [
            _batch(id="010"),
            _member("011", "010", objective=["OBJ-001", "OBJ-002"]),
            _member("012", "010", objective=["OBJ-001"]),
        ],
    )
    assert planning_state.load_corpus(root).findings == ()


def test_batch_parent_naming_no_task_is_refused(
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """Refusal 1: ``batch_parent`` names a task in neither queue."""
    root = _task_repository(tmp_path, [_member("011", "999")])
    findings = _findings(planning_state, root)
    detail = _single_refusal(findings, planning_state.CHECK_BATCH_PARENT_MISSING)
    assert len(findings) == 1
    assert "011-a-task.yaml" in detail
    assert "'999'" in detail
    assert "must" in detail


def test_batch_parent_that_is_not_a_batch_is_refused(
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """Refusal 2: the named parent is an ordinary task, not a batch."""
    root = _task_repository(
        tmp_path,
        [
            _task(id="010", title="An ordinary task", objective=["OBJ-001"]),
            _member("011", "010"),
        ],
    )
    findings = _findings(planning_state, root)
    detail = _single_refusal(findings, planning_state.CHECK_BATCH_PARENT_NOT_BATCH)
    assert len(findings) == 1
    assert "011-a-task.yaml" in detail
    assert "'010'" in detail
    assert "'implementation'" in detail


def test_nested_batch_is_refused(
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """Refusals 3 and 4: no batch is a member, so no member sits one deep."""
    root = _task_repository(
        tmp_path,
        [
            _batch(id="010"),
            _batch(id="011", batch_parent="010"),
            _member("012", "011", objective=["OBJ-001", "OBJ-002"]),
        ],
    )
    findings = _findings(planning_state, root)
    is_child = _single_refusal(findings, planning_state.CHECK_BATCH_IS_CHILD)
    nested = _single_refusal(findings, planning_state.CHECK_BATCH_PARENT_NESTED)
    assert len(findings) == 2
    assert "011-a-task.yaml" in is_child
    assert "'010'" in is_child
    assert "012-a-task.yaml" in nested
    assert "'011'" in nested
    assert "flatten" in nested


def test_cross_milestone_member_is_refused(
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """Refusal 5: a member must sit on its parent's milestone."""
    root = _task_repository(
        tmp_path,
        [
            _batch(
                id="010",
                objective=["OBJ-001"],
                batch_context={"objectives": ["OBJ-001"]},
            ),
            _member("011", "010", roadmap_milestone="PWF-02"),
        ],
        milestones=[_milestone(), _milestone(id="PWF-02", title="A second milestone")],
    )
    findings = _findings(planning_state, root)
    detail = _single_refusal(findings, planning_state.CHECK_BATCH_MILESTONE)
    assert len(findings) == 1
    assert "011-a-task.yaml" in detail
    assert "'PWF-02'" in detail
    assert "'PWF-01'" in detail


def test_batch_without_a_child_is_refused(
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """Refusal 6: a batch no record names is not a batch."""
    root = _task_repository(tmp_path, [_batch(id="010")])
    findings = _findings(planning_state, root)
    detail = _single_refusal(findings, planning_state.CHECK_BATCH_NO_CHILDREN)
    assert len(findings) == 1
    assert "010-a-task.yaml" in detail
    assert "must" in detail


def test_child_objective_outside_the_parent_set_is_refused(
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """Refusal 7: a member objective outside its parent's declared set."""
    root = _task_repository(
        tmp_path,
        [
            _batch(
                id="010",
                objective=["OBJ-001"],
                batch_context={"objectives": ["OBJ-001"]},
            ),
            _member("011", "010", objective=["OBJ-001", "OBJ-002"]),
        ],
    )
    findings = _findings(planning_state, root)
    detail = _single_refusal(findings, planning_state.CHECK_BATCH_CHILD_OBJECTIVE)
    assert len(findings) == 1
    assert "011-a-task.yaml" in detail
    assert "OBJ-002" in detail


def test_child_without_objectives_is_refused(
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """Refusal 7: a member that names no objective at all."""
    nameless = _member("011", "010")
    del nameless["objective"]
    root = _task_repository(
        tmp_path,
        [
            _batch(
                id="010",
                objective=["OBJ-001"],
                batch_context={"objectives": ["OBJ-001"]},
            ),
            nameless,
            _member("012", "010"),
        ],
    )
    findings = _findings(planning_state, root)
    detail = _single_refusal(findings, planning_state.CHECK_BATCH_CHILD_OBJECTIVE)
    assert len(findings) == 1
    assert "011-a-task.yaml" in detail
    assert "names no objective" in detail


def test_uncovered_parent_objective_is_refused(
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """Refusal 8: a declared parent objective no member serves."""
    root = _task_repository(
        tmp_path,
        [_batch(id="010"), _member("011", "010")],
    )
    findings = _findings(planning_state, root)
    detail = _single_refusal(findings, planning_state.CHECK_BATCH_OBJECTIVE_UNCOVERED)
    assert len(findings) == 1
    assert "010-a-task.yaml" in detail
    assert "'OBJ-002'" in detail


def test_batch_without_acceptance_criteria_is_refused(
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """Refusal 9: integrated acceptance must have something to accept."""
    parent = _batch(id="010")
    parent["acceptance_criteria"] = []
    root = _task_repository(
        tmp_path,
        [parent, _member("011", "010"), _member("012", "010", objective=["OBJ-002"])],
    )
    findings = _findings(planning_state, root)
    detail = _single_refusal(findings, planning_state.CHECK_BATCH_NO_ACCEPTANCE)
    assert len(findings) == 1
    assert "010-a-task.yaml" in detail
    assert "acceptance_criteria" in detail


def test_batch_context_with_no_fact_is_refused(
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A block stating none of the six shared facts carries no context."""
    root = _repository(
        tmp_path,
        task=_task(
            type="batch",
            batch_context={
                "objectives": [],
                "acceptance_criteria": [],
                "constraints": [],
                "findings": [],
                "decisions": [],
                "expected_evidence": [],
                "updates": [],
            },
        ),
    )
    findings: list[Any] = []
    records = planning_state.load_tasks(root, findings)
    assert records == ()
    details = _details(findings, planning_state.CHECK_RECORD_SHAPE)
    assert len(details) == 1
    assert "batch_context" in details[0]
    assert "is empty" in details[0]


def test_batch_context_on_a_non_batch_task_is_refused(
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """Refusal 10: the shared context belongs only to a batch parent."""
    root = _task_repository(
        tmp_path,
        [
            _task(
                id="001",
                objective=["OBJ-001"],
                batch_context={"constraints": ["One implementor at a time."]},
            ),
        ],
    )
    findings = _findings(planning_state, root)
    detail = _single_refusal(
        findings,
        planning_state.CHECK_BATCH_CONTEXT_ON_NON_BATCH,
    )
    assert len(findings) == 1
    assert "001-a-task.yaml" in detail
    assert "batch_context" in detail


def test_integer_batch_parent_is_refused(
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """An unquoted numeric parent id is refused with the quote-it message."""
    root = _repository(tmp_path, task=_task(batch_parent=400))
    findings: list[Any] = []
    records = planning_state.load_tasks(root, findings)
    assert records == ()
    details = _details(findings, planning_state.CHECK_RECORD_SHAPE)
    assert len(details) == 1
    assert "batch_parent" in details[0]
    assert "quote" in details[0]


def test_a_parent_side_member_list_is_not_a_field(
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """No second store: a ``children`` key is unknown and never typed."""
    root = _repository(tmp_path, task=_task(children=["011"]))
    findings: list[Any] = []
    records = planning_state.load_tasks(root, findings)
    unknown = _details(findings, planning_state.CHECK_UNKNOWN_FIELD)
    assert len(unknown) == 1
    assert "'children'" in unknown[0]
    assert records[0].legacy["children"] == ["011"]
    assert not hasattr(records[0], "children")


def test_children_of_derives_membership_from_the_child_alone(
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """Membership is the child's reference; the parent stores no member list."""
    root = _task_repository(
        tmp_path,
        [
            _batch(id="010"),
            _member("011", "010"),
            _member("012", "010", objective=["OBJ-002"]),
        ],
    )
    corpus = planning_state.load_corpus(root)
    parent = next(task for task in corpus.tasks if task.id == "010")
    assert [task.id for task in corpus.children_of("010")] == ["011", "012"]
    assert corpus.children_of("011") == ()
    assert not hasattr(parent, "children")


def test_batch_context_round_trips_and_appends(
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """The context persists, reloads, and an append leaves the first entry intact."""
    context: dict[str, Any] = {
        "objectives": ["OBJ-001"],
        "constraints": ["One implementor at a time."],
        "updates": [{"revision": "05d2e26", "note": "the first shared decision"}],
    }
    root = _repository(tmp_path, task=_task(type="batch", batch_context=context))
    records = planning_state.load_tasks(root)
    assert records[0].batch_context.objectives == ("OBJ-001",)
    assert [update.note for update in records[0].batch_context.updates] == [
        "the first shared decision"
    ]

    context["updates"].append({
        "revision": "472886e8",
        "note": "the second shared decision",
    })
    root = _repository(
        tmp_path / "second",
        task=_task(type="batch", batch_context=context),
    )
    records = planning_state.load_tasks(root)
    updates = records[0].batch_context.updates
    assert [update.revision for update in updates] == ["05d2e26", "472886e8"]
    assert updates[0].note == "the first shared decision"
    assert updates[1].note == "the second shared decision"


# ---------------------------------------------------------------------------
# Layer 5: the criterion-replacement amendment (task 416)
# ---------------------------------------------------------------------------


def _amendment_failure(
    planning_state: types.ModuleType,
    tmp_path: Path,
    amendments: list[dict[str, Any]],
) -> str:
    """Return the one objective-shape refusal a ledger with ``amendments`` reports."""
    root = _repository(
        tmp_path,
        objectives={"objectives": [_objective(amendments=amendments)]},
    )
    details = _objective_findings(planning_state, root)
    assert len(details) == 1, details
    return details[0]


def _objective_with(
    planning_state: types.ModuleType,
    amendments: list[dict[str, Any]],
) -> Any:
    """Return the validated objective that carries ``amendments`` in memory."""
    return planning_state.ObjectiveRecord.model_validate(
        _objective(amendments=amendments)
    )


def test_a_legacy_amendment_is_a_scope_authorisation(
    planning_state: types.ModuleType,
) -> None:
    """The two live amendment shapes keep their four fields and gain no kind."""
    for field_name in ("accepts_when", "criteria"):
        amendment = planning_state.AmendmentRecord.model_validate(
            _amendment(field=field_name)
        )
        assert amendment.kind is None
        assert amendment.state is None
        assert amendment.is_replacement is False
        assert amendment.model_dump(exclude_none=True) == {
            "actor": "tech-lead",
            "date": date(2026, 12, 12),
            "rationale": "Scope reduced until the dependency lands.",
            "field": field_name,
        }


def test_a_replacement_with_every_fact_validates(
    planning_state: types.ModuleType,
) -> None:
    """A replacement is its own kind and carries no ``field``."""
    amendment = planning_state.AmendmentRecord.model_validate(_replacement())
    assert amendment.kind == "replacement"
    assert amendment.state == "approved"
    assert amendment.criterion == "C1"
    assert amendment.replacement == (
        "One criterion the objective is accepted against, revised."
    )
    assert amendment.classification == "clarifies"
    assert amendment.authority == "AM-1"
    assert amendment.field is None
    assert amendment.is_replacement is True


def test_replacement_without_its_criterion_is_refused(
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A replacement text with no criterion id is refused before it is recorded."""
    detail = _amendment_failure(
        planning_state,
        tmp_path,
        [_replacement(criterion=None)],
    )
    assert "'replacement' is present without 'criterion'" in detail
    assert "next:" in detail


def test_criterion_without_its_replacement_text_is_refused(
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A named criterion with no text is refused rather than stored as a no-op."""
    detail = _amendment_failure(
        planning_state,
        tmp_path,
        [_replacement(replacement=None)],
    )
    assert "criterion 'C1'" in detail
    assert "without a 'replacement' text" in detail
    assert "next:" in detail


def test_replacement_without_classification_is_refused(
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """The classification is not optional: a change without one is unreviewable."""
    detail = _amendment_failure(
        planning_state,
        tmp_path,
        [_replacement(classification=None)],
    )
    assert "requires classification" in detail
    assert "next:" in detail


def test_replacement_without_authority_is_refused(
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """The approving authority is not optional either."""
    detail = _amendment_failure(
        planning_state,
        tmp_path,
        [_replacement(authority=None)],
    )
    assert "requires authority" in detail
    assert "next:" in detail


def test_replacement_naming_an_undeclared_criterion_is_refused(
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """Referential integrity: the criterion must exist on the owning objective."""
    detail = _amendment_failure(
        planning_state,
        tmp_path,
        [_replacement(criterion="C9")],
    )
    assert "OBJ-001" in detail
    assert "'C9'" in detail
    assert "no such criterion" in detail
    assert "next:" in detail


def test_replacement_carrying_a_field_is_refused(
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """One field keeps one meaning: a replacement never overloads ``field``."""
    detail = _amendment_failure(
        planning_state,
        tmp_path,
        [_replacement(field="criteria")],
    )
    assert "also carries 'field'" in detail
    assert "one field carries one meaning" in detail
    assert "next:" in detail


def test_weakening_approved_by_a_validator_is_refused(
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """Only the maintainer may approve a weakening, whatever instrument it cites."""
    detail = _amendment_failure(
        planning_state,
        tmp_path,
        [_replacement(classification="weakens")],
    )
    assert "weakens" in detail
    assert "maintainer" in detail
    assert "'validator'" in detail
    assert "next:" in detail


def test_weakening_approved_by_the_maintainer_validates(
    planning_state: types.ModuleType,
) -> None:
    """A maintainer-approved weakening cites its instrument and is admissible."""
    record = _objective_with(
        planning_state,
        [
            _replacement(
                classification="weakens",
                authority="AM-1",
                approved_by="maintainer",
            )
        ],
    )
    amendment = record.amendments[0]
    assert amendment.classification == "weakens"
    assert amendment.authority == "AM-1"
    assert amendment.approved_by == "maintainer"


def test_a_role_written_in_the_instrument_authorises_nothing(
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """Negative control: ``authority: maintainer`` is a citation, not an approval."""
    detail = _amendment_failure(
        planning_state,
        tmp_path,
        [
            _replacement(
                classification="weakens",
                authority="maintainer",
                approved_by="validator",
            )
        ],
    )
    assert "maintainer" in detail
    assert "'validator'" in detail
    assert "next:" in detail


def test_the_loader_follows_the_one_authority_policy(
    planning_state: types.ModuleType,
    planning_authority_module: types.ModuleType,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The loader decides no role itself: it asks the leaf policy and follows it."""
    accepted = planning_state.AmendmentRecord.model_validate(_replacement())
    assert accepted.authority == "AM-1"
    monkeypatch.setattr(
        planning_authority_module,
        "may_approve",
        lambda *arguments: "the policy refused this role",
    )
    with pytest.raises(ValueError) as caught:
        planning_state.AmendmentRecord.model_validate(_replacement())
    assert "the policy refused this role" in str(caught.value)


#: The four change classes, read at each site with both approving roles. ``True``
#: means the role may approve that class.
CHANGE_CLASS_MATRIX = (
    ("inside-approved-scope", "validator", True),
    ("inside-approved-scope", "maintainer", True),
    ("product-intent", "validator", False),
    ("product-intent", "maintainer", True),
    ("mandatory-scope-expansion", "validator", False),
    ("mandatory-scope-expansion", "maintainer", True),
    ("obligation-removal", "validator", False),
    ("obligation-removal", "maintainer", True),
)


def test_a_replacement_records_the_change_class_it_belongs_to(
    planning_state: types.ModuleType,
    planning_authority_module: types.ModuleType,
) -> None:
    """The class is its own field, and an entry without one keeps the compatibility default."""
    recorded = planning_state.AmendmentRecord.model_validate(
        _replacement(
            change_class=planning_authority_module.OBLIGATION_REMOVAL,
            approved_by="maintainer",
        )
    )
    assert recorded.change_class == "obligation-removal"
    assert recorded.resolved_change_class == "obligation-removal"
    assert recorded.field is None
    assert recorded.kind == "replacement"

    legacy = planning_state.AmendmentRecord.model_validate(_replacement())
    assert legacy.change_class is None
    assert legacy.resolved_change_class == planning_authority_module.INSIDE_SCOPE
    assert "change_class" not in legacy.model_dump(exclude_none=True)


def test_a_change_class_outside_the_vocabulary_is_refused(
    planning_state: types.ModuleType,
    planning_authority_module: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A value the policy does not name is refused, never mapped to a class."""
    detail = _amendment_failure(
        planning_state,
        tmp_path,
        [_replacement(change_class="obligation-removed")],
    )
    assert "'change_class'" in detail
    for value in sorted(planning_authority_module.CHANGE_CLASSES):
        assert f"'{value}'" in detail
    assert "next:" in detail


@pytest.mark.parametrize(("change_class", "approver", "clears"), CHANGE_CLASS_MATRIX)
def test_each_recorded_change_class_resolves_through_the_one_matrix(
    planning_state: types.ModuleType,
    change_class: str,
    approver: str,
    clears: bool,
    tmp_path: Path,
) -> None:
    """Every class is read from the record and decided by the one leaf matrix."""
    amendment = _replacement(change_class=change_class, approved_by=approver)
    if clears:
        record = _objective_with(planning_state, [amendment])
        assert record.amendments[0].resolved_change_class == change_class
        return
    detail = _amendment_failure(planning_state, tmp_path, [amendment])
    assert change_class in detail
    assert f"'{approver}'" in detail
    assert "maintainer" in detail
    assert "next:" in detail


def test_a_clarifies_that_removes_an_obligation_is_refused_at_load(
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """Negative control: the recorded class, not the label, decides the approver.

    ``authority: maintainer`` is a citation and authorises nothing, so the same
    record is refused for the validator and clear for the maintainer.
    """
    refused = _replacement(
        classification="clarifies",
        change_class="obligation-removal",
        authority="maintainer",
        approved_by="validator",
    )
    detail = _amendment_failure(planning_state, tmp_path, [refused])
    assert "obligation-removal" in detail
    assert "'validator'" in detail
    assert "maintainer" in detail
    assert "next:" in detail

    cleared = _objective_with(
        planning_state,
        [{**refused, "approved_by": "maintainer"}],
    )
    amendment = cleared.amendments[0]
    assert amendment.classification == "clarifies"
    assert amendment.resolved_change_class == "obligation-removal"
    assert amendment.approved_by == "maintainer"


def test_a_scope_amendment_carrying_a_change_class_is_refused(
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """The class belongs to a replacement: recording one never turns scope into it."""
    detail = _amendment_failure(
        planning_state,
        tmp_path,
        [_amendment(change_class="obligation-removal")],
    )
    assert "change_class" in detail
    assert "only to a replacement" in detail
    assert "next:" in detail


def test_replacement_stored_as_a_scope_reduction_is_refused(
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A replacement that hides behind ``kind: scope`` is refused, not reinterpreted."""
    detail = _amendment_failure(
        planning_state,
        tmp_path,
        [_amendment(kind="scope", criterion="C1", replacement="Revised text.")],
    )
    assert "its own kind" in detail
    assert "next:" in detail


def test_legacy_entry_carrying_a_classification_is_refused(
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """An absent kind means scope, so it cannot carry a replacement fact either."""
    detail = _amendment_failure(
        planning_state,
        tmp_path,
        [_amendment(classification="clarifies")],
    )
    assert "classification" in detail
    assert "its own kind" in detail


def test_scope_amendment_without_a_field_is_refused(
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A scope authorisation names the field it authorises."""
    detail = _amendment_failure(planning_state, tmp_path, [_amendment(field=None)])
    assert "requires 'field'" in detail
    assert "next:" in detail


def test_empty_replacement_text_is_refused(
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """Whitespace is not a statement."""
    detail = _amendment_failure(
        planning_state,
        tmp_path,
        [_replacement(replacement="   \n  ")],
    )
    assert "the replacement text is empty" in detail
    assert "next:" in detail


def test_duplicate_replacements_of_one_criterion_are_refused(
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """An ambiguous history is refused instead of one entry being picked."""
    detail = _amendment_failure(
        planning_state,
        tmp_path,
        [_replacement(), _replacement(replacement="A second text.")],
    )
    assert "OBJ-001" in detail
    assert "criterion 'C1'" in detail
    assert "ambiguous" in detail
    assert "next:" in detail


def test_approved_replacement_needs_the_approval_facts(
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """An approval is an act: it names who approved the entry and when."""
    detail = _amendment_failure(
        planning_state,
        tmp_path,
        [_replacement(approved_by=None, approved_at=None)],
    )
    assert "'approved_by'" in detail
    assert "'approved_at'" in detail
    assert "next:" in detail


def test_proposed_replacement_carries_no_approval(
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A proposal cannot claim the approval it has not received."""
    detail = _amendment_failure(
        planning_state,
        tmp_path,
        [_replacement(state="proposed")],
    )
    assert "carries no approval" in detail
    assert "next:" in detail


def test_the_last_replacement_is_effective_and_the_admitted_text_is_unchanged(
    planning_state: types.ModuleType,
) -> None:
    """The derivation keeps the admitted promise and returns the last revision."""
    record = _objective_with(
        planning_state,
        [
            _amendment(),
            _replacement(replacement="The first revised statement."),
            _replacement(
                replacement="The second revised statement.",
                rationale="A later rationale.",
            ),
        ],
    )
    text = record.effective_criterion("C1")
    assert text.criterion == "C1"
    assert text.admitted == "One criterion the objective is accepted against."
    assert text.effective == "The second revised statement."
    assert text.amended is True
    assert [item.replacement for item in text.replacements] == [
        "The first revised statement.",
        "The second revised statement.",
    ]
    assert record.criteria[0].statement == text.admitted


def test_replacements_sharing_a_date_are_ordered_by_the_ledger(
    planning_state: types.ModuleType,
) -> None:
    """List order decides, never the date: two amendments may share one."""
    record = _objective_with(
        planning_state,
        [
            _replacement(replacement="Earlier text."),
            _replacement(replacement="Later text.", rationale="A later rationale."),
        ],
    )
    assert record.amendments[0].date == record.amendments[1].date
    assert record.effective_criterion("C1").effective == "Later text."


def test_a_proposed_replacement_does_not_move_the_effective_text(
    planning_state: types.ModuleType,
) -> None:
    """A proposal is recorded but is not effective until it is approved."""
    record = _objective_with(
        planning_state,
        [_replacement(state="proposed", approved_by=None, approved_at=None)],
    )
    text = record.effective_criterion("C1")
    assert text.effective == text.admitted
    assert text.amended is False
    assert text.replacements == ()


def test_no_replacement_returns_the_admitted_text_and_its_fingerprint(
    planning_state: types.ModuleType,
) -> None:
    """An unchanged criterion derives exactly as it did before this schema."""
    record = _objective_with(planning_state, [_amendment()])
    text = record.effective_criterion("C1")
    assert text.effective == text.admitted
    assert text.fingerprint == planning_state.criterion_fingerprint(text.admitted)
    assert text.amended is False


def test_the_derivation_refuses_a_criterion_the_objective_does_not_declare(
    planning_state: types.ModuleType,
) -> None:
    """The one derivation cannot answer for a criterion that does not exist."""
    record = _objective_with(planning_state, [])
    with pytest.raises(LookupError):
        record.effective_criterion("C9")


def test_the_fingerprint_collapses_whitespace_and_follows_the_text(
    planning_state: types.ModuleType,
) -> None:
    """The fingerprint is a pure function of the normalised effective text."""
    fingerprint = planning_state.criterion_fingerprint
    assert fingerprint("One  criterion\nhere.") == fingerprint(" One criterion here. ")
    assert fingerprint("caf\u00e9") == fingerprint("cafe\u0301")
    assert fingerprint("One criterion here.") != fingerprint("One criterion here!")
    assert len(fingerprint("anything")) == planning_state.FINGERPRINT_LENGTH


def test_the_fingerprint_survives_a_re_serialised_ledger(
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """Reordering and re-serialising the history cannot move a content value."""
    root = _repository(
        tmp_path,
        objectives={"objectives": [_objective(amendments=[_replacement()])]},
    )
    findings: list[Any] = []
    ledger = planning_state.load_objectives(root, findings)
    assert findings == []
    objective = ledger.objectives[0]
    before = objective.effective_criterion("C1")

    again = tmp_path / "again"
    _write(
        again,
        OBJECTIVES_PATH,
        _dump({
            "version": 1,
            "objectives": [objective.model_dump(exclude_none=True)],
        }),
    )
    after = (
        planning_state.load_objectives(again).objectives[0].effective_criterion("C1")
    )
    assert after.effective == before.effective
    assert after.admitted == before.admitted
    assert after.fingerprint == before.fingerprint


def test_the_fingerprint_changes_when_the_effective_text_changes(
    planning_state: types.ModuleType,
) -> None:
    """A different revision is a different content value."""
    first = _objective_with(planning_state, [_replacement()])
    second = _objective_with(
        planning_state,
        [_replacement(replacement="A different statement.")],
    )
    assert (
        first.effective_criterion("C1").fingerprint
        != second.effective_criterion("C1").fingerprint
    )


# ---------------------------------------------------------------------------
# Layer 6 - the strict milestone acceptance claim (425)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("claim", "kind"),
    [
        ({"evidence": "docs/roadmap/r-pwf.md"}, "dict"),
        (["C2 · a claim YAML read as a list item"], "list"),
        (42, "int"),
        (None, "NoneType"),
    ],
)
def test_a_non_text_claim_is_refused_with_the_milestone_and_position(
    planning_state: types.ModuleType,
    tmp_path: Path,
    claim: Any,
    kind: str,
) -> None:
    """A mapping, a list, a number and null are each one FAIL, never text."""
    root = _repository(
        tmp_path,
        registry={
            "milestones": [
                _milestone(accepts_when=["C1 · a text claim", claim]),
            ],
        },
    )
    detail = _single_refusal(
        _findings(planning_state, root),
        planning_state.CHECK_CLAIM_SHAPE,
    )
    assert "PWF-01" in detail
    assert "claim 2" in detail
    assert kind in detail
    assert "quote the claim as text; a mapping is not a claim" in detail


def test_the_offending_value_is_never_echoed(
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """The refusal names the shape, never the content it destroyed."""
    root = _repository(
        tmp_path,
        registry={
            "milestones": [
                _milestone(accepts_when=[{"claim_text": "secret requirement"}]),
            ],
        },
    )
    detail = _single_refusal(
        _findings(planning_state, root),
        planning_state.CHECK_CLAIM_SHAPE,
    )
    assert "secret requirement" not in detail
    assert "claim_text" not in detail


def test_a_quoted_string_claim_passes(
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A text list is a claim list: no finding, order preserved."""
    root = _repository(
        tmp_path,
        registry={
            "milestones": [
                _milestone(accepts_when=["C1 · first", "C2 · second"]),
            ],
        },
    )
    findings = _findings(planning_state, root)
    assert _details(findings, planning_state.CHECK_CLAIM_SHAPE) == []
    row = planning_state.load_registry(root, []).milestones[0]
    assert row.accepts_when == ("C1 · first", "C2 · second")


def test_a_refused_claim_leaves_the_milestone_row_loaded(
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """The bad claim is a finding, not a dropped row: no unknown-milestone cascade."""
    root = _repository(
        tmp_path,
        registry={
            "milestones": [
                _milestone(
                    accepts_when=["C1 · kept", {"lost": "claim"}, "C3 · kept too"],
                ),
            ],
        },
        task=_task(roadmap_milestone="PWF-01", objective=["OBJ-001"]),
    )
    corpus = planning_state.load_corpus(root)
    assert corpus.registry is not None
    row = corpus.registry.milestones[0]
    assert row.id == "PWF-01"
    assert row.accepts_when == ("C1 · kept", "C3 · kept too")
    assert row.title == "Outcome-driven planning workflow"
    assert row.status == "in-progress"
    # The task keeps its milestone, so nothing downstream reports an unknown
    # milestone: the one failure is the claim shape, named by id and position.
    assert [task.roadmap_milestone for task in corpus.tasks] == ["PWF-01"]
    failures = corpus.failures
    assert [finding.check for finding in failures] == [
        planning_state.CHECK_CLAIM_SHAPE,
    ]
    assert "PWF-01" in failures[0].detail
    assert "claim 2" in failures[0].detail


def test_the_strict_claim_type_refuses_a_non_text_item_directly(
    planning_state: types.ModuleType,
) -> None:
    """The model itself refuses the shape, so no other path can stringify it."""
    with pytest.raises(ValueError, match="claim 2"):
        planning_state.MilestoneRecord.model_validate(
            _milestone(accepts_when=["C1 · a text claim", {"mapped": "claim"}]),
        )


def test_the_other_texts_consumers_keep_their_coercion(
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A genuine string list and a scalar normalize exactly as before."""
    root = _task_repository(
        tmp_path,
        [
            _task(
                acceptance_criteria=["A criterion.", 7],
                out_of_scope="One string is one item.",
            ),
        ],
    )
    record = planning_state.load_tasks(root, [])[0]
    assert record.acceptance_criteria == ("A criterion.", "7")
    assert record.out_of_scope == ("One string is one item.",)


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


def test_the_live_r08_replacement_keeps_the_unchanged_scope_class(
    planning_state: types.ModuleType,
    planning_authority_module: types.ModuleType,
) -> None:
    """The approved replacement written before the field keeps today's meaning.

    ``OBJ-001/C8`` carries no ``change_class``, so it resolves to the
    unchanged-scope class and its effective text is the recorded replacement -
    the compatibility rule is what keeps an accepted milestone's evidence valid.
    """
    corpus = planning_state.load_corpus(_REPO_ROOT)
    objective = corpus.objective("OBJ-001")
    assert objective is not None
    text = objective.effective_criterion("C8")
    amendment = text.replacements[-1]
    assert amendment.change_class is None
    assert amendment.resolved_change_class == planning_authority_module.INSIDE_SCOPE
    assert amendment.classification == "clarifies"
    assert amendment.approved_by == "product-owner"
    assert text.effective == amendment.replacement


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

    ``review_by`` is optional on ``MilestoneRecord``: upstream's accepted
    ``PERF-01`` carries no review date, so every date that is present is a
    parsed ``date`` and at least one milestone still carries one, which proves
    YAML date parsing without requiring an optional field.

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
    present_dates = [
        row.review_by for row in registry.milestones if row.review_by is not None
    ]
    assert present_dates
    assert all(isinstance(review_by, date) for review_by in present_dates)
    current = [
        row
        for row in registry.milestones
        if row.status in {"planned", "in-progress", "blocked"}
    ]
    assert current
    for row in current:
        assert isinstance(row.review_by, date), row.id
    claims = [claim for row in registry.milestones for claim in row.accepts_when]
    assert claims
    assert all(isinstance(claim, str) for claim in claims)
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


def test_the_live_registry_reports_no_claim_shape_finding(
    planning_state: types.ModuleType,
) -> None:
    """The strict claim refusal has no live instance: 419 quoted every claim first."""
    findings: list[Any] = []
    planning_state.load_registry(_REPO_ROOT, findings)
    assert _details(findings, planning_state.CHECK_CLAIM_SHAPE) == []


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


def test_live_corpus_holds_no_batch_and_keeps_its_tolerated_warnings(
    planning_state: types.ModuleType,
) -> None:
    """The batch schema is silent on the live corpus and narrows no tolerance.

    The compatibility window's control: no live record is a member, no batch
    refusal class fires, every declared ``type`` is inside the closed
    vocabulary, and each record missing ``type`` or ``priority`` keeps exactly
    one ``schema-missing-field`` warning instead of gaining a second finding or
    a refused record.
    """
    corpus = planning_state.load_corpus(_REPO_ROOT)
    assert corpus.failures == ()
    assert [task.id for task in corpus.tasks if task.batch_parent is not None] == []
    assert [task.id for task in corpus.tasks if task.batch_context is not None] == []

    firing = {finding.check for finding in corpus.findings}
    batch_classes = {
        getattr(planning_state, name)
        for name in dir(planning_state)
        if name.startswith("CHECK_BATCH_")
    }
    assert len(batch_classes) == 10
    assert not firing & batch_classes

    assert {
        task.type for task in corpus.tasks if task.type
    } <= planning_state.TASK_TYPES
    assert planning_state.CHECK_TASK_TYPE not in firing

    missing = [
        finding
        for finding in corpus.findings
        if finding.check == planning_state.CHECK_MISSING_FIELD
    ]
    absent = [
        task for task in corpus.tasks if task.type is None or task.priority is None
    ]
    assert absent
    assert len(missing) == len(absent)
    for task in absent:
        assert any(task.source_path in finding.detail for finding in missing)


def test_live_task_365_keeps_its_two_objectives(
    planning_state: types.ModuleType,
) -> None:
    """The only live multi-objective record is not a member and is untouched."""
    corpus = planning_state.load_corpus(_REPO_ROOT)
    record = next(task for task in corpus.tasks if task.id == "365")
    assert record.objective == ("OBJ-007", "OBJ-011")
    assert record.batch_parent is None
    assert corpus.children_of("365") == ()
    assert any(task.id == "365" for task in corpus.members("OBJ-007"))
    assert any(task.id == "365" for task in corpus.members("OBJ-011"))
    assert [finding for finding in corpus.findings if "365" in finding.detail] == []


def test_the_live_ledger_keeps_its_two_legacy_amendments(
    planning_state: types.ModuleType,
) -> None:
    """The pre-schema amendments load unchanged: two entries, four fields each.

    Deliberately growth-tolerant, like the ledger test above: an appended
    replacement is lawful, and so is a ``field: state`` reopen carrying
    ``prior_result`` - the retained outcome of an objective that returned to
    ``active`` - so the count pinned here is the count of *pre-schema* entries,
    which this schema must never gain, rewrite or reinterpret: non-replacement
    entries that carry no retained result (``AM-1``).
    """
    findings: list[Any] = []
    ledger = planning_state.load_objectives(_REPO_ROOT, findings)
    assert findings == []
    amendments = [
        amendment
        for objective in ledger.objectives
        for amendment in objective.amendments
    ]
    pre_schema = [
        amendment
        for amendment in amendments
        if not amendment.is_replacement and amendment.prior_result is None
    ]
    assert len(pre_schema) == 2
    assert {(item.actor, item.field) for item in pre_schema} == {
        ("product-owner", "accepts_when"),
        ("planner", "criteria"),
    }
    for amendment in pre_schema:
        assert amendment.kind is None
        assert set(amendment.model_dump(exclude_none=True)) == {
            "actor",
            "date",
            "rationale",
            "field",
        }
    seeded = next(
        objective for objective in ledger.objectives if objective.id == "OBJ-001"
    )
    unamended = seeded.effective_criterion("C1")
    assert unamended.effective == unamended.admitted
    assert unamended.amended is False


def test_the_live_c8_amendment_keeps_the_instrument_apart_from_the_role(
    planning_state: types.ModuleType,
) -> None:
    """The live replacement cites ``EB-1`` as its instrument and a role as its approver."""
    corpus = planning_state.load_corpus(_REPO_ROOT)
    objective = corpus.objective("OBJ-001")
    assert objective is not None
    replacement = objective.effective_criterion("C8").replacements[-1]
    assert replacement.criterion == "C8"
    assert replacement.classification == "clarifies"
    assert replacement.authority == "EB-1"
    assert replacement.approved_by == "product-owner"


# ---------------------------------------------------------------------------
# Layer 6: evidence bound to the effective criterion (task 417)
# ---------------------------------------------------------------------------

_ADMITTED = "One criterion the objective is accepted against."


def _achieved_objective(
    *,
    fingerprint: str | None = None,
    amendments: list[dict[str, Any]] | None = None,
    evidence: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Return one achieved objective carrying ``evidence`` for its single ``C1``.

    ``evidence`` replaces the generated row verbatim, so a fixture can place a
    stale row beside a revalidation or omit the fingerprint of a legacy row.
    """
    rows = evidence
    if rows is None:
        row: dict[str, Any] = {
            "criterion": "C1",
            "path": "evidence/proof.txt",
            "revision": "abc1234",
            "observed": "the proof ran",
        }
        if fingerprint is not None:
            row["criterion_fingerprint"] = fingerprint
        rows = [row]
    return _objective(
        state="achieved",
        amendments=[] if amendments is None else amendments,
        result={"summary": "proven", "evidence": rows},
        disposition={
            "decided_by": "validator",
            "decided_at": date(2026, 12, 12),
            "rationale": "Every criterion is evidenced.",
        },
    )


def test_an_evidence_record_without_a_fingerprint_keeps_its_four_fields(
    planning_state: types.ModuleType,
) -> None:
    """A legacy proof validates; the fingerprint is optional and absent."""
    record = planning_state.EvidenceRecord.model_validate({
        "criterion": "C1",
        "path": "evidence/proof.txt",
        "revision": "abc1234",
        "observed": "the proof ran",
    })
    assert record.criterion_fingerprint is None
    assert set(record.model_dump(exclude_none=True)) == {
        "criterion",
        "path",
        "revision",
        "observed",
    }


def test_reserialising_the_ledger_never_moves_an_evidence_fingerprint(
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A content fingerprint is recomputable, so a re-serialised row keeps it."""
    fingerprint = planning_state.criterion_fingerprint(_ADMITTED)
    root = _repository(
        tmp_path,
        objectives={"objectives": [_achieved_objective(fingerprint=fingerprint)]},
    )
    ledger = planning_state.load_objectives(root, [])
    before = ledger.objectives[0].result.evidence[0].criterion_fingerprint

    again = tmp_path / "again"
    _write(
        again,
        OBJECTIVES_PATH,
        _dump({
            "version": 1,
            "objectives": [ledger.objectives[0].model_dump(exclude_none=True)],
        }),
    )
    after = (
        planning_state
        .load_objectives(again, [])
        .objectives[0]
        .result.evidence[0]
        .criterion_fingerprint
    )
    assert before == fingerprint
    assert after == fingerprint


def test_a_stale_evidence_row_loads_and_warns_without_failing(
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """Staleness is a warning, never a load refusal: the objective still loads."""
    objective = _achieved_objective(
        fingerprint=planning_state.criterion_fingerprint(_ADMITTED),
        amendments=[_replacement()],
    )
    root = _repository(tmp_path, objectives={"objectives": [objective]})

    findings = _findings(planning_state, root)

    assert not [item for item in findings if item.level == planning_state.LEVEL_FAIL]
    stale = _details(findings, planning_state.CHECK_STALE_EVIDENCE)
    assert len(stale) == 1
    assert "OBJ-001/C1" in stale[0]
    assert "no longer proves" in stale[0]
    assert "next:" in stale[0]

    corpus = planning_state.load_corpus(root)
    assert corpus.objectives is not None
    assert any(objective.id == "OBJ-001" for objective in corpus.objectives.objectives)


def test_a_fingerprint_less_row_on_an_unchanged_criterion_does_not_warn(
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A legacy row proves its unchanged criterion with no stale warning."""
    root = _repository(
        tmp_path,
        objectives={"objectives": [_achieved_objective(fingerprint=None)]},
    )
    findings = _findings(planning_state, root)
    assert _details(findings, planning_state.CHECK_STALE_EVIDENCE) == []


def test_a_fingerprint_less_row_on_an_amended_criterion_warns_stale(
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A legacy row cannot prove an amended criterion, whenever it was written."""
    root = _repository(
        tmp_path,
        objectives={
            "objectives": [
                _achieved_objective(
                    fingerprint=None,
                    amendments=[_replacement()],
                )
            ]
        },
    )
    stale = _details(
        _findings(planning_state, root), planning_state.CHECK_STALE_EVIDENCE
    )
    assert len(stale) == 1
    assert "no fingerprint" in stale[0]


def test_a_matching_fingerprint_on_an_amended_criterion_does_not_warn(
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A row stamped with the effective text proves the amended criterion."""
    effective = "One criterion the objective is accepted against, revised."
    root = _repository(
        tmp_path,
        objectives={
            "objectives": [
                _achieved_objective(
                    fingerprint=planning_state.criterion_fingerprint(effective),
                    amendments=[_replacement(replacement=effective)],
                )
            ]
        },
    )
    findings = _findings(planning_state, root)
    assert _details(findings, planning_state.CHECK_STALE_EVIDENCE) == []


def test_only_the_stale_row_warns_when_a_revalidation_sits_beside_it(
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """Append-only history: the stale row is reported, the revalidation proves."""
    effective = "One criterion the objective is accepted against, revised."
    evidence = [
        {
            "criterion": "C1",
            "path": "evidence/old.txt",
            "revision": "old1234",
            "observed": "the old proof",
            "criterion_fingerprint": planning_state.criterion_fingerprint(_ADMITTED),
        },
        {
            "criterion": "C1",
            "path": "evidence/proof.txt",
            "revision": "new5678",
            "observed": "the revalidated proof",
            "criterion_fingerprint": planning_state.criterion_fingerprint(effective),
        },
    ]
    root = _repository(
        tmp_path,
        objectives={
            "objectives": [
                _achieved_objective(
                    evidence=evidence,
                    amendments=[_replacement(replacement=effective)],
                )
            ]
        },
    )
    stale = _details(
        _findings(planning_state, root), planning_state.CHECK_STALE_EVIDENCE
    )
    assert len(stale) == 1
    assert "evidence/old.txt" in stale[0]


def test_the_live_corpus_reports_no_stale_evidence(
    planning_state: types.ModuleType,
) -> None:
    """No live objective carries a result, so the binding adds no finding."""
    corpus = planning_state.load_corpus(_REPO_ROOT)
    assert corpus.failures == ()
    assert [
        finding
        for finding in corpus.findings
        if finding.check == planning_state.CHECK_STALE_EVIDENCE
    ] == []
