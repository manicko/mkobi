"""Contract tests for objective admission and the lifecycle transitions.

The module under test is ``.ai/tools/planning_lifecycle.py``; the write protocol
it delegates to is ``.ai/tools/planning_write.py`` and the model is
``.ai/tools/planning_state.py``. ``.ai/tools`` is put on ``sys.path`` so the
sibling imports resolve, and each module is registered in ``sys.modules`` before
``exec_module``. Every fixture is a miniature repository under ``tmp_path``; no
application module is imported, so the suite runs on a host without ``libmagic``.

The scenarios are the milestone's own: A01 (admit before discovery, then attach
a finding), A06 (achievement refused for an unproven mandatory criterion even
when every task is done, and refused for self-acceptance), A07 (an incomplete or
expired deferral, re-entry, a missing or cyclic successor), A17 (an interrupted
transaction replays to one consistent state) and A18 (a stale writer is refused
with the first write intact, and a rerun is a no-op). Every refusal code the
module declares is exercised, because a refusal that has never fired is not a
refusal.
"""

from __future__ import annotations

import importlib.util
import sys
import types
from datetime import date
from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[1]
_TOOLS = _REPO_ROOT / ".ai" / "tools"
STATE_PATH = _TOOLS / "planning_state.py"
WRITE_PATH = _TOOLS / "planning_write.py"
LIFECYCLE_PATH = _TOOLS / "planning_lifecycle.py"
GRAPH_PATH = _TOOLS / "planning_graph.py"
ROADMAP_PATH = _TOOLS / "roadmap.py"

OBJECTIVES_PATH = ".ai/objectives.yaml"
REGISTRY_PATH = ".ai/roadmap.yaml"
SOURCE = ".ai/plans/97-outcome-driven-planning-workflow.md"
SOURCE_SECTION = "The objective lifecycle"
DECIDED = date(2026, 12, 12)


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
def planning_write() -> types.ModuleType:
    """Return the write protocol the lifecycle delegates to."""
    return _load("planning_write", WRITE_PATH)


@pytest.fixture(scope="module")
def planning_lifecycle(
    planning_state: types.ModuleType,
    planning_write: types.ModuleType,
) -> types.ModuleType:
    """Return the lifecycle module under test."""
    return _load("planning_lifecycle", LIFECYCLE_PATH)


@pytest.fixture(scope="module")
def planning_graph(planning_state: types.ModuleType) -> types.ModuleType:
    """Return the shared integrity engine, for the expiry assertion."""
    return _load("planning_graph", GRAPH_PATH)


@pytest.fixture(scope="module")
def roadmap(
    planning_state: types.ModuleType,
    planning_write: types.ModuleType,
    planning_lifecycle: types.ModuleType,
    planning_graph: types.ModuleType,
) -> types.ModuleType:
    """Return the roadmap CLI module over the loaded siblings."""
    return _load("roadmap", ROADMAP_PATH)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


def _repository(tmp_path: Path) -> Path:
    """Build a miniature repository with a milestone and an empty ledger."""
    root = tmp_path / "repo"
    (root / ".ai").mkdir(parents=True)
    (root / REGISTRY_PATH).write_text(
        "version: 1\n"
        "milestones:\n"
        "- id: M1\n"
        "  track: pwf\n"
        "  title: One milestone\n"
        "  status: in-progress\n"
        "  owner: tech-lead\n",
        encoding="utf-8",
    )
    (root / OBJECTIVES_PATH).write_text(
        "# Durable original objectives.\n"
        "#\n"
        "# Write authority: the lifecycle transition writer.\n"
        "\n"
        "version: 1\n"
        "objectives: []\n",
        encoding="utf-8",
    )
    return root


def _draft(planning_lifecycle: types.ModuleType, **overrides: object) -> object:
    """Return one complete admission request, overridable per test."""
    values: dict[str, object] = {
        "statement": "One product problem the planning workflow must solve.",
        "owner": "tech-lead",
        "kind": "product",
        "milestone": "M1",
        "scope": "The planning tooling.",
        "criteria": (
            planning_lifecycle.CriterionDraft(id="C1", statement="First criterion."),
            planning_lifecycle.CriterionDraft(id="C2", statement="Second criterion."),
        ),
        "sources": (
            planning_lifecycle.SourceDraft(
                source=SOURCE,
                section=SOURCE_SECTION,
            ),
        ),
    }
    values.update(overrides)
    return planning_lifecycle.ObjectiveDraft(**values)


def _admit(
    planning_lifecycle: types.ModuleType,
    root: Path,
    **overrides: object,
) -> object:
    """Admit one objective and write it, returning the transition."""
    transition = planning_lifecycle.admit_objective(
        root,
        _draft(planning_lifecycle, **overrides),
    )
    planning_lifecycle.apply_transition(root, transition)
    return transition


def _evidence(planning_lifecycle: types.ModuleType) -> tuple[object, ...]:
    """Return one pinned proof for every criterion of the base draft."""
    return (
        planning_lifecycle.EvidenceDraft(
            criterion="C1",
            path="tests/test_planning_lifecycle.py",
            revision="b3eff30",
            observed="the admission test passes",
        ),
        planning_lifecycle.EvidenceDraft(
            criterion="C2",
            path=".ai/tools/planning_state.py",
            revision="b3eff30",
            observed="the loader refuses a duplicate id",
        ),
    )


def _objective(
    planning_state: types.ModuleType,
    root: Path,
    identifier: str = "OBJ-001",
) -> object:
    """Return one objective from the ledger on disk."""
    for record in planning_state.load_objectives(root, []).objectives:
        if record.id == identifier:
            return record
    raise AssertionError(f"{identifier} is not in the ledger")


def _delivered_task(root: Path, identifier: str) -> None:
    """Write one terminal task that serves OBJ-001."""
    directory = root / ".ai" / "tasks" / "done"
    directory.mkdir(parents=True, exist_ok=True)
    (directory / f"{identifier}-fixture.yaml").write_text(
        f"id: '{identifier}'\n"
        f'title: "Fixture task {identifier}"\n'
        "type: implementation\n"
        "status: done\n"
        "priority: high\n"
        "roadmap_milestone: M1\n"
        "objective: OBJ-001\n",
        encoding="utf-8",
    )


def _tmp_tree(root: Path) -> dict[str, bytes]:
    """Return every byte under the scratch area and the objective ledger."""
    snapshot: dict[str, bytes] = {}
    scratch = root / ".ai" / "tmp"
    paths = [root / OBJECTIVES_PATH]
    if scratch.is_dir():
        paths.extend(sorted(path for path in scratch.rglob("*") if path.is_file()))
    for path in paths:
        if path.is_file():
            snapshot[path.relative_to(root).as_posix()] = path.read_bytes()
    return snapshot


# ---------------------------------------------------------------------------
# A01 - admission before discovery
# ---------------------------------------------------------------------------


def test_a01_admission_precedes_findings_and_attachment_keeps_identity(
    planning_state: types.ModuleType,
    planning_lifecycle: types.ModuleType,
    tmp_path: Path,
) -> None:
    """An objective admitted with no findings keeps its identity when one lands."""
    root = _repository(tmp_path)
    _admit(planning_lifecycle, root)
    before = _objective(planning_state, root)
    assert before.sources[0].findings == ()

    transition = planning_lifecycle.amend_objective(
        root,
        "OBJ-001",
        actor="tech-lead",
        rationale="Discovery assigned finding PWF-01 to the admitted source.",
        field="sources",
        findings=[(SOURCE, "PWF-01")],
        decided_at=DECIDED,
    )
    planning_lifecycle.apply_transition(root, transition)

    after = _objective(planning_state, root)
    assert after.id == before.id
    assert after.statement == before.statement
    assert after.criteria == before.criteria
    assert after.owner == before.owner
    assert after.sources[0].source == before.sources[0].source
    assert after.sources[0].section == before.sources[0].section
    assert after.sources[0].findings == ("PWF-01",)
    assert after.amendments[-1].field == "sources"
    assert after.amendments[-1].actor == "tech-lead"


# ---------------------------------------------------------------------------
# A06 - achievement is never task completion
# ---------------------------------------------------------------------------


def test_a06_all_tasks_done_but_a_criterion_unproven_is_refused(
    planning_state: types.ModuleType,
    planning_lifecycle: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A closed task queue is not evidence: the unproven criterion is named."""
    root = _repository(tmp_path)
    _admit(planning_lifecycle, root)
    _delivered_task(root, "9001")
    _delivered_task(root, "9002")
    tasks = planning_state.load_tasks(root, [])
    assert tasks and all(record.is_terminal for record in tasks)

    with pytest.raises(planning_lifecycle.TransitionRefusal) as caught:
        planning_lifecycle.achieve_objective(
            root,
            "OBJ-001",
            decided_by="validator",
            summary="Everything the milestone planned is built.",
            rationale="The task queue is empty.",
            evidence=_evidence(planning_lifecycle)[:1],
            decided_at=DECIDED,
        )
    assert caught.value.code == "missing-evidence"
    assert "C2" in caught.value.detail
    assert _objective(planning_state, root).state == "active"


def test_a06_a_valid_achievement_preserves_result_decider_and_date(
    planning_state: types.ModuleType,
    planning_lifecycle: types.ModuleType,
    tmp_path: Path,
) -> None:
    """Pinned evidence per mandatory criterion records the outcome and is repeatable."""
    root = _repository(tmp_path)
    _admit(planning_lifecycle, root)
    transition = planning_lifecycle.achieve_objective(
        root,
        "OBJ-001",
        decided_by="validator",
        summary="Both criteria are proven at the pinned revision.",
        rationale="Reviewed the evidence at b3eff30.",
        evidence=_evidence(planning_lifecycle),
        decided_at=DECIDED,
    )
    planning_lifecycle.apply_transition(root, transition)

    record = _objective(planning_state, root)
    assert record.state == "achieved"
    assert record.result.summary == "Both criteria are proven at the pinned revision."
    assert {entry.criterion for entry in record.result.evidence} == {"C1", "C2"}
    assert all(entry.revision == "b3eff30" for entry in record.result.evidence)
    assert record.disposition.decided_by == "validator"
    assert record.disposition.decided_at == DECIDED

    repeated = planning_lifecycle.achieve_objective(
        root,
        "OBJ-001",
        decided_by="validator",
        summary="Both criteria are proven at the pinned revision.",
        rationale="Reviewed the evidence at b3eff30.",
        evidence=_evidence(planning_lifecycle),
        decided_at=DECIDED,
    )
    assert repeated.noop
    assert (
        planning_lifecycle.apply_transition(root, repeated).applied == ()
    )


def test_a06_achievement_refuses_self_acceptance_and_an_implementor(
    planning_lifecycle: types.ModuleType,
    tmp_path: Path,
) -> None:
    """The owner cannot accept its own objective, and an implementor cannot decide."""
    root = _repository(tmp_path)
    _admit(planning_lifecycle, root, owner="validator")
    with pytest.raises(planning_lifecycle.TransitionRefusal) as caught:
        planning_lifecycle.achieve_objective(
            root,
            "OBJ-001",
            decided_by="validator",
            summary="Built.",
            rationale="The owner signs off.",
            evidence=_evidence(planning_lifecycle),
            decided_at=DECIDED,
        )
    assert caught.value.code == "self-acceptance"

    with pytest.raises(planning_lifecycle.TransitionRefusal) as caught:
        planning_lifecycle.achieve_objective(
            root,
            "OBJ-001",
            decided_by="implementor",
            summary="Built.",
            rationale="The author signs off.",
            evidence=_evidence(planning_lifecycle),
            decided_at=DECIDED,
        )
    assert caught.value.code == "unauthorised-decider"


# ---------------------------------------------------------------------------
# A07 - deferral, re-entry and supersession
# ---------------------------------------------------------------------------


def test_a07_an_incomplete_deferral_is_refused(
    planning_lifecycle: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A deferral without a reason, a re-entry condition or a review date fails."""
    root = _repository(tmp_path)
    _admit(planning_lifecycle, root)
    base = {
        "decided_by": "validator",
        "rationale": "The decision is not ready.",
        "reentry_when": "The owner rules on the open question.",
        "review_by": date(2027, 1, 11),
        "decided_at": DECIDED,
    }
    for override, expected in (
        ({"decided_by": ""}, "missing-field"),
        ({"rationale": ""}, "missing-field"),
        ({"reentry_when": ""}, "missing-reentry"),
        ({"review_by": None}, "missing-review-by"),
    ):
        values = dict(base)
        values.update(override)
        with pytest.raises(planning_lifecycle.TransitionRefusal) as caught:
            planning_lifecycle.defer_objective(root, "OBJ-001", **values)
        assert caught.value.code == expected


def test_a07_a_deferral_exposes_its_review_date_and_reentry_keeps_history(
    planning_state: types.ModuleType,
    planning_lifecycle: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A valid deferral is dated, and re-entry restores active with its history."""
    root = _repository(tmp_path)
    _admit(planning_lifecycle, root)
    before = _objective(planning_state, root)
    deferred = planning_lifecycle.defer_objective(
        root,
        "OBJ-001",
        decided_by="validator",
        rationale="The owner decision is still open.",
        reentry_when="The owner rules on the open question.",
        review_by=date(2027, 1, 11),
        decided_at=DECIDED,
    )
    planning_lifecycle.apply_transition(root, deferred)
    record = _objective(planning_state, root)
    assert record.state == "deferred"
    assert record.disposition.review_by == date(2027, 1, 11)
    assert record.disposition.reentry_when == "The owner rules on the open question."

    reopened = planning_lifecycle.reopen_objective(
        root,
        "OBJ-001",
        actor="tech-lead",
        rationale="The owner ruled on the open question.",
        decided_at=date(2027, 1, 12),
    )
    planning_lifecycle.apply_transition(root, reopened)
    record = _objective(planning_state, root)
    assert record.state == "active"
    assert record.disposition is None
    assert record.id == before.id
    assert record.statement == before.statement
    assert record.criteria == before.criteria
    assert [item.field for item in record.amendments] == ["state"]
    assert record.amendments[-1].actor == "tech-lead"


def test_a_rejection_is_recorded_and_can_be_reopened(
    planning_state: types.ModuleType,
    planning_lifecycle: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A rejection carries its decider and reason; a re-entry keeps them as history."""
    root = _repository(tmp_path)
    _admit(planning_lifecycle, root)
    with pytest.raises(planning_lifecycle.TransitionRefusal) as caught:
        planning_lifecycle.reject_objective(
            root,
            "OBJ-001",
            decided_by="maintainer",
            rationale="",
            decided_at=DECIDED,
        )
    assert caught.value.code == "missing-field"

    rejected = planning_lifecycle.reject_objective(
        root,
        "OBJ-001",
        decided_by="maintainer",
        rationale="Refused: the workflow is out of scope.",
        decided_at=DECIDED,
    )
    planning_lifecycle.apply_transition(root, rejected)
    record = _objective(planning_state, root)
    assert record.state == "rejected"
    assert record.disposition.decided_by == "maintainer"

    reopened = planning_lifecycle.reopen_objective(
        root,
        "OBJ-001",
        actor="tech-lead",
        rationale="The maintainer reversed the scope decision.",
        decided_at=date(2027, 1, 12),
    )
    planning_lifecycle.apply_transition(root, reopened)
    record = _objective(planning_state, root)
    assert record.state == "active"
    assert [item.field for item in record.amendments] == ["state"]


def test_a07_an_expired_deferral_is_reported_by_the_continuity_check(
    planning_state: types.ModuleType,
    planning_lifecycle: types.ModuleType,
    planning_graph: types.ModuleType,
    tmp_path: Path,
) -> None:
    """An elapsed review date is the graph's finding, not a second implementation."""
    root = _repository(tmp_path)
    _admit(planning_lifecycle, root)
    expired = planning_lifecycle.defer_objective(
        root,
        "OBJ-001",
        decided_by="validator",
        rationale="Waiting on a decision nobody made.",
        reentry_when="The decision is made.",
        review_by=date(2020, 1, 1),
        decided_at=DECIDED,
    )
    planning_lifecycle.apply_transition(root, expired)

    corpus = planning_state.load_corpus(root)
    graph = planning_graph.build_graph(corpus)
    findings = [
        finding
        for finding in planning_graph.integrity_findings(graph)
        if finding.check == planning_graph.CHECK_CONTINUITY
    ]
    assert any(
        finding.subject == "OBJ-001" and "2020-01-01" in finding.reason
        for finding in findings
    )


def test_a07_supersession_refuses_a_missing_unknown_or_cyclic_successor(
    planning_lifecycle: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A successor must exist, must not be the objective and must not loop."""
    root = _repository(tmp_path)
    _admit(planning_lifecycle, root)
    _admit(planning_lifecycle, root)
    base = {
        "decided_by": "validator",
        "rationale": "The successor carries the remaining scope.",
        "decided_at": DECIDED,
    }
    for successor, expected in (
        ("", "missing-successor"),
        ("OBJ-009", "unknown-objective"),
        ("OBJ-001", "successor-cycle"),
    ):
        with pytest.raises(planning_lifecycle.TransitionRefusal) as caught:
            planning_lifecycle.supersede_objective(
                root,
                "OBJ-001",
                successor=successor,
                **base,
            )
        assert caught.value.code == expected

    first = planning_lifecycle.supersede_objective(
        root,
        "OBJ-001",
        successor="OBJ-002",
        **base,
    )
    planning_lifecycle.apply_transition(root, first)
    with pytest.raises(planning_lifecycle.TransitionRefusal) as caught:
        planning_lifecycle.supersede_objective(
            root,
            "OBJ-002",
            successor="OBJ-001",
            **base,
        )
    assert caught.value.code == "successor-cycle"


# ---------------------------------------------------------------------------
# Amendments
# ---------------------------------------------------------------------------


def test_an_in_place_rewrite_of_a_protected_field_is_refused(
    planning_lifecycle: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A statement, a criterion, the scope or the sources are never rewritten."""
    root = _repository(tmp_path)
    _admit(planning_lifecycle, root)
    for field in ("statement", "criteria", "scope", "sources"):
        with pytest.raises(planning_lifecycle.TransitionRefusal) as caught:
            planning_lifecycle.amend_objective(
                root,
                "OBJ-001",
                actor="tech-lead",
                rationale="The criterion is too strict.",
                field=field,
                replacement="A weaker criterion.",
                decided_at=DECIDED,
            )
        assert caught.value.code == "protected-field"


def test_a_valid_amendment_appends_without_touching_the_original(
    planning_state: types.ModuleType,
    planning_lifecycle: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A bare amendment is attributed history; the admitted text is untouched."""
    root = _repository(tmp_path)
    _admit(planning_lifecycle, root)
    before = _objective(planning_state, root)
    transition = planning_lifecycle.amend_objective(
        root,
        "OBJ-001",
        actor="tech-lead",
        rationale="C1 is read as covering the ledger only; the text stands.",
        field="criteria",
        decided_at=DECIDED,
    )
    planning_lifecycle.apply_transition(root, transition)
    after = _objective(planning_state, root)
    assert after.criteria == before.criteria
    assert after.statement == before.statement
    assert after.amendments[-1].field == "criteria"
    assert after.amendments[-1].date == DECIDED

    repeat = planning_lifecycle.amend_objective(
        root,
        "OBJ-001",
        actor="tech-lead",
        rationale="C1 is read as covering the ledger only; the text stands.",
        field="criteria",
        decided_at=DECIDED,
    )
    assert repeat.noop
    planning_lifecycle.apply_transition(root, repeat)
    assert len(_objective(planning_state, root).amendments) == 1


# ---------------------------------------------------------------------------
# Admission refusals and the state machine
# ---------------------------------------------------------------------------


def test_admission_refuses_an_incomplete_or_duplicate_objective(
    planning_lifecycle: types.ModuleType,
    tmp_path: Path,
) -> None:
    """Every admission rule is a refusal with its own stable code."""
    root = _repository(tmp_path)
    cases = (
        ({"kind": "initiative"}, "invalid-kind"),
        ({"kind": "maintenance"}, "maintenance-justification"),
        ({"milestone": None}, "milestone-authorisation"),
        ({"criteria": ()}, "missing-criteria"),
        (
            {
                "criteria": (
                    planning_lifecycle.CriterionDraft(id="C1", statement=""),
                )
            },
            "criterion-statement",
        ),
        (
            {
                "criteria": (
                    planning_lifecycle.CriterionDraft(
                        id="C1",
                        statement="Resolve the unknown.",
                        requires_discovery=True,
                    ),
                )
            },
            "discovery-action",
        ),
        ({"statement": ""}, "missing-field"),
    )
    for override, expected in cases:
        with pytest.raises(planning_lifecycle.TransitionRefusal) as caught:
            planning_lifecycle.admit_objective(
                root,
                _draft(planning_lifecycle, **override),
            )
        assert caught.value.code == expected

    _admit(planning_lifecycle, root, identifier="OBJ-001")
    with pytest.raises(planning_lifecycle.TransitionRefusal) as caught:
        planning_lifecycle.admit_objective(
            root,
            _draft(planning_lifecycle, identifier="OBJ-001"),
        )
    assert caught.value.code == "duplicate-id"


def test_an_unknown_objective_and_an_invalid_state_are_refused(
    planning_lifecycle: types.ModuleType,
    tmp_path: Path,
) -> None:
    """An absent id and a terminal state are both refused, naming what is wrong."""
    root = _repository(tmp_path)
    with pytest.raises(planning_lifecycle.TransitionRefusal) as caught:
        planning_lifecycle.achieve_objective(
            root,
            "OBJ-404",
            decided_by="validator",
            summary="Built.",
            rationale="proven",
            evidence=_evidence(planning_lifecycle),
            decided_at=DECIDED,
        )
    assert caught.value.code == "unknown-objective"

    _admit(planning_lifecycle, root)
    achieved = planning_lifecycle.achieve_objective(
        root,
        "OBJ-001",
        decided_by="validator",
        summary="Built.",
        rationale="proven",
        evidence=_evidence(planning_lifecycle),
        decided_at=DECIDED,
    )
    planning_lifecycle.apply_transition(root, achieved)
    with pytest.raises(planning_lifecycle.TransitionRefusal) as caught:
        planning_lifecycle.defer_objective(
            root,
            "OBJ-001",
            decided_by="validator",
            rationale="Waiting again.",
            reentry_when="Something changes.",
            review_by=date(2027, 1, 11),
            decided_at=DECIDED,
        )
    assert caught.value.code == "wrong-state"


def test_every_declared_refusal_code_is_reachable(
    planning_lifecycle: types.ModuleType,
    tmp_path: Path,
) -> None:
    """Each remaining code fires from its own input, and each is documented."""
    root = _repository(tmp_path)
    _admit(planning_lifecycle, root)
    cases = (
        (
            "invalid-date",
            lambda: planning_lifecycle.defer_objective(
                root,
                "OBJ-001",
                decided_by="validator",
                rationale="waiting",
                reentry_when="the decision is made",
                review_by="the eleventh of never",
                decided_at=DECIDED,
            ),
        ),
        (
            "unpinned-evidence",
            lambda: planning_lifecycle.achieve_objective(
                root,
                "OBJ-001",
                decided_by="validator",
                summary="Built.",
                rationale="proven",
                evidence=(
                    planning_lifecycle.EvidenceDraft(
                        criterion="C1",
                        path="tests/test_planning_lifecycle.py",
                        revision="",
                        observed="passes",
                    ),
                ),
                decided_at=DECIDED,
            ),
        ),
        (
            "unknown-criterion",
            lambda: planning_lifecycle.achieve_objective(
                root,
                "OBJ-001",
                decided_by="validator",
                summary="Built.",
                rationale="proven",
                evidence=(
                    planning_lifecycle.EvidenceDraft(
                        criterion="C9",
                        path="tests/test_planning_lifecycle.py",
                        revision="b3eff30",
                        observed="passes",
                    ),
                ),
                decided_at=DECIDED,
            ),
        ),
        (
            "unknown-source",
            lambda: planning_lifecycle.amend_objective(
                root,
                "OBJ-001",
                actor="tech-lead",
                rationale="Attach a finding.",
                field="sources",
                findings=[("a-report-that-does-not-exist.md", "F-1")],
                decided_at=DECIDED,
            ),
        ),
    )
    for expected, call in cases:
        with pytest.raises(planning_lifecycle.TransitionRefusal) as caught:
            call()
        assert caught.value.code == expected
        assert expected in planning_lifecycle.REFUSAL_CODES
        assert caught.value.action
    assert set(planning_lifecycle.REFUSAL_CODES) >= {expected for expected, _ in cases}
    assert planning_lifecycle.OBJECTIVE_STATES == (
        "active",
        "achieved",
        "deferred",
        "rejected",
        "superseded",
    )


# ---------------------------------------------------------------------------
# The command line
# ---------------------------------------------------------------------------


def _admit_arguments(root: Path) -> list[str]:
    """Return the CLI arguments that admit the base draft."""
    return [
        "objective",
        "admit",
        "--statement",
        "One product problem the planning workflow must solve.",
        "--owner",
        "tech-lead",
        "--kind",
        "product",
        "--scope",
        "The planning tooling.",
        "--milestone",
        "M1",
        "--criterion",
        "C1=First criterion.",
        "--source",
        f"{SOURCE}::{SOURCE_SECTION}",
        "--root",
        str(root),
    ]


def test_the_cli_prints_a_dry_run_diff_and_writes_nothing(
    roadmap: types.ModuleType,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Without --apply the exact diff is printed and no byte changes."""
    root = _repository(tmp_path)
    before = (root / OBJECTIVES_PATH).read_bytes()
    code = roadmap.main(_admit_arguments(root))
    output = capsys.readouterr().out
    assert code == 0
    assert "--- a/.ai/objectives.yaml" in output
    assert "+++ b/.ai/objectives.yaml" in output
    assert "dry run" in output
    assert (root / OBJECTIVES_PATH).read_bytes() == before


def test_the_cli_applies_and_rerunning_is_a_noop(
    planning_state: types.ModuleType,
    roadmap: types.ModuleType,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """--apply runs the protocol; an identical rerun writes nothing."""
    root = _repository(tmp_path)
    first = roadmap.main([*_admit_arguments(root), "--apply"])
    applied = capsys.readouterr().out
    assert first == 0
    assert "applied OBJ-001" in applied
    assert _objective(planning_state, root).id == "OBJ-001"

    defer_arguments = [
        "objective",
        "defer",
        "OBJ-001",
        "--decided-by",
        "validator",
        "--rationale",
        "The owner decision is still open.",
        "--reentry-when",
        "The owner rules on the open question.",
        "--review-by",
        "2027-01-11",
        "--date",
        "2026-12-12",
        "--root",
        str(root),
    ]
    assert roadmap.main([*defer_arguments, "--apply"]) == 0
    assert "applied OBJ-001" in capsys.readouterr().out
    assert _objective(planning_state, root).state == "deferred"

    second = roadmap.main([*defer_arguments, "--apply"])
    repeated = capsys.readouterr().out
    assert second == 0
    assert "no change" in repeated


def test_the_cli_refuses_with_the_code_and_exits_one(
    roadmap: types.ModuleType,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A refusal prints its code on stdout and exits 1."""
    root = _repository(tmp_path)
    assert roadmap.main([*_admit_arguments(root), "--apply"]) == 0
    capsys.readouterr()
    code = roadmap.main([
        "objective",
        "achieve",
        "OBJ-001",
        "--decided-by",
        "validator",
        "--summary",
        "Built.",
        "--rationale",
        "proven",
        "--apply",
        "--root",
        str(root),
    ])
    output = capsys.readouterr().out
    assert code == 1
    assert "refused [missing-evidence]" in output


def test_the_cli_usage_error_exits_two(
    roadmap: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A missing required switch is a usage error, not a refusal."""
    root = _repository(tmp_path)
    code = roadmap.main(["objective", "admit", "--owner", "tech-lead", "--root", str(root)])
    assert code == 2


# ---------------------------------------------------------------------------
# A17/A18 - check never recovers, and an interruption replays
# ---------------------------------------------------------------------------


def test_a17_an_interrupted_transition_replays_to_one_consistent_state(
    planning_state: types.ModuleType,
    planning_write: types.ModuleType,
    planning_lifecycle: types.ModuleType,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Staged evidence replays into the ledger once, and a rerun is a no-op."""
    root = _repository(tmp_path)
    _admit(planning_lifecycle, root)
    transition = planning_lifecycle.achieve_objective(
        root,
        "OBJ-001",
        decided_by="validator",
        summary="Both criteria are proven.",
        rationale="Evidence captured, publication interrupted.",
        evidence=_evidence(planning_lifecycle),
        decided_at=DECIDED,
    )
    real = planning_write._replace

    def interrupt(source: Path, target: Path) -> None:
        if target.name == "objectives.yaml" and source.name.endswith(".planning.tmp"):
            raise PermissionError("destination held by a reader")
        real(source, target)

    monkeypatch.setattr(planning_write, "_replace", interrupt)
    with pytest.raises(planning_write.WriteConflict) as caught:
        planning_lifecycle.apply_transition(root, transition)
    assert caught.value.code == "apply-interrupted"
    assert _objective(planning_state, root).state == "active"
    monkeypatch.setattr(planning_write, "_replace", real)

    recovered = planning_write.recover_pending(root)
    assert len(recovered) == 1
    ledger = planning_state.load_objectives(root, [])
    achieved = [record for record in ledger.objectives if record.state == "achieved"]
    assert len(achieved) == 1
    record = achieved[0]
    assert {entry.criterion for entry in record.result.evidence} == {"C1", "C2"}
    assert record.disposition.decided_by == "validator"

    repeated = planning_lifecycle.achieve_objective(
        root,
        "OBJ-001",
        decided_by="validator",
        summary="Both criteria are proven.",
        rationale="Evidence captured, publication interrupted.",
        evidence=_evidence(planning_lifecycle),
        decided_at=DECIDED,
    )
    assert repeated.noop
    assert len(planning_state.load_objectives(root, []).objectives) == 1


def test_a18_a_stale_writer_is_refused_and_the_first_write_is_intact(
    planning_state: types.ModuleType,
    planning_write: types.ModuleType,
    planning_lifecycle: types.ModuleType,
    tmp_path: Path,
) -> None:
    """Two writers from one base revision: the second is refused as stale."""
    root = _repository(tmp_path)
    _admit(planning_lifecycle, root)
    stale = planning_lifecycle.defer_objective(
        root,
        "OBJ-001",
        decided_by="validator",
        rationale="Waiting on the owner.",
        reentry_when="The owner rules.",
        review_by=date(2027, 1, 11),
        decided_at=DECIDED,
    )
    first = planning_lifecycle.amend_objective(
        root,
        "OBJ-001",
        actor="tech-lead",
        rationale="A finding landed.",
        field="sources",
        findings=[(SOURCE, "PWF-01")],
        decided_at=DECIDED,
    )
    planning_lifecycle.apply_transition(root, first)
    with pytest.raises(planning_write.WriteConflict) as caught:
        planning_lifecycle.apply_transition(root, stale)
    assert caught.value.code == "stale-revision"
    record = _objective(planning_state, root)
    assert record.state == "active"
    assert record.sources[0].findings == ("PWF-01",)


def test_check_never_recovers_or_writes_a_pending_journal(
    planning_write: types.ModuleType,
    planning_lifecycle: types.ModuleType,
    roadmap: types.ModuleType,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A check that meets a prepared journal leaves the journal and the file."""
    root = _repository(tmp_path)
    _admit(planning_lifecycle, root)
    transition = planning_lifecycle.defer_objective(
        root,
        "OBJ-001",
        decided_by="validator",
        rationale="Waiting on the owner.",
        reentry_when="The owner rules.",
        review_by=date(2027, 1, 11),
        decided_at=DECIDED,
    )
    real = planning_write._replace

    def interrupt(source: Path, target: Path) -> None:
        if target.name == "objectives.yaml" and source.name.endswith(".planning.tmp"):
            raise PermissionError("destination held by a reader")
        real(source, target)

    monkeypatch.setattr(planning_write, "_replace", interrupt)
    with pytest.raises(planning_write.WriteConflict):
        planning_lifecycle.apply_transition(root, transition)
    monkeypatch.setattr(planning_write, "_replace", real)

    journals = sorted((root / planning_write.JOURNAL_DIR).glob("*.json"))
    assert len(journals) == 1
    before = _tmp_tree(root)
    roadmap.main(["check", "--root", str(root)])
    assert _tmp_tree(root) == before
