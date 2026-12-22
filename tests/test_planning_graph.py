"""Contract tests for the shared readiness and integrity engine.

The module under test is ``.ai/tools/planning_graph.py``. ``.ai/tools`` is put on
``sys.path`` so the sibling imports resolve, and each module is registered in
``sys.modules`` before ``exec_module`` - a dataclass resolves its module by name,
the requirement ``tests/test_planning_state.py`` records. Every fixture is a
miniature repository under ``tmp_path``: a registry, an objective ledger, a task
queue and an archive of receipts. No application module is imported, so the
suite runs on a host without ``libmagic``.

The negative cases are the deliverable. A readiness rule that has only seen
valid input is unproven, so the fixtures reproduce every invalid edge the engine
must refuse - dangling, self, cyclic, ambiguous legacy, cancelled and superseded
prerequisites, a retired id with and without a receipt - plus a stranded
objective beside a healthy sibling, a stale placeholder, an overdue deferral, a
research task that releases nothing until its verdict is recorded, and the live
corpus rows the task names by id.

The execution-batch layer (task 407) adds the second question: one batch is one
dispatchable parent, its members are ordered inside it, and a parent and its own
member never schedule each other. Its fixtures prove that a member is never in
the global list, that a request for a member resolves to its parent, that a
pending parent starts nothing while an executing one does, that the four
scheduling refusals, the hierarchy and dependency cycles and a dead batch are
reported with their paths, and that a batch-free corpus still renders exactly the
Now block it rendered before.
"""

from __future__ import annotations

import hashlib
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
TOOL_PATH = _TOOLS / "planning_graph.py"
STATE_PATH = _TOOLS / "planning_state.py"
ROADMAP_PATH = _TOOLS / "roadmap.py"

REGISTRY_PATH = ".ai/roadmap.yaml"
OBJECTIVES_PATH = ".ai/objectives.yaml"
ROADMAP_DOC = "docs/ROADMAP.md"
TRACK_DOC = "docs/roadmap/r-pwf.md"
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
    """Return the graph module under test, loaded over the canonical model."""
    return _load("planning_graph", TOOL_PATH)


@pytest.fixture(scope="module")
def roadmap(
    planning_state: types.ModuleType,
    planning_graph: types.ModuleType,
) -> types.ModuleType:
    """Return the roadmap CLI module, sharing the two loaded modules."""
    return _load("roadmap", ROADMAP_PATH)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


def _write(root: Path, relative: str, text: str) -> Path:
    """Write ``text`` at ``relative`` under ``root`` and return the path."""
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(textwrap.dedent(text).lstrip("\n"), encoding="utf-8")
    return path


def _dump(document: Any) -> str:
    """Return one YAML document as text, preserving the author's key order."""
    return yaml.safe_dump(document, sort_keys=False)


def _milestone(**overrides: Any) -> dict[str, Any]:
    """Return one registry milestone row."""
    record: dict[str, Any] = {
        "id": "M1",
        "track": "pwf",
        "title": "Milestone one",
        "status": "in-progress",
        "owner": "tech-lead",
        "review_by": date(2027, 1, 15),
        "accepts_when": ["One claim the milestone is accepted against"],
    }
    record.update(overrides)
    return record


def _objective(**overrides: Any) -> dict[str, Any]:
    """Return one objective in the canonical shape."""
    record: dict[str, Any] = {
        "id": "OBJ-001",
        "statement": "One durable objective.",
        "owner": "tech-lead",
        "milestone": "M1",
        "kind": "product",
        "scope": "The planning tooling.",
        "state": "active",
        "criteria": [
            {
                "id": "C1",
                "statement": "One criterion.",
                "mandatory": True,
                "requires_discovery": False,
            }
        ],
        "sources": [],
        "amendments": [],
    }
    record.update(overrides)
    return record


def _task(identifier: str, **overrides: Any) -> dict[str, Any]:
    """Return one task record in the live shape."""
    record: dict[str, Any] = {
        "id": identifier,
        "title": f"Task {identifier}",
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
    milestones: list[dict[str, Any]] | None = None,
    objectives: list[dict[str, Any]] | None = None,
    tasks: list[tuple[str, dict[str, Any]]] | None = None,
    receipts: str | None = None,
    roadmap_doc: bool = False,
) -> Path:
    """Build a miniature repository and return its root."""
    root = tmp_path / "repo"
    _write(
        root,
        REGISTRY_PATH,
        _dump({
            "version": 1,
            "updated": date(2026, 12, 11),
            "tracks": {"pwf": TRACK_DOC},
            "milestones": milestones if milestones is not None else [_milestone()],
        }),
    )
    _write(
        root,
        OBJECTIVES_PATH,
        _dump({
            "version": 1,
            "objectives": objectives if objectives is not None else [],
        }),
    )
    for queue, record in tasks or [("todo", _task("001"))]:
        name = f"{record['id']}-task.yaml"
        _write(root, f".ai/tasks/{queue}/{name}", _dump(record))
    if receipts is not None:
        _write(root, ARCHIVE_PATH, receipts)
    if roadmap_doc:
        _write(root, TRACK_DOC, "# M1\n\nMilestone one.\n")
        _write(
            root,
            ROADMAP_DOC,
            """# Roadmap

See [the track](roadmap/r-pwf.md).

## Now

<!-- BEGIN:now -->
<!-- END:now -->
""",
        )
    return root


def _graph(
    planning_state: types.ModuleType, planning_graph: types.ModuleType, root: Path
) -> Any:
    """Return the built graph of one fixture repository."""
    return planning_graph.build_graph(planning_state.load_corpus(root))


def _details(
    planning_graph: types.ModuleType,
    graph: Any,
    check: str,
) -> list[Any]:
    """Return the findings of one class."""
    return [
        finding
        for finding in planning_graph.integrity_findings(graph)
        if finding.check == check
    ]


def _receipt(
    identifier: str,
    outcome: str,
    *,
    milestone: str = "M2",
    replaced_by: str | None = None,
) -> str:
    """Return one archive file holding a single receipt."""
    replaced = f"    replaced_by: '{replaced_by}'\n" if replaced_by else ""
    return f"""```yaml
milestone: {milestone}
satisfied_at: b3eff308
tasks:
  - id: '{identifier}'
    outcome: {outcome}
{replaced}```"""


# ---------------------------------------------------------------------------
# Reference normalisation
# ---------------------------------------------------------------------------


def test_normalise_reference_collapses_every_legacy_form(
    planning_graph: types.ModuleType,
) -> None:
    """Bare, quoted, padded, prefixed and stem forms name one identity."""
    forms = [
        "28",
        "028",
        "'028'",
        '"028"',
        "TASK_028",
        "TASK-28",
        "task 28",
        "028-apply-approved-import-bounds_DONE.yaml",
        "028-apply-approved-import-bounds_DONE",
    ]
    assert {planning_graph.normalise_reference(form) for form in forms} == {"28"}
    for form in forms:
        once = planning_graph.normalise_reference(form)
        assert planning_graph.normalise_reference(once) == once


def test_non_numeric_references_stay_verbatim(
    planning_graph: types.ModuleType,
) -> None:
    """An id that is not a task number is neither guessed nor rewritten."""
    assert planning_graph.normalise_reference("OBJ-001") == "OBJ-001"
    assert planning_graph.normalise_reference("39d548f7") == "39d548f7"
    assert not planning_graph.is_task_reference("39d548f7")


def test_padded_cli_is_not_mistaken_for_a_task_reference(
    planning_graph: types.ModuleType,
) -> None:
    """A ``verifies`` entry that is evidence, not an id, is not a prerequisite."""
    assert not planning_graph.is_task_reference("a note about evidence")
    assert planning_graph.is_task_reference("TASK_28")
    assert planning_graph.is_task_reference("028-stem.yaml")


# ---------------------------------------------------------------------------
# Readiness from prerequisites and terminal outcomes
# ---------------------------------------------------------------------------


def test_delivered_prerequisite_makes_the_dependent_ready(
    planning_state: types.ModuleType,
    planning_graph: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A prerequisite in ``done/`` is a proof every dependent may rely on."""
    root = _repository(
        tmp_path,
        tasks=[
            ("done", _task("010", status="done")),
            ("todo", _task("011", depends_on=["010"])),
        ],
    )
    graph = _graph(planning_state, planning_graph, root)
    assert planning_graph.readiness(graph, "010").state == "completed"
    assert planning_graph.readiness(graph, "011").is_ready


def test_dangling_prerequisite_blocks_and_names_the_reference(
    planning_state: types.ModuleType,
    planning_graph: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A reference in neither queue and in no receipt is a named defect."""
    root = _repository(
        tmp_path,
        tasks=[("todo", _task("001", depends_on=["999"]))],
    )
    graph = _graph(planning_state, planning_graph, root)
    answer = planning_graph.readiness(graph, "001")
    assert answer.state == "blocked"
    assert "'999'" in answer.reasons[0]
    findings = _details(planning_graph, graph, "dependency")
    assert len(findings) == 1
    assert findings[0].subject == "001"
    assert findings[0].reference == "999"
    # The owner is read from the module's declared map instead of a task id
    # literal. This test used to expect ``"395"``; the cutover of task ``395``
    # deliberately moved ``dependency`` to the maintainer, because the
    # precondition defects it reconciles are the maintainer's decision. The
    # intended behaviour is that a finding carries whatever owner the class
    # declares, so the assertion follows the declaration and survives the next
    # lawful owner move.
    assert (
        findings[0].owner
        == planning_graph.PROMOTION_OWNERS[planning_graph.CHECK_DEPENDENCY]
    )
    assert "999" in findings[0].detail


def test_self_reference_is_refused(
    planning_state: types.ModuleType,
    planning_graph: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A task that depends on itself never becomes ready."""
    root = _repository(tmp_path, tasks=[("todo", _task("006", depends_on=["006"]))])
    graph = _graph(planning_state, planning_graph, root)
    answer = planning_graph.readiness(graph, "006")
    assert answer.state == "blocked"
    assert "depends on itself" in answer.reasons[0]
    findings = _details(planning_graph, graph, "dependency")
    assert findings[0].reference == "006"
    assert "depends on itself" in findings[0].detail


def test_cycle_is_reported_with_its_path(
    planning_state: types.ModuleType,
    planning_graph: types.ModuleType,
    tmp_path: Path,
) -> None:
    """Two tasks that require each other are blocked and the cycle is named."""
    root = _repository(
        tmp_path,
        tasks=[
            ("todo", _task("002", depends_on=["003"])),
            ("todo", _task("003", depends_on=["002"])),
        ],
    )
    graph = _graph(planning_state, planning_graph, root)
    assert planning_graph.readiness(graph, "002").state == "blocked"
    assert planning_graph.readiness(graph, "003").state == "blocked"
    findings = _details(planning_graph, graph, "dependency")
    assert len(findings) == 1
    assert "002 -> 003 -> 002" in findings[0].detail


def test_ambiguous_legacy_reference_is_refused(
    planning_state: types.ModuleType,
    planning_graph: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A derived form a number claims twice is refused, never guessed."""
    root = _repository(
        tmp_path,
        tasks=[
            ("todo", _task("028")),
            ("done", _task("28", status="done")),
            ("todo", _task("001", depends_on=["TASK_28"])),
        ],
    )
    graph = _graph(planning_state, planning_graph, root)
    answer = planning_graph.readiness(graph, "001")
    assert answer.state == "blocked"
    assert "ambiguous" in answer.reasons[0]
    findings = _details(planning_graph, graph, "dependency")
    assert findings[0].reference == "TASK_28"
    assert "'028'" in findings[0].detail and "'28'" in findings[0].detail


def test_cancelled_prerequisite_never_satisfies(
    planning_state: types.ModuleType,
    planning_graph: types.ModuleType,
    tmp_path: Path,
) -> None:
    """Even in ``done/``, a cancelled task releases nothing."""
    root = _repository(
        tmp_path,
        tasks=[
            ("done", _task("010", status="cancelled")),
            ("todo", _task("011", depends_on=["010"])),
        ],
    )
    graph = _graph(planning_state, planning_graph, root)
    answer = planning_graph.readiness(graph, "011")
    assert answer.state == "blocked"
    assert "cancelled" in answer.reasons[0]
    findings = _details(planning_graph, graph, "dependency")
    assert findings[0].reference == "010"
    assert "cancelled" in findings[0].detail


def test_superseded_prerequisite_follows_its_receipt_successor(
    planning_state: types.ModuleType,
    planning_graph: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A superseded id resolves through ``replaced_by`` to a delivered task."""
    root = _repository(
        tmp_path,
        tasks=[("todo", _task("020", depends_on=["010"]))],
        receipts=_receipt("010", "superseded", replaced_by="021"),
    )
    graph = _graph(planning_state, planning_graph, root)
    # The successor 021 does not exist yet, so the edge is refused.
    assert planning_graph.readiness(graph, "020").state == "blocked"
    _write(
        root,
        ".ai/tasks/done/021-task.yaml",
        _dump(_task("021", status="done")),
    )
    graph = _graph(planning_state, planning_graph, root)
    assert planning_graph.readiness(graph, "020").is_ready


def test_superseded_without_a_resolvable_successor_blocks(
    planning_state: types.ModuleType,
    planning_graph: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A supersession that names no successor is an explicit refusal."""
    root = _repository(
        tmp_path,
        tasks=[("todo", _task("020", depends_on=["010"]))],
        receipts=_receipt("010", "superseded", replaced_by="099"),
    )
    graph = _graph(planning_state, planning_graph, root)
    answer = planning_graph.readiness(graph, "020")
    assert answer.state == "blocked"
    assert "successor" in answer.reasons[0]


def test_retired_prerequisite_is_resolved_by_a_done_receipt(
    planning_state: types.ModuleType,
    planning_graph: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A retired id is satisfied only by a durable receipt that proves it."""
    without = _repository(
        tmp_path / "without",
        tasks=[("todo", _task("030", depends_on=["040"]))],
    )
    graph = _graph(planning_state, planning_graph, without)
    assert planning_graph.readiness(graph, "030").state == "blocked"

    with_receipt = _repository(
        tmp_path / "with",
        tasks=[("todo", _task("030", depends_on=["040"]))],
        receipts=_receipt("040", "done"),
    )
    graph = _graph(planning_state, planning_graph, with_receipt)
    assert planning_graph.readiness(graph, "030").is_ready


def test_cancelled_receipt_never_satisfies(
    planning_state: types.ModuleType,
    planning_graph: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A receipt with ``outcome: cancelled`` retires the id and proves nothing."""
    root = _repository(
        tmp_path,
        tasks=[("todo", _task("030", depends_on=["040"]))],
        receipts=_receipt("040", "cancelled"),
    )
    graph = _graph(planning_state, planning_graph, root)
    answer = planning_graph.readiness(graph, "030")
    assert answer.state == "blocked"
    assert "cancelled" in answer.reasons[0]


def test_cross_milestone_edge_resolves_and_is_derived(
    planning_state: types.ModuleType,
    planning_graph: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A prerequisite in another milestone resolves and stays visible."""
    root = _repository(
        tmp_path,
        milestones=[_milestone(), _milestone(id="M2", title="Milestone two")],
        tasks=[
            ("done", _task("005", status="done", roadmap_milestone="M2")),
            ("todo", _task("001", depends_on=["005"], roadmap_milestone="M1")),
        ],
    )
    graph = _graph(planning_state, planning_graph, root)
    assert planning_graph.readiness(graph, "001").is_ready
    edges = graph.prerequisites["001"]
    assert edges[0].target == "005"
    assert graph.tasks["005"].roadmap_milestone == "M2"


def test_independent_work_continues_beside_an_invalid_edge(
    planning_state: types.ModuleType,
    planning_graph: types.ModuleType,
    tmp_path: Path,
) -> None:
    """One broken edge never hides the work that can proceed."""
    root = _repository(
        tmp_path,
        tasks=[
            ("todo", _task("001", depends_on=["999"])),
            ("todo", _task("002")),
        ],
    )
    graph = _graph(planning_state, planning_graph, root)
    assert [record.id for record in planning_graph.ready_tasks(graph)] == ["002"]


def test_milestone_eligibility_gates_a_task(
    planning_state: types.ModuleType,
    planning_graph: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A blocked, closed or unknown milestone takes no new work."""
    blocked = _repository(
        tmp_path / "blocked",
        milestones=[_milestone(status="blocked", blocked_by="Maintainer input")],
        tasks=[("todo", _task("001", roadmap_milestone="M1"))],
    )
    graph = _graph(planning_state, planning_graph, blocked)
    assert planning_graph.readiness(graph, "001").state == "blocked"
    assert "blocked" in planning_graph.readiness(graph, "001").reasons[0]

    closed = _repository(
        tmp_path / "closed",
        milestones=[_milestone(status="accepted")],
        tasks=[("todo", _task("001", roadmap_milestone="M1"))],
    )
    graph = _graph(planning_state, planning_graph, closed)
    assert planning_graph.readiness(graph, "001").state == "blocked"
    assert "takes no new work" in planning_graph.readiness(graph, "001").reasons[0]

    unknown = _repository(
        tmp_path / "unknown",
        tasks=[("todo", _task("001", roadmap_milestone="M9"))],
    )
    graph = _graph(planning_state, planning_graph, unknown)
    assert "not in the registry" in planning_graph.readiness(graph, "001").reasons[0]


def test_implemented_task_still_queued_awaits_acceptance(
    planning_state: types.ModuleType,
    planning_graph: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A terminal status in ``todo/`` is an unmade closure, not readable work."""
    root = _repository(tmp_path, tasks=[("todo", _task("001", status="done"))])
    graph = _graph(planning_state, planning_graph, root)
    assert planning_graph.readiness(graph, "001").state == "awaiting_acceptance"


def test_a_declared_blocker_with_no_cause_is_not_ready(
    planning_state: types.ModuleType,
    planning_graph: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A ``blocked`` status with no recorded cause still blocks dispatch."""
    root = _repository(tmp_path, tasks=[("todo", _task("007", status="blocked"))])
    graph = _graph(planning_state, planning_graph, root)
    answer = planning_graph.readiness(graph, "007")
    assert answer.state == "blocked"
    assert "declared blocked" in answer.reasons[0]


def test_every_answer_is_in_the_closed_vocabulary(
    planning_state: types.ModuleType,
    planning_graph: types.ModuleType,
    tmp_path: Path,
) -> None:
    """No fixture can produce a state outside :data:`READINESS_STATES`."""
    root = _repository(tmp_path, tasks=[("todo", _task("001"))])
    graph = _graph(planning_state, planning_graph, root)
    answer = planning_graph.readiness(graph, "001")
    assert answer.state in planning_graph.READINESS_STATES


# ---------------------------------------------------------------------------
# Priority policy and ordering
# ---------------------------------------------------------------------------


def test_priority_matrix_orders_by_weight(
    planning_state: types.ModuleType,
    planning_graph: types.ModuleType,
    tmp_path: Path,
) -> None:
    """Every table row produces its expected position, absent included."""
    root = _repository(
        tmp_path,
        tasks=[
            ("todo", _task("006", priority="critical")),
            ("todo", _task("005", priority="major")),
            ("todo", _task("004", priority="high")),
            ("todo", _task("003", priority="medium")),
            ("todo", _task("002", priority="normal")),
            ("todo", _task("009", priority=None)),
            ("todo", _task("001", priority="low")),
        ],
    )
    graph = _graph(planning_state, planning_graph, root)
    order = [record.id for record in planning_graph.ready_tasks(graph)]
    # The absent value takes the named default, the weight of ``normal``, and is
    # then ordered after the declared ``normal`` task by number. ``low`` is the
    # closed table's lowest live weight (added for upstream task 453).
    assert order == ["006", "005", "004", "003", "002", "009", "001"]
    assert (
        planning_graph.priority_weight(None)
        == planning_graph.PRIORITY_WEIGHTS[planning_graph.DEFAULT_PRIORITY]
    )
    assert planning_graph.priority_weight("low") == 0
    assert _details(planning_graph, graph, "priority") == []


def test_unknown_priority_defaults_and_is_reported(
    planning_state: types.ModuleType,
    planning_graph: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A value outside the table is named rather than silently weighted."""
    root = _repository(tmp_path, tasks=[("todo", _task("001", priority="urgent"))])
    graph = _graph(planning_state, planning_graph, root)
    findings = _details(planning_graph, graph, "priority")
    assert len(findings) == 1
    assert "'urgent'" in findings[0].detail
    assert planning_graph.priority_weight("urgent") == 1


def test_a15_order_is_priority_then_dependency_then_number(
    planning_state: types.ModuleType,
    planning_graph: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A15: readiness and policy choose, never the numeric prefix."""
    root = _repository(
        tmp_path,
        tasks=[
            ("todo", _task("401", depends_on=["402"], priority="normal")),
            ("todo", _task("402", priority="normal")),
            ("todo", _task("403", depends_on=["401"], priority="high")),
            ("todo", _task("404", priority="high")),
            (
                "todo",
                _task(
                    "405",
                    blocked_by=["the maintainer decides the rollout shape"],
                ),
            ),
        ],
    )
    graph = _graph(planning_state, planning_graph, root)
    ready = [record.id for record in planning_graph.ready_tasks(graph)]
    # 404 outranks 402: the high weight is applied before the number.
    assert ready == ["404", "402"]
    # The external gate is a named blocker, not a silently satisfied dependency.
    gate = planning_graph.readiness(graph, "405")
    assert gate.state == "blocked"
    assert "the maintainer decides the rollout shape" in gate.reasons[0]
    # Completing 402 releases 401; the order is recomputed from scratch.
    _write(
        root,
        ".ai/tasks/done/402-task.yaml",
        _dump(_task("402", status="done", priority="normal")),
    )
    (root / ".ai/tasks/todo/402-task.yaml").unlink()
    graph = _graph(planning_state, planning_graph, root)
    ready = [record.id for record in planning_graph.ready_tasks(graph)]
    assert ready == ["404", "401"]


def test_external_gate_is_rendered_with_its_owner(
    planning_state: types.ModuleType,
    planning_graph: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A15: a non-task prerequisite renders as a named blocker with an owner."""
    root = _repository(
        tmp_path,
        tasks=[
            (
                "todo",
                _task("405", blocked_by=["a maintainer ruling on the rollout"]),
            )
        ],
    )
    graph = _graph(planning_state, planning_graph, root)
    continuation = planning_graph.milestone_continuation(graph, "M1")
    assert continuation.kind == "blocker"
    assert "405 blocked - a maintainer ruling on the rollout" == continuation.text
    assert continuation.owner == "tech-lead"


# ---------------------------------------------------------------------------
# Objective continuity
# ---------------------------------------------------------------------------


def _continuity(planning_graph: types.ModuleType, graph: Any) -> list[Any]:
    """Return the objective-continuity findings."""
    return _details(planning_graph, graph, "continuity")


def test_a04_stranded_objective_is_named_beside_a_healthy_sibling(
    planning_state: types.ModuleType,
    planning_graph: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A04: the failure names the stranded objective, not the healthy one."""
    root = _repository(
        tmp_path,
        objectives=[
            _objective(),
            _objective(id="OBJ-002", statement="A second objective."),
        ],
        tasks=[
            ("todo", _task("001", objective="OBJ-001")),
            ("todo", _task("002", objective="OBJ-002", depends_on=["999"])),
        ],
    )
    graph = _graph(planning_state, planning_graph, root)
    findings = _continuity(planning_graph, graph)
    assert [finding.subject for finding in findings] == ["OBJ-002"]
    assert "no continuation" in findings[0].detail
    assert (
        planning_graph.objective_continuation(graph, graph.objectives[0]).kind == "task"
    )


def test_a05_planned_stage_with_an_unmet_trigger_is_a_continuation(
    planning_state: types.ModuleType,
    planning_graph: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A05: a planned stage with a trigger and owner continues the objective."""
    root = _repository(
        tmp_path,
        objectives=[
            _objective(
                continuation={
                    "kind": "planned_stage",
                    "title": "Adopt the outcome model",
                    "owner": "tech-lead",
                    "trigger": "the owner publishes the decision",
                }
            )
        ],
        tasks=[("todo", _task("001", objective="OBJ-001", depends_on=["999"]))],
    )
    graph = _graph(planning_state, planning_graph, root)
    continuation = planning_graph.objective_continuation(graph, graph.objectives[0])
    assert continuation.kind == "planned_stage"
    assert "trigger: the owner publishes the decision" in continuation.text
    assert _continuity(planning_graph, graph) == []


def test_a05_stale_placeholder_is_not_a_permanent_success(
    planning_state: types.ModuleType,
    planning_graph: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A05: a placeholder whose trigger has passed is reported as stale."""
    root = _repository(
        tmp_path,
        objectives=[
            _objective(
                continuation={
                    "kind": "planned_stage",
                    "title": "Adopt the outcome model",
                    "owner": "tech-lead",
                    "trigger": "2020-01-01",
                }
            )
        ],
    )
    graph = _graph(planning_state, planning_graph, root)
    findings = _continuity(planning_graph, graph)
    assert len(findings) == 1
    assert "stale placeholder" in findings[0].detail
    assert "tech-lead" in findings[0].detail


def test_a05_trigger_met_by_a_delivered_task(
    planning_state: types.ModuleType,
    planning_graph: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A05: a trigger naming a delivered task is met, an open one is not."""
    root = _repository(
        tmp_path,
        tasks=[
            ("done", _task("003", status="done")),
            ("todo", _task("004")),
        ],
    )
    graph = _graph(planning_state, planning_graph, root)
    assert planning_graph.trigger_met(graph, "003") is True
    assert planning_graph.trigger_met(graph, "004") is False
    assert planning_graph.trigger_met(graph, "2099-01-01") is False
    assert planning_graph.trigger_met(graph, "not observable here") is False


def test_a05_overdue_continuation_is_actionable(
    planning_state: types.ModuleType,
    planning_graph: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A05: a continuation past its due date is an actionable finding."""
    root = _repository(
        tmp_path,
        objectives=[
            _objective(
                continuation={
                    "kind": "pending_decision",
                    "title": "Choose the aggregate concept",
                    "owner": "tech-lead",
                    "decision_request": "The owner rules on ADR-007",
                    "due": date(2020, 1, 1),
                }
            )
        ],
        tasks=[("todo", _task("001", objective="OBJ-001", depends_on=["999"]))],
    )
    graph = _graph(planning_state, planning_graph, root)
    findings = _continuity(planning_graph, graph)
    assert any("overdue" in finding.detail for finding in findings)
    assert any(
        "2" in finding.subject or "OBJ-001" in finding.subject for finding in findings
    )


def test_overdue_deferral_is_reported(
    planning_state: types.ModuleType,
    planning_graph: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A deferred objective past its review date is not silently retained."""
    root = _repository(
        tmp_path,
        objectives=[
            _objective(
                state="deferred",
                disposition={
                    "decided_by": "maintainer",
                    "decided_at": date(2026, 1, 1),
                    "rationale": "Awaiting the owner ruling.",
                    "reentry_when": "ADR-007 is accepted",
                    "review_by": date(2026, 2, 1),
                },
            )
        ],
    )
    graph = _graph(planning_state, planning_graph, root)
    findings = _continuity(planning_graph, graph)
    assert len(findings) == 1
    assert "deferred" in findings[0].detail
    assert "2026-02-01" in findings[0].detail


def test_a09_go_verdict_releases_the_dependent_through_readiness(
    planning_state: types.ModuleType,
    planning_graph: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A09: the dependent is blocked until the verdict is recorded, then ready."""
    root = _repository(
        tmp_path,
        tasks=[
            ("done", _task("010", type="research", status="done")),
            ("todo", _task("011", depends_on=["010"])),
        ],
    )
    graph = _graph(planning_state, planning_graph, root)
    before = planning_graph.readiness(graph, "011")
    assert before.state == "blocked"
    assert "research_verdict" in before.reasons[0]
    assert planning_graph.readiness(graph, "010").state == "awaiting_decision"

    # The status does not change; the recorded verdict and its dispositions
    # release the dependent through the readiness answer.
    _write(
        root,
        ".ai/tasks/done/010-task.yaml",
        _dump(
            _task(
                "010",
                type="research",
                status="done",
                research_verdict="go",
                residual_items=[
                    {"id": "R1", "disposition": "implemented by 011"},
                ],
            )
        ),
    )
    graph = _graph(planning_state, planning_graph, root)
    assert planning_graph.readiness(graph, "010").state == "completed"
    assert planning_graph.readiness(graph, "011").is_ready


def test_a09_no_go_verdict_releases_nothing(
    planning_state: types.ModuleType,
    planning_graph: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A09: a refusing verdict keeps the dependent blocked with the reason."""
    root = _repository(
        tmp_path,
        tasks=[
            (
                "done",
                _task(
                    "010",
                    type="research",
                    status="done",
                    research_verdict="no-go",
                ),
            ),
            ("todo", _task("011", depends_on=["010"])),
        ],
    )
    graph = _graph(planning_state, planning_graph, root)
    answer = planning_graph.readiness(graph, "011")
    assert answer.state == "blocked"
    assert "no-go" in answer.reasons[0]


# ---------------------------------------------------------------------------
# Milestone continuation
# ---------------------------------------------------------------------------


def test_milestone_with_a_named_blocker_never_renders_a_dash(
    planning_state: types.ModuleType,
    planning_graph: types.ModuleType,
    tmp_path: Path,
) -> None:
    """The live PA-ING-06 shape: one blocked task carries its external blocker."""
    root = _repository(
        tmp_path,
        tasks=[
            (
                "todo",
                _task(
                    "282",
                    status="blocked",
                    depends_on=["271"],
                    verifies=["271"],
                    blocked_by=["a live constrained-volume stack"],
                ),
            ),
            ("done", _task("271", status="done", type="verification")),
        ],
    )
    graph = _graph(planning_state, planning_graph, root)
    continuation = planning_graph.milestone_continuation(graph, "M1")
    assert continuation.text == "282 blocked - a live constrained-volume stack"
    assert continuation.text != "-"


def test_no_ready_task_renders_the_named_next_action(
    planning_state: types.ModuleType,
    planning_graph: types.ModuleType,
    tmp_path: Path,
) -> None:
    """TRR-02's shape: the invalid task is skipped and a ready one is chosen."""
    root = _repository(
        tmp_path,
        tasks=[
            ("todo", _task("216", depends_on=["214", "215"], status="in-progress")),
            ("todo", _task("309", depends_on=["308"], type="verification")),
            ("done", _task("308", status="done")),
        ],
    )
    graph = _graph(planning_state, planning_graph, root)
    assert planning_graph.readiness(graph, "216").state == "blocked"
    continuation = planning_graph.milestone_continuation(graph, "M1")
    assert continuation.kind == "task"
    assert continuation.task_ids == ("309",)
    assert continuation.text.startswith("309 - ")


def test_zero_open_in_progress_milestone_renders_the_acceptance_gate(
    planning_state: types.ModuleType,
    planning_graph: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A delivered milestone with no open task renders acceptance, not ``-``."""
    root = _repository(
        tmp_path,
        tasks=[("done", _task("001", status="done"))],
    )
    graph = _graph(planning_state, planning_graph, root)
    continuation = planning_graph.milestone_continuation(graph, "M1")
    assert continuation.kind == "acceptance_gate"
    assert "Acceptance gate" in continuation.text
    findings = _details(planning_graph, graph, "milestone-continuation")
    assert [finding.subject for finding in findings] == ["M1"]


def test_pending_only_milestone_names_the_work_it_waits_on(
    planning_state: types.ModuleType,
    planning_graph: types.ModuleType,
    tmp_path: Path,
) -> None:
    """Open work that is only waiting is reported as such, never as ``-``."""
    root = _repository(
        tmp_path,
        milestones=[_milestone(), _milestone(id="M2", title="Milestone two")],
        tasks=[
            ("todo", _task("001", roadmap_milestone="M2")),
            ("todo", _task("002", depends_on=["001"], roadmap_milestone="M1")),
        ],
    )
    graph = _graph(planning_state, planning_graph, root)
    continuation = planning_graph.milestone_continuation(graph, "M1")
    assert continuation.kind == "pending_work"
    assert continuation.text == "002 waits on 001"
    findings = _details(planning_graph, graph, "milestone-continuation")
    assert [finding.subject for finding in findings] == ["M1"]


def test_blocked_milestone_renders_its_own_blocker(
    planning_state: types.ModuleType,
    planning_graph: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A blocked milestone carries its ``blocked_by``, not a task id."""
    root = _repository(
        tmp_path,
        milestones=[_milestone(status="blocked", blocked_by="Maintainer input")],
        tasks=[("todo", _task("001", roadmap_milestone="M1"))],
    )
    graph = _graph(planning_state, planning_graph, root)
    continuation = planning_graph.milestone_continuation(graph, "M1")
    assert continuation.kind == "blocker"
    assert continuation.text == "Maintainer input"


# ---------------------------------------------------------------------------
# One implementation behind every consumer
# ---------------------------------------------------------------------------


def _consumer_fixture(
    planning_state: types.ModuleType,
    planning_graph: types.ModuleType,
    roadmap: types.ModuleType,
    tmp_path: Path,
) -> tuple[Path, Any, Any, list[Any]]:
    """Return a rendered repository with its registry, graph and tasks."""
    root = _repository(
        tmp_path,
        objectives=[_objective()],
        tasks=[
            ("todo", _task("001", objective="OBJ-001")),
            ("todo", _task("002", depends_on=["001"])),
        ],
        roadmap_doc=True,
    )
    assert roadmap.command_render(root) == 0
    registry = roadmap.load_registry(root)
    corpus = planning_state.load_corpus(root)
    graph = planning_graph.build_graph(corpus)
    return root, registry, graph, roadmap.load_tasks(root, corpus.tasks)


def test_next_action_is_the_shared_ordering_implementation(
    planning_state: types.ModuleType,
    planning_graph: types.ModuleType,
    roadmap: types.ModuleType,
    tmp_path: Path,
) -> None:
    """The duplicate ordering function is gone and every consumer delegates."""
    assert not hasattr(roadmap, "_ordering_key")
    root, registry, graph, tasks = _consumer_fixture(
        planning_state, planning_graph, roadmap, tmp_path
    )
    milestone = registry.milestones[0]
    expected = planning_graph.milestone_continuation(graph, milestone.identifier)
    assert roadmap.milestone_next_action(milestone, graph) == expected.text
    assert roadmap.next_action(graph, milestone.identifier) == expected.text
    block = roadmap.render_region(registry, tasks, graph)
    row = next(line for line in block if milestone.identifier in line)
    assert expected.text in row


def test_check_and_render_agree_on_the_same_fixture(
    planning_state: types.ModuleType,
    planning_graph: types.ModuleType,
    roadmap: types.ModuleType,
    tmp_path: Path,
) -> None:
    """The rendered Now row is exactly what the check compares."""
    root, registry, graph, tasks = _consumer_fixture(
        planning_state, planning_graph, roadmap, tmp_path
    )
    rendered = roadmap.render_region(registry, tasks, graph)
    findings = roadmap.run_checks(root)
    assert [finding for finding in findings if finding.check == "now-block"] == []
    lines, _newline, _trailing = roadmap.read_document(root / ROADMAP_DOC)
    region = roadmap.marker_region(lines)
    assert lines[region.start : region.stop] == rendered


def _now_document(*rows: str) -> str:
    """Return a minimal roadmap document carrying the given Now table rows."""
    table = "\n".join((
        "| Milestone | Status | Owner | Open tasks | Next action |",
        "| --- | --- | --- | --- | --- |",
        *rows,
    ))
    return f"# Roadmap\n\n<!-- BEGIN:now -->\n{table}\n<!-- END:now -->\n"


def test_history_named_only_in_now_prose_does_not_fail(
    roadmap: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A historical id quoted in another row's prose is not a Now row."""
    _write(
        tmp_path,
        ROADMAP_DOC,
        _now_document(
            "| [EB-01](roadmap/r-07-execution-batch.md#eb-01) | blocked | "
            "tech-lead | 1 | external blocker: the `PERF-01` and `PERF-02` "
            "records live on another branch |",
        ),
    )
    milestones = [
        types.SimpleNamespace(
            identifier="EB-01",
            status="blocked",
            blocked_by="external input",
        ),
        types.SimpleNamespace(identifier="PERF-01", status="accepted", blocked_by=""),
        types.SimpleNamespace(identifier="PERF-02", status="archived", blocked_by=""),
    ]
    findings: list[Any] = []
    roadmap._check_milestone_consistency(tmp_path, milestones, findings)
    assert [finding.check for finding in findings] == []


def test_historical_now_row_fails_exactly_once(
    roadmap: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A Now table row whose first cell names a historical milestone fails."""
    _write(
        tmp_path,
        ROADMAP_DOC,
        _now_document(
            "| [EB-01](roadmap/r-07-execution-batch.md#eb-01) | blocked | "
            "tech-lead | 1 | wait for input |",
            "| [PERF-01](roadmap/r-06-maintenance-quality.md#perf-01) | accepted | "
            "tech-lead | 0 | - |",
        ),
    )
    milestones = [
        types.SimpleNamespace(
            identifier="EB-01",
            status="blocked",
            blocked_by="input",
        ),
        types.SimpleNamespace(identifier="PERF-01", status="accepted", blocked_by=""),
    ]
    findings: list[Any] = []
    roadmap._check_milestone_consistency(tmp_path, milestones, findings)
    assert [(finding.level, finding.check, finding.detail) for finding in findings] == [
        (
            "FAIL",
            "now-block-history",
            "PERF-01 is accepted and must not appear in the Now block",
        )
    ]


def test_check_publishes_the_graph_findings_unchanged(
    planning_state: types.ModuleType,
    planning_graph: types.ModuleType,
    roadmap: types.ModuleType,
    tmp_path: Path,
) -> None:
    """The check prints the engine's enumerable classes with their detail."""
    root = _repository(
        tmp_path,
        tasks=[
            ("todo", _task("001", depends_on=["999"])),
            ("todo", _task("002", priority="urgent")),
        ],
        roadmap_doc=True,
    )
    assert roadmap.command_render(root) == 0
    graph = _graph(planning_state, planning_graph, root)
    expected = {finding.detail for finding in planning_graph.integrity_findings(graph)}
    findings = roadmap.run_checks(root)
    reported = {
        finding.detail
        for finding in findings
        if finding.check
        in (
            "dependency",
            "priority",
            "continuity",
            "milestone-continuation",
        )
    }
    assert expected == reported
    assert all(
        finding.level == "WARN"
        for finding in findings
        if finding.check in ("dependency", "priority")
    )


def test_second_render_is_byte_identical(
    planning_state: types.ModuleType,
    planning_graph: types.ModuleType,
    roadmap: types.ModuleType,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Two renders leave the document byte-identical."""
    root = _repository(tmp_path, roadmap_doc=True)
    assert roadmap.command_render(root) == 0
    first = (root / ROADMAP_DOC).read_bytes()
    capsys.readouterr()
    assert roadmap.command_render(root) == 0
    second = (root / ROADMAP_DOC).read_bytes()
    assert first == second
    assert "already current" in capsys.readouterr().out


# ---------------------------------------------------------------------------
# The live corpus
# ---------------------------------------------------------------------------


def _live(planning_state: types.ModuleType, planning_graph: types.ModuleType) -> Any:
    """Return the graph of the live checkout."""
    return planning_graph.build_graph(planning_state.load_corpus(_REPO_ROOT))


def test_live_no_invalid_prerequisite_is_ever_ready(
    planning_state: types.ModuleType,
    planning_graph: types.ModuleType,
) -> None:
    """No task is ready while its declared prerequisite set is invalid."""
    graph = _live(planning_state, planning_graph)
    for task_id in sorted(graph.tasks):
        problems = graph.problems.get(task_id, ())
        if not problems:
            continue
        answer = planning_graph.readiness(graph, task_id)
        assert answer.state != "ready", (task_id, answer)
        if answer.state == "completed":
            # A delivered record keeps its declared edges as history; the defect
            # is still published by the dependency class, not by readiness.
            continue
        for problem in problems:
            assert any(
                "'" + problem.reference + "'" in reason for reason in answer.reasons
            ), (task_id, problem.reference, answer.reasons)


def test_live_check_reports_each_invalid_edge_it_finds(
    planning_state: types.ModuleType,
    planning_graph: types.ModuleType,
) -> None:
    """Every invalid edge the graph knows is in the published finding set."""
    graph = _live(planning_state, planning_graph)
    reported = {
        (finding.subject, finding.reference)
        for finding in _details(planning_graph, graph, "dependency")
    }
    for task_id in sorted(graph.tasks):
        for problem in graph.problems.get(task_id, ()):
            assert (task_id, problem.reference) in reported


def test_live_now_rows_name_a_real_action(
    planning_state: types.ModuleType,
    planning_graph: types.ModuleType,
    roadmap: types.ModuleType,
) -> None:
    """No current milestone with work renders ``-``; the named rows are real."""
    registry = roadmap.load_registry(_REPO_ROOT)
    graph = _live(planning_state, planning_graph)
    corpus = planning_state.load_corpus(_REPO_ROOT)
    tasks = roadmap.load_tasks(_REPO_ROOT, corpus.tasks)
    block = roadmap.render_region(registry, tasks, graph)
    grouped = roadmap.open_tasks_by_milestone(tasks)
    cells: dict[str, str] = {}
    for line in block:
        for milestone in registry.milestones:
            if f"[{milestone.identifier}]" in line or line.startswith(
                f"| {milestone.identifier} "
            ):
                cells[milestone.identifier] = line.split(" | ")[-1].rstrip(" |")
    for milestone in registry.milestones:
        if milestone.status not in roadmap.NOW_STATUS_ORDER:
            continue
        open_count = len(grouped.get(milestone.identifier, ()))
        cell = cells[milestone.identifier]
        assert cell != "-", milestone.identifier
        if open_count:
            assert cell.strip() != "-", milestone.identifier

    # PA-ING-06's delivered task 282 leaves the milestone at its acceptance gate.
    continuation = planning_graph.milestone_continuation(graph, "PA-ING-06")
    assert continuation.kind == "acceptance_gate"
    assert continuation.owner == "implementor"
    assert continuation.text.startswith("Acceptance gate: no open task")
    assert "delivered task(s) await acceptance" in continuation.text
    assert cells["PA-ING-06"]
    assert continuation.text in cells["PA-ING-06"] or (
        cells["PA-ING-06"] == continuation.text
    )
    # TRR-02 must not advertise 216, whose prerequisites do not exist.
    assert not cells["TRR-02"].startswith("216 -")
    continuation = planning_graph.milestone_continuation(graph, "TRR-02")
    assert continuation.kind in {"task", "blocker", "pending_decision"}
    assert continuation.text in cells["TRR-02"] or cells["TRR-02"] == continuation.text


def test_live_check_is_green_and_enumerates_its_classes(
    roadmap: types.ModuleType,
    planning_graph: types.ModuleType,
) -> None:
    """The published verdict is ``0 fail`` with a known class set."""
    findings = roadmap.run_checks(_REPO_ROOT)
    assert [finding for finding in findings if finding.level == "FAIL"] == []
    counts: dict[str, int] = {}
    for finding in findings:
        counts[finding.level + " " + finding.check] = (
            counts.get(finding.level + " " + finding.check, 0) + 1
        )
    allowed = {
        "done-status",
        "closure-state",
        "review-by",
        "tmp-retention",
        "docs-link",
        "frontmatter",
        "docs-inventory",
        "docs-review",
        "schema-missing-field",
        "task-status",
        *planning_graph.GRAPH_CHECKS,
    }
    assert {finding.check for finding in findings} <= allowed
    assert counts.get("WARN done-status", 0) > 0


def test_check_mutates_nothing(roadmap: types.ModuleType) -> None:
    """A full check leaves every planning file byte-identical."""

    def digest(path: Path) -> str:
        return hashlib.sha256(path.read_bytes()).hexdigest()

    watched = [
        _REPO_ROOT / ".ai/roadmap.yaml",
        _REPO_ROOT / ".ai/objectives.yaml",
        _REPO_ROOT / "docs/ROADMAP.md",
    ]
    watched.extend(
        path
        for path in sorted((_REPO_ROOT / ".ai/tasks").rglob("*.yaml"))
        if "templates" not in path.parts
    )
    before = {path: digest(path) for path in watched}
    roadmap.run_checks(_REPO_ROOT)
    after = {path: digest(path) for path in watched}
    assert before == after


# ---------------------------------------------------------------------------
# Execution-batch readiness and scheduling cases (task 407)
# ---------------------------------------------------------------------------


def _batch(identifier: str = "010", **overrides: Any) -> dict[str, Any]:
    """Return one batch parent in the shape the schema asks an author for."""
    record = _task(
        identifier,
        title=f"Batch {identifier}",
        type="batch",
        status="in-progress",
        objective="OBJ-001",
        acceptance_criteria=["The integrated outcome is accepted once."],
        batch_context={"constraints": ["One implementor at a time."]},
    )
    record.update(overrides)
    return record


def _member(identifier: str, parent: str, **overrides: Any) -> dict[str, Any]:
    """Return one batch member naming its parent."""
    record = _task(
        identifier,
        title=f"Member {identifier}",
        objective="OBJ-001",
        batch_parent=parent,
    )
    record.update(overrides)
    return record


def _rewrite(
    root: Path,
    queue: str,
    record: dict[str, Any],
) -> None:
    """Replace one task file in place with ``record``."""
    _write(root, f".ai/tasks/{queue}/{record['id']}-task.yaml", _dump(record))


def test_batch_membership_is_derived_once_and_schedules_nothing(
    planning_state: types.ModuleType,
    planning_graph: types.ModuleType,
    tmp_path: Path,
) -> None:
    """The graph derives membership from ``batch_parent`` and no edge from it."""
    root = _repository(
        tmp_path,
        tasks=[
            ("todo", _batch("010", status="pending")),
            ("todo", _member("011", "010")),
            ("todo", _member("012", "010", depends_on=["011"])),
            ("todo", _member("013", "010")),
        ],
    )
    corpus = planning_state.load_corpus(root)
    graph = planning_graph.build_graph(corpus)
    expected = {
        parent_id: tuple(
            child.id for child in corpus.tasks if child.batch_parent == parent_id
        )
        for parent_id in {
            child.batch_parent
            for child in corpus.tasks
            if child.batch_parent is not None
        }
    }
    assert dict(graph.batch_children) == expected
    assert [record.id for record in graph.children_of("010")] == [
        "011",
        "013",
        "012",
    ]
    # A member with no ``depends_on`` has no prerequisite and no depth: the
    # membership itself is not a scheduling edge.
    assert graph.prerequisites["011"] == ()
    assert graph.depths["011"] == 0
    assert graph.depths["012"] == 1


def test_the_global_list_is_entries_only_and_names_the_parent(
    planning_state: types.ModuleType,
    planning_graph: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A batch is one dispatchable node: no member is ever in the global list."""
    root = _repository(
        tmp_path,
        tasks=[
            ("todo", _batch("010", status="pending")),
            ("todo", _member("011", "010")),
            ("todo", _member("012", "010")),
            ("todo", _member("013", "010", depends_on=["011"])),
        ],
    )
    graph = _graph(planning_state, planning_graph, root)
    ready = planning_graph.ready_tasks(graph)
    assert [record.id for record in ready] == ["010"]
    assert all(record.batch_parent is None for record in ready)
    member = planning_graph.readiness(graph, "012")
    assert member.state == "pending"
    assert not member.is_ready
    assert "is a member of batch '010'" in member.reasons[0]
    assert "ready" in member.reasons[0]


def test_a_member_request_resolves_to_its_parent(
    planning_state: types.ModuleType,
    planning_graph: types.ModuleType,
    tmp_path: Path,
) -> None:
    """Asking for a member answers the parent; asking for the parent answers it."""
    root = _repository(
        tmp_path,
        tasks=[
            ("todo", _batch("010")),
            ("todo", _member("011", "010")),
            ("todo", _member("012", "010", depends_on=["011"])),
            ("todo", _member("013", "010")),
        ],
    )
    graph = _graph(planning_state, planning_graph, root)
    entry = planning_graph.resolve_entry(graph, "012")
    assert entry.resolved
    assert entry.target == "010"
    assert entry.kind == planning_graph.ENTRY_KIND
    parent = planning_graph.resolve_entry(graph, "010")
    assert parent.target == "010"
    assert parent.kind == "task"
    # The parent's request answers the internal child order, never the global one.
    assert [
        answer.task_id for answer in planning_graph.internal_readiness(graph, "010")
    ] == [
        "011",
        "013",
        "012",
    ]
    # A prerequisite reference is still resolved exactly, so the graph can name
    # the member it refused.
    assert graph.resolve("012").target == "012"


def test_a_pending_parent_has_no_internal_ready_work(
    planning_state: types.ModuleType,
    planning_graph: types.ModuleType,
    tmp_path: Path,
) -> None:
    """Internal readiness needs a started parent; a pending one starts nothing."""
    root = _repository(
        tmp_path,
        tasks=[
            ("todo", _batch("010", status="pending")),
            ("todo", _member("011", "010")),
            ("todo", _member("012", "010")),
        ],
    )
    graph = _graph(planning_state, planning_graph, root)
    assert planning_graph.internal_ready_tasks(graph, "010") == ()
    answers = planning_graph.internal_readiness(graph, "010")
    assert [answer.state for answer in answers] == ["pending", "pending"]
    assert all(
        "waits for batch '010' to start" in answer.reasons[0] for answer in answers
    )

    _rewrite(root, "todo", _batch("010", status="in-progress"))
    graph = _graph(planning_state, planning_graph, root)
    assert [
        record.id for record in planning_graph.internal_ready_tasks(graph, "010")
    ] == [
        "011",
        "012",
    ]


def test_eligibility_never_mutates_the_parent_state(
    planning_state: types.ModuleType,
    planning_graph: types.ModuleType,
    tmp_path: Path,
) -> None:
    """Eligibility is a question; only dispatch writes ``in-progress``."""
    root = _repository(
        tmp_path,
        tasks=[
            ("todo", _batch("010", status="pending")),
            ("todo", _member("011", "010")),
        ],
    )
    parent_file = root / ".ai/tasks/todo/010-task.yaml"
    before = parent_file.read_bytes()
    graph = _graph(planning_state, planning_graph, root)
    assert planning_graph.readiness(graph, "010").is_ready
    assert graph.tasks["010"].status == "pending"
    assert [record.id for record in planning_graph.ready_tasks(graph)] == ["010"]
    assert planning_graph.internal_ready_tasks(graph, "010") == ()
    assert parent_file.read_bytes() == before


def test_parent_and_member_scheduling_edges_are_refused_in_both_directions(
    planning_state: types.ModuleType,
    planning_graph: types.ModuleType,
    tmp_path: Path,
) -> None:
    """Orchestration is not a dependency, whichever record declares the edge."""
    root = _repository(
        tmp_path,
        tasks=[
            ("todo", _batch("010", depends_on=["011"])),
            ("todo", _member("011", "010")),
            ("todo", _member("012", "010", depends_on=["010"])),
        ],
    )
    graph = _graph(planning_state, planning_graph, root)
    findings = {
        finding.subject: finding
        for finding in _details(planning_graph, graph, "dependency")
    }
    owner = planning_graph.PROMOTION_OWNERS[planning_graph.CHECK_DEPENDENCY]
    parent_edge = findings["010"]
    assert parent_edge.reference == "011"
    assert "is a member of this batch" in parent_edge.reason
    assert parent_edge.owner == owner
    assert "membership" in parent_edge.action
    member_edge = findings["012"]
    assert member_edge.reference == "010"
    assert "is the batch parent '010'" in member_edge.reason
    assert member_edge.owner == owner
    assert "membership" in member_edge.action
    # Neither record is dispatchable while the refused edge stands.
    assert not planning_graph.readiness(graph, "010").is_ready
    assert not planning_graph.readiness(graph, "012").is_ready


def test_a_member_with_an_external_dependency_is_refused(
    planning_state: types.ModuleType,
    planning_graph: types.ModuleType,
    tmp_path: Path,
) -> None:
    """An external dependency belongs on the parent, which gates the batch."""
    root = _repository(
        tmp_path,
        tasks=[
            ("todo", _batch("010")),
            ("todo", _member("011", "010", depends_on=["020"])),
            ("todo", _task("020")),
        ],
    )
    graph = _graph(planning_state, planning_graph, root)
    details = {
        (finding.subject, finding.reference): finding
        for finding in _details(planning_graph, graph, "dependency")
    }
    detail = details[("011", "020")]
    assert "is outside batch '010'" in detail.reason
    assert "parent" in detail.action
    assert planning_graph.internal_ready_tasks(graph, "010") == ()
    # An executing batch nothing can start is reported as a dead batch, not as
    # pending work.
    dead = details[("010", "")]
    assert "no member is ready" in dead.reason
    assert dead.owner == "tech-lead"
    assert dead.action == planning_graph.BATCH_DEAD_ACTION

    # On the parent the same dependency gates the whole batch.
    moved = _repository(
        tmp_path / "moved",
        tasks=[
            ("todo", _batch("010", depends_on=["020"])),
            ("todo", _member("011", "010")),
            ("todo", _task("020")),
        ],
    )
    graph = _graph(planning_state, planning_graph, moved)
    assert [record.id for record in planning_graph.ready_tasks(graph)] == ["020"]
    assert planning_graph.readiness(graph, "010").state == "pending"
    assert [
        record.id for record in planning_graph.internal_ready_tasks(graph, "010")
    ] == ["011"]


def test_a_two_level_parent_chain_is_refused_by_the_graph_too(
    planning_state: types.ModuleType,
    planning_graph: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A member of a member is refused by the schema and by the graph."""
    root = _repository(
        tmp_path,
        tasks=[
            ("todo", _batch("010")),
            ("todo", _batch("011", batch_parent="010")),
            ("todo", _member("012", "011")),
        ],
    )
    corpus = planning_state.load_corpus(root)
    schema_checks = {finding.check for finding in corpus.findings}
    assert planning_state.CHECK_BATCH_IS_CHILD in schema_checks
    assert planning_state.CHECK_BATCH_PARENT_NESTED in schema_checks

    graph = planning_graph.build_graph(corpus)
    detail = _details(planning_graph, graph, "dependency")[0]
    assert detail.subject == "012"
    assert "is a member of '011', which is itself a member of '010'" in detail.reason
    assert "chain longer than one" in detail.reason
    assert (
        detail.owner == planning_graph.PROMOTION_OWNERS[planning_graph.CHECK_DEPENDENCY]
    )


def test_a_hierarchy_cycle_cannot_recurse(
    planning_state: types.ModuleType,
    planning_graph: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A ``batch_parent`` chain that closes is reported, not followed forever."""
    root = _repository(
        tmp_path,
        tasks=[
            ("todo", _batch("010", batch_parent="011")),
            ("todo", _batch("011", batch_parent="010")),
        ],
    )
    graph = _graph(planning_state, planning_graph, root)
    assert dict(graph.batch_children) == {"010": ("011",), "011": ("010",)}
    reasons = [
        finding.reason for finding in _details(planning_graph, graph, "dependency")
    ]
    assert any("010 -> 011 -> 010" in reason for reason in reasons), reasons
    assert any("hierarchy cycle" in reason for reason in reasons), reasons
    # The traversal terminates for every consumer that reads the hierarchy.
    assert planning_graph.internal_readiness(graph, "010")
    assert planning_graph.integrity_findings(graph)


def test_a_global_cycle_and_an_internal_cycle_each_name_their_path(
    planning_state: types.ModuleType,
    planning_graph: types.ModuleType,
    tmp_path: Path,
) -> None:
    """The class that owns cycles classifies them and prints the path."""
    root = _repository(
        tmp_path,
        tasks=[
            ("todo", _batch("010")),
            ("todo", _member("011", "010", depends_on=["012"])),
            ("todo", _member("012", "010", depends_on=["011"])),
            ("todo", _task("020", depends_on=["021"])),
            ("todo", _task("021", depends_on=["020"])),
        ],
    )
    graph = _graph(planning_state, planning_graph, root)
    reasons = [
        finding.reason for finding in _details(planning_graph, graph, "dependency")
    ]
    assert any(
        "internal batch cycle 011 -> 012 -> 011 inside batch '010'" in reason
        for reason in reasons
    ), reasons
    assert any("dependency cycle 020 -> 021 -> 020" in reason for reason in reasons), (
        reasons
    )
    assert any("forms the dependency cycle 020" in reason for reason in reasons), (
        reasons
    )
    internal = {
        answer.task_id: answer
        for answer in planning_graph.internal_readiness(graph, "010")
    }
    assert internal["011"].state == "blocked"
    assert "dependency cycle" in internal["011"].reasons[0]


def test_a_cancelled_sibling_never_satisfies(
    planning_state: types.ModuleType,
    planning_graph: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A cancelled member releases no sibling, exactly as a cancelled task does."""
    root = _repository(
        tmp_path,
        tasks=[
            ("todo", _batch("010")),
            ("done", _member("011", "010", status="cancelled")),
            ("todo", _member("012", "010", depends_on=["011"])),
        ],
    )
    graph = _graph(planning_state, planning_graph, root)
    answers = {
        answer.task_id: answer
        for answer in planning_graph.internal_readiness(graph, "010")
    }
    assert answers["012"].state == "blocked"
    assert "cancelled" in answers["012"].reasons[0]
    assert planning_graph.internal_ready_tasks(graph, "010") == ()
    reasons = [
        finding.reason for finding in _details(planning_graph, graph, "dependency")
    ]
    assert any("is cancelled and never satisfies" in reason for reason in reasons)
    # A blocked member is reported through its parent, never as an independent
    # blocker of the milestone.
    continuation = planning_graph.milestone_continuation(graph, "M1")
    assert continuation.kind == "blocker"
    assert continuation.text.startswith("010 blocked - member 012:")
    assert "cancelled" in continuation.text


def test_a_member_whose_prerequisites_are_done_is_internally_ready(
    planning_state: types.ModuleType,
    planning_graph: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A member left ``pending`` beside a delivered sibling is ready to start."""
    root = _repository(
        tmp_path,
        tasks=[
            ("todo", _batch("010")),
            ("done", _member("011", "010", status="done")),
            ("todo", _member("012", "010", depends_on=["011"])),
        ],
    )
    graph = _graph(planning_state, planning_graph, root)
    assert [
        record.id for record in planning_graph.internal_ready_tasks(graph, "010")
    ] == ["012"]
    assert planning_graph.internal_readiness(graph, "010")[1].unsatisfied == ()


def test_a_batch_next_action_names_the_parent_and_never_a_member(
    planning_state: types.ModuleType,
    planning_graph: types.ModuleType,
    tmp_path: Path,
) -> None:
    """An executing batch continues through its parent, not through a member."""
    root = _repository(
        tmp_path,
        tasks=[
            ("todo", _batch("010")),
            ("todo", _member("011", "010")),
            ("todo", _member("012", "010", depends_on=["011"])),
        ],
    )
    graph = _graph(planning_state, planning_graph, root)
    continuation = planning_graph.milestone_continuation(graph, "M1")
    assert continuation.kind == "task"
    assert continuation.text.startswith("010 in progress")
    assert "next member 011 - Member 011" in continuation.text
    assert not continuation.text.startswith("011")
    assert continuation.task_ids[0] == "010"
    assert planning_graph.ready_tasks(graph, milestone_id="M1") == ()

    # Once every member is delivered the parent answers the integrated gate, so
    # the milestone never falls back to an unnamed "pending work".
    for identifier in ("011", "012"):
        (root / f".ai/tasks/todo/{identifier}-task.yaml").unlink()
        _write(
            root,
            f".ai/tasks/done/{identifier}-task.yaml",
            _dump(_member(identifier, "010", status="done")),
        )
    graph = _graph(planning_state, planning_graph, root)
    gate = planning_graph.milestone_continuation(graph, "M1")
    assert gate.kind == "acceptance_gate"
    assert gate.text == (
        "Acceptance gate: all 2 member(s) of 010 are delivered; the integrated "
        "acceptance is pending"
    )


def test_both_readiness_answers_share_the_one_ordering_key(
    planning_state: types.ModuleType,
    planning_graph: types.ModuleType,
    tmp_path: Path,
) -> None:
    """The priority matrix and the dependency depth order both lists."""
    root = _repository(
        tmp_path,
        tasks=[
            ("todo", _batch("010", status="pending", priority="high")),
            ("todo", _member("011", "010", priority="normal")),
            ("todo", _member("012", "010", priority="critical")),
            ("todo", _task("020", priority="critical")),
        ],
    )
    graph = _graph(planning_state, planning_graph, root)
    assert [record.id for record in planning_graph.ready_tasks(graph)] == [
        "020",
        "010",
    ]
    _rewrite(root, "todo", _batch("010", status="in-progress", priority="high"))
    graph = _graph(planning_state, planning_graph, root)
    assert [
        record.id for record in planning_graph.internal_ready_tasks(graph, "010")
    ] == [
        "012",
        "011",
    ]
    assert planning_graph.priority_weight("critical") > planning_graph.priority_weight(
        "high"
    )


#: The exact Now block a batch-free corpus rendered before the two readiness
#: answers existed. It is the compatibility control: at zero batches the global
#: answer, the ordering key, the continuation fallback and the check verdict must
#: reproduce these rows byte for byte.
ZERO_BATCH_NOW_BLOCK = [
    "<!-- BEGIN:now -->",
    "<!-- Generated by `.ai/tools/roadmap.py render` from `.ai/roadmap.yaml` and "
    "open tasks. Do not edit inside the markers. -->",
    "",
    "| Milestone | Status | Owner | Open tasks | Next action |",
    "| --- | --- | --- | --- | --- |",
    "| [M1](roadmap/r-pwf.md#m1) | in-progress | tech-lead | 1 | 001 - Task 001 |",
    "| [M2](roadmap/r-pwf.md#m2) | in-progress | tech-lead | 0 | Acceptance gate: "
    "no open task; 1 delivered task(s) await acceptance |",
    "| [M3](roadmap/r-pwf.md#m3) | in-progress | tech-lead | 1 | 003 blocked - the "
    "maintainer rules on the rollout |",
    "| [M5](roadmap/r-pwf.md#m5) | in-progress | tech-lead | 2 | 007 waits on open "
    "work |",
    "| [M4](roadmap/r-pwf.md#m4) | blocked | tech-lead | 1 | the maintainer "
    "supplies the input |",
    "<!-- END:now -->",
]


def test_zero_batch_render_is_byte_identical(
    planning_state: types.ModuleType,
    planning_graph: types.ModuleType,
    roadmap: types.ModuleType,
    tmp_path: Path,
) -> None:
    """Every continuation shape renders the exact row it rendered before."""
    root = _repository(
        tmp_path,
        milestones=[
            _milestone(id="M1"),
            _milestone(id="M2"),
            _milestone(id="M3"),
            _milestone(
                id="M4",
                status="blocked",
                blocked_by="the maintainer supplies the input",
            ),
            _milestone(id="M5"),
        ],
        tasks=[
            ("todo", _task("001")),
            ("done", _task("002", status="done", roadmap_milestone="M2")),
            (
                "todo",
                _task(
                    "003",
                    roadmap_milestone="M3",
                    blocked_by=["the maintainer rules on the rollout"],
                ),
            ),
            ("todo", _task("004", roadmap_milestone="M4")),
            ("todo", _task("005", roadmap_milestone="M5", depends_on=["007"])),
            ("todo", _task("007", roadmap_milestone="M5", status="in-progress")),
        ],
    )
    registry = roadmap.load_registry(root)
    corpus = planning_state.load_corpus(root)
    graph = planning_graph.build_graph(corpus)
    block = roadmap.render_region(
        registry,
        roadmap.load_tasks(root, corpus.tasks),
        graph,
    )
    assert block == ZERO_BATCH_NOW_BLOCK
    assert {
        milestone.identifier: roadmap.next_action(graph, milestone.identifier)
        for milestone in registry.milestones
    } == {
        "M1": "001 - Task 001",
        "M2": "Acceptance gate: no open task; 1 delivered task(s) await acceptance",
        "M3": "003 blocked - the maintainer rules on the rollout",
        "M4": "the maintainer supplies the input",
        "M5": "007 waits on open work",
    }
    assert [
        (finding.check, finding.subject, finding.reference)
        for finding in planning_graph.integrity_findings(graph)
    ] == [
        ("milestone-continuation", "M2", ""),
        ("milestone-continuation", "M5", ""),
    ]
    assert planning_graph.ready_tasks(graph) and all(
        record.batch_parent is None for record in graph.tasks.values()
    )


def test_live_now_block_is_the_generated_document(
    planning_state: types.ModuleType,
    planning_graph: types.ModuleType,
    roadmap: types.ModuleType,
) -> None:
    """The live Now block is exactly the committed region, batches included."""
    registry = roadmap.load_registry(_REPO_ROOT)
    corpus = planning_state.load_corpus(_REPO_ROOT)
    graph = planning_graph.build_graph(corpus)
    tasks = roadmap.load_tasks(_REPO_ROOT, corpus.tasks)
    rendered = roadmap.render_region(registry, tasks, graph)
    document = (_REPO_ROOT / ROADMAP_DOC).read_text(encoding="utf-8").splitlines()
    start = document.index("<!-- BEGIN:now -->")
    end = document.index("<!-- END:now -->")
    assert rendered == document[start : end + 1]
    for milestone in registry.milestones:
        if milestone.status not in roadmap.NOW_STATUS_ORDER:
            continue
        prefix = f"| [{milestone.identifier}]("
        cell = next(line for line in rendered if line.startswith(prefix))
        assert cell.rsplit(" | ", 1)[-1].rstrip(" |") == (
            planning_graph.milestone_continuation(graph, milestone.identifier).text
        )
    # The live corpus now admits execution batches, so membership is derived
    # from the records and no member is ever offered as a global entry. The
    # expectation is derived from the corpus rather than pinned to a snapshot.
    parents = {
        task.batch_parent for task in corpus.tasks if task.batch_parent is not None
    }
    assert parents, "the live corpus exercises batch membership"
    expected = {
        parent_id: tuple(
            task.id for task in corpus.tasks if task.batch_parent == parent_id
        )
        for parent_id in parents
    }
    assert dict(graph.batch_children) == expected
    assert all(
        record.batch_parent is None for record in planning_graph.ready_tasks(graph)
    )


#: The integrity findings the live corpus published before the execution-batch
#: and outcome-driven split that are not derived from the current corpus: the
#: two `milestone-continuation` rows for the milestones that already awaited
#: acceptance. They are the compatibility baseline the derivation below extends
#: but never replaces, so a regression that drops one fails here even when the
#: corpus would not derive it again. Invalid `dependency` edges are not pinned
#: here: durable receipts and lawful acceptances retire them, so that class is
#: derived from the loaded graph's unresolved prerequisite problems instead.
PRE_SPLIT_FINDINGS: tuple[tuple[str, str, str], ...] = (
    ("milestone-continuation", "IA-01", ""),
    ("milestone-continuation", "PA-ING-05", ""),
)


def _finding_triples(findings: Any) -> tuple[tuple[str, str, str], ...]:
    """Return the ``(check, subject, reference)`` triples of one finding set."""
    return tuple(
        sorted(
            (finding.check, finding.subject, finding.reference) for finding in findings
        )
    )


def _derived_findings(
    planning_graph: types.ModuleType,
    graph: Any,
    baseline: tuple[tuple[str, str, str], ...],
) -> tuple[tuple[str, str, str], ...]:
    """Return the findings one corpus is expected to publish, derived from it.

    A live corpus grows lawfully, so an observer may not pin a finding count: a
    record admitted with the state it really holds changes what the engine
    publishes without any defect, and a test reddened by that growth is the
    defect. ``399`` repaired two such live assertions at ``177cb192``, and the
    sibling repair at ``40eaf034`` stopped pinning the live claim count for the
    same reason. The expectation is therefore the named ``baseline`` plus one
    rule per class, applied to the corpus the engine just loaded:

    * every unresolved prerequisite problem the loaded graph holds for a task
      publishes exactly one ``dependency`` finding naming that reference, so a
      durable archive receipt or a lawful cancellation that resolves a
      historical edge is never pinned as a finding;
    * every resolved task prerequisite that names a cancelled or superseded
      target without an archive receipt publishes the same ``dependency``
      finding, because those states never satisfy a dependent;
    * a milestone that is ``in-progress`` with no open task publishes exactly one
      ``milestone-continuation`` finding, because nothing distinguishes its
      acceptance from its abandonment, and a current milestone whose
      ``milestone_continuation`` is ``pending_work`` publishes the same finding,
      because open tasks exist but none is ready and no blocker, decision or
      acceptance action is named;
    * an active objective with no ready task serving it and no stored
      continuation publishes exactly one ``continuity`` finding;
    * an active objective whose stored ``planned_stage`` trigger the engine's
      ``trigger_met`` reports met publishes the same ``continuity`` finding,
      because a placeholder whose trigger has passed is stale;
    * an active objective whose stored continuation has an elapsed due date and
      a deferred objective whose disposition ``review_by`` has elapsed publish
      that same ``continuity`` finding, using the engine's own due-date rule.

    A class that gains a further sub-rule adds that rule here when the corpus
    first exercises it. The comparison stays an equality, so no finding is
    tolerated silently.
    """
    expected = set(baseline)
    for task_id in sorted(graph.tasks):
        for resolution in graph.problems.get(task_id, ()):
            expected.add((
                planning_graph.CHECK_DEPENDENCY,
                task_id,
                resolution.reference,
            ))
        for resolution in graph.prerequisites.get(task_id, ()):
            if not resolution.resolved or resolution.receipt is not None:
                continue
            target = graph.tasks.get(resolution.target or "")
            if target is not None and target.status.strip().lower() in {
                "cancelled",
                "superseded",
            }:
                expected.add((
                    planning_graph.CHECK_DEPENDENCY,
                    task_id,
                    resolution.reference,
                ))
    for milestone_id in sorted(graph.milestones):
        milestone = graph.milestones[milestone_id]
        if milestone.status not in planning_graph.CURRENT_MILESTONE_STATUSES:
            continue
        if milestone.status == "in-progress" and not graph.open_tasks(
            milestone_id=milestone_id
        ):
            expected.add((
                planning_graph.CHECK_MILESTONE_CONTINUATION,
                milestone_id,
                "",
            ))
            continue
        continuation = planning_graph.milestone_continuation(graph, milestone_id)
        if continuation.kind == "pending_work":
            expected.add((
                planning_graph.CHECK_MILESTONE_CONTINUATION,
                milestone_id,
                "",
            ))
    for objective in graph.objectives:
        if objective.state == "deferred":
            disposition = objective.disposition
            if disposition is not None and planning_graph._due_elapsed(
                disposition.review_by
            ):
                expected.add((
                    planning_graph.CHECK_CONTINUITY,
                    objective.id,
                    "",
                ))
            continue
        if objective.state != "active":
            continue
        if objective.continuation is None and not planning_graph.ready_tasks(
            graph, objective_id=objective.id
        ):
            expected.add((planning_graph.CHECK_CONTINUITY, objective.id, ""))
        stored = objective.continuation
        if stored is None:
            continue
        if stored.kind == "planned_stage" and planning_graph.trigger_met(
            graph, stored.trigger
        ):
            expected.add((planning_graph.CHECK_CONTINUITY, objective.id, ""))
        if planning_graph._due_elapsed(stored.due):
            expected.add((planning_graph.CHECK_CONTINUITY, objective.id, ""))
    return tuple(sorted(expected))


def test_live_graph_findings_are_derived_from_the_corpus(
    planning_state: types.ModuleType,
    planning_graph: types.ModuleType,
    roadmap: types.ModuleType,
) -> None:
    """The live findings are exactly what the loaded corpus predicts.

    No count is pinned and nothing is filtered: the expectation is the pre-split
    baseline plus every class the corpus itself justifies, compared as an
    equality against what the engine publishes.

    ``RTN-01`` carries a ``milestone-continuation`` warning by design, and it is
    accepted pre-acceptance rather than repaired. A milestone record stores no
    continuation, so no writer can clear the row short of acceptance; its only
    task ``427`` is delivered and independently verified ``ACCEPTED``
    (``.ai/tasks/validation/RTN-01-retention-scope.md``); its ``Now`` cell
    already renders the acceptance gate; ``IA-01`` and ``PA-ING-05`` carry the
    same warning with their owners; and ``AMD-01`` carried its pre-acceptance
    warnings until its acceptance at ``790529c1``. The owner of the determination
    is ``tech-lead``, the milestone owner, and the maintainer's acceptance of
    ``RTN-01`` is the event that retires the warning. No task is invented to
    hold the milestone open.
    """
    graph = _live(planning_state, planning_graph)
    findings = planning_graph.integrity_findings(graph)
    expected = _derived_findings(planning_graph, graph, PRE_SPLIT_FINDINGS)
    assert set(PRE_SPLIT_FINDINGS) <= set(expected)
    assert _finding_triples(findings) == expected
    published = roadmap.run_checks(_REPO_ROOT)
    assert [finding for finding in published if finding.level == "FAIL"] == []
    # The wiring control: the lane publishes every finding the engine produces,
    # once each and with the detail the engine renders, and nothing the
    # derivation does not predict.
    assert sorted(
        (finding.check, finding.detail)
        for finding in published
        if finding.check in planning_graph.GRAPH_CHECKS
    ) == sorted((finding.check, finding.detail) for finding in findings)


def test_a_lawful_corpus_growth_predicts_the_new_findings(
    planning_state: types.ModuleType,
    planning_graph: types.ModuleType,
    tmp_path: Path,
) -> None:
    """One admitted milestone and objective predict exactly two more findings.

    The same helper the live test calls produces the expectation, and no literal
    is edited to accommodate the growth: the added facts are the only change.
    """
    before = _derived_findings(
        planning_graph,
        _graph(planning_state, planning_graph, _repository(tmp_path / "before")),
        (),
    )
    assert before == ()
    grown = _graph(
        planning_state,
        planning_graph,
        _repository(
            tmp_path / "grown",
            milestones=[_milestone(), _milestone(id="M2", title="Milestone two")],
            objectives=[_objective()],
        ),
    )
    after = _derived_findings(planning_graph, grown, ())
    assert set(after) - set(before) == {
        ("milestone-continuation", "M2", ""),
        ("continuity", "OBJ-001", ""),
    }
    assert len(after) == len(before) + 2
    assert _finding_triples(planning_graph.integrity_findings(grown)) == after


def test_derived_expectation_models_stale_stage_overdue_and_deferred_review(
    planning_state: types.ModuleType,
    planning_graph: types.ModuleType,
    tmp_path: Path,
) -> None:
    """The stale-stage, overdue-continuation and deferred-review rules derive findings.

    Every expectation is derived from the fixture's authoritative dates and
    triggers: the met trigger and elapsed dates add one ``continuity`` finding
    each, while the unmet text trigger and future dates add none.
    """
    root = _repository(
        tmp_path,
        objectives=[
            _objective(
                id="OBJ-101",
                continuation={
                    "kind": "planned_stage",
                    "title": "Stale placeholder",
                    "owner": "tech-lead",
                    "trigger": "2020-01-01",
                },
            ),
            _objective(
                id="OBJ-102",
                continuation={
                    "kind": "pending_decision",
                    "title": "Overdue decision",
                    "owner": "tech-lead",
                    "decision_request": "The owner rules on the request",
                    "due": date(2020, 1, 1),
                },
            ),
            _objective(
                id="OBJ-103",
                continuation={
                    "kind": "planned_stage",
                    "title": "Open stage",
                    "owner": "tech-lead",
                    "trigger": "an unobservable condition",
                },
            ),
            _objective(
                id="OBJ-104",
                continuation={
                    "kind": "pending_decision",
                    "title": "Current decision",
                    "owner": "tech-lead",
                    "decision_request": "The owner rules on the request",
                    "due": date(2099, 1, 1),
                },
            ),
            _objective(
                id="OBJ-105",
                state="deferred",
                disposition={
                    "decided_by": "maintainer",
                    "decided_at": date(2026, 1, 1),
                    "rationale": "Awaiting an owner ruling.",
                    "reentry_when": "The ruling is recorded",
                    "review_by": date(2020, 1, 1),
                },
            ),
            _objective(
                id="OBJ-106",
                state="deferred",
                disposition={
                    "decided_by": "maintainer",
                    "decided_at": date(2026, 1, 1),
                    "rationale": "Awaiting a future review.",
                    "reentry_when": "The review date passes",
                    "review_by": date(2099, 1, 1),
                },
            ),
        ],
    )
    graph = _graph(planning_state, planning_graph, root)
    expected = _derived_findings(planning_graph, graph, ())
    findings = planning_graph.integrity_findings(graph)
    assert _finding_triples(findings) == expected
    assert {
        subject
        for check, subject, _reference in expected
        if check == planning_graph.CHECK_CONTINUITY
    } == {"OBJ-101", "OBJ-102", "OBJ-105"}


def test_the_derived_expectation_cannot_tolerate_a_missing_finding(
    planning_state: types.ModuleType,
    planning_graph: types.ModuleType,
) -> None:
    """Dropping one predicted finding fails the comparison the live test makes.

    Tolerance must not become suppression: the expectation is an equality, so a
    class that stops publishing one of its findings trips the same assertion.
    """
    graph = _live(planning_state, planning_graph)
    findings = planning_graph.integrity_findings(graph)
    expected = _derived_findings(planning_graph, graph, PRE_SPLIT_FINDINGS)
    assert _finding_triples(findings) == expected
    dropped = expected[-1]
    kept = tuple(
        finding
        for finding in findings
        if (finding.check, finding.subject, finding.reference) != dropped
    )
    assert dropped not in _finding_triples(kept)
    assert _finding_triples(kept) != expected


# ---------------------------------------------------------------------------
# Downstream release after integrated acceptance (task 409)
# ---------------------------------------------------------------------------

#: One integrated-acceptance closure a done batch parent records.
ACCEPTED_CLOSURE = {
    "state": "done",
    "closed_by": "validator",
    "closed_at": date(2026, 12, 12),
    "revision": "abc1234",
    "evidence": ["AC1: integrated outcome proven at the pinned revision"],
}


def _move(root: Path, record: dict[str, Any], target: str) -> None:
    """Move one task record between queues, replacing its file in ``target``."""
    source = root / ".ai/tasks/todo" / f"{record['id']}-task.yaml"
    if source.is_file():
        source.unlink()
    _write(root, f".ai/tasks/{target}/{record['id']}-task.yaml", _dump(record))


def _reopen(root: Path, record: dict[str, Any]) -> None:
    """Return one delivered record to ``todo/`` with a pending status."""
    delivered = root / ".ai/tasks/done" / f"{record['id']}-task.yaml"
    delivered.unlink(missing_ok=True)
    _write(
        root,
        f".ai/tasks/todo/{record['id']}-task.yaml",
        _dump({**record, "status": "pending"}),
    )


def _accepted_parent(
    root: Path,
    identifier: str = "010",
    *,
    members: tuple[dict[str, Any], ...] = (),
) -> None:
    """Deliver a parent and its members so the parent claims integrated acceptance."""
    _move(
        root,
        _batch(
            identifier,
            status="done",
            closure=ACCEPTED_CLOSURE,
            executor="implementor",
        ),
        "done",
    )
    for member in members:
        _move(root, {**member, "status": "done"}, "done")


def test_a_dependent_is_ready_only_after_the_parents_integrated_acceptance(
    planning_state: types.ModuleType,
    planning_graph: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A crossing prerequisite waits for the acceptance, then releases normally."""
    member = _member("011", "010")
    root = _repository(
        tmp_path,
        tasks=[
            ("todo", _batch("010", status="in-progress")),
            ("todo", member),
            ("todo", _member("012", "010")),
            ("todo", _task("020", depends_on=["011"])),
        ],
    )
    graph = _graph(planning_state, planning_graph, root)
    answer = planning_graph.readiness(graph, "020")
    assert answer.state == "pending"
    assert not answer.is_ready
    assert answer.unsatisfied == ("010 integrated acceptance",)
    assert "waits on 010 integrated acceptance" in answer.reasons[0]
    assert "020" not in [record.id for record in planning_graph.ready_tasks(graph)]

    _accepted_parent(root, members=(member, _member("012", "010")))
    graph = _graph(planning_state, planning_graph, root)
    accepted = planning_graph.readiness(graph, "020")
    assert accepted.state == "ready"
    assert accepted.is_ready
    assert [record.id for record in planning_graph.ready_tasks(graph)] == ["020"]


def test_a_refused_parent_blocks_its_dependents_with_the_code(
    planning_state: types.ModuleType,
    planning_graph: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A reopened member invalidates the claim, so the dependent stays blocked."""
    member = _member("011", "010")
    root = _repository(
        tmp_path,
        tasks=[
            ("todo", _batch("010", status="in-progress")),
            ("todo", member),
            ("todo", _member("012", "010")),
            ("todo", _task("020", depends_on=["011"])),
        ],
    )
    _accepted_parent(root, members=(member, _member("012", "010")))
    _reopen(root, member)
    graph = _graph(planning_state, planning_graph, root)
    assert (
        planning_graph.integrated_acceptance_refusal(graph, graph.tasks["010"])
        == planning_graph.BATCH_MEMBER_REOPENED
    )
    answer = planning_graph.readiness(graph, "020")
    assert answer.state == "blocked"
    assert "010" in answer.reasons[0]
    assert planning_graph.BATCH_MEMBER_REOPENED in answer.reasons[0]
    assert not answer.is_ready

    continuation = planning_graph.milestone_continuation(graph, "M1")
    assert continuation.kind == "blocker"
    assert continuation.text.startswith(
        "010 recorded done, but its integrated acceptance is refused"
    )
    assert planning_graph.BATCH_MEMBER_REOPENED in continuation.text
    assert continuation.task_ids == ("010",)


def test_a_members_done_never_releases_an_outside_dependent(
    planning_state: types.ModuleType,
    planning_graph: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A delivered member releases nothing outside its own batch."""
    root = _repository(
        tmp_path,
        tasks=[
            ("todo", _batch("010", status="in-progress")),
            ("done", _member("011", "010", status="done")),
            ("todo", _member("012", "010")),
            ("todo", _task("020", depends_on=["011"])),
        ],
    )
    graph = _graph(planning_state, planning_graph, root)
    answer = planning_graph.readiness(graph, "020")
    assert answer.state == "pending"
    assert not answer.is_ready
    assert "010 integrated acceptance" in answer.reasons[0]
    # The internal answer still orders the next member by its delivered sibling.
    assert [
        record.id for record in planning_graph.internal_ready_tasks(graph, "010")
    ] == ["012"]
    assert "020" not in [record.id for record in planning_graph.ready_tasks(graph)]


def test_a_cancelled_member_does_not_satisfy_an_outside_dependent(
    planning_state: types.ModuleType,
    planning_graph: types.ModuleType,
    tmp_path: Path,
) -> None:
    """Cancellation is not a proof: the dependent still waits for the acceptance."""
    root = _repository(
        tmp_path,
        tasks=[
            ("todo", _batch("010", status="in-progress")),
            ("done", _member("011", "010", status="cancelled")),
            ("todo", _member("012", "010")),
            ("todo", _task("020", depends_on=["011"])),
        ],
    )
    graph = _graph(planning_state, planning_graph, root)
    answer = planning_graph.readiness(graph, "020")
    assert not answer.is_ready
    assert "010 integrated acceptance" in answer.reasons[0]
    reasons = [
        finding.reason for finding in _details(planning_graph, graph, "dependency")
    ]
    assert any("is cancelled and never satisfies" in reason for reason in reasons)


def test_a_sibling_edge_inside_the_batch_is_still_ordered_by_completion(
    planning_state: types.ModuleType,
    planning_graph: types.ModuleType,
    tmp_path: Path,
) -> None:
    """The crossing rule does not disturb the internal member order."""
    root = _repository(
        tmp_path,
        tasks=[
            ("todo", _batch("010", status="in-progress")),
            ("done", _member("011", "010", status="done")),
            ("todo", _member("012", "010", depends_on=["011"])),
            ("todo", _task("020", depends_on=["010"])),
        ],
    )
    graph = _graph(planning_state, planning_graph, root)
    assert [
        record.id for record in planning_graph.internal_ready_tasks(graph, "010")
    ] == ["012"]
    # A dependent that names the parent waits for the acceptance, not the file.
    waiting = planning_graph.readiness(graph, "020")
    assert waiting.state == "pending"
    assert "010 integrated acceptance" in waiting.reasons[0]

    _accepted_parent(root, members=(_member("011", "010"), _member("012", "010")))
    graph = _graph(planning_state, planning_graph, root)
    assert planning_graph.readiness(graph, "020").is_ready
