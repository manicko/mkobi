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
ACCEPTANCE_PATH = _TOOLS / "planning_acceptance.py"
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
def planning_acceptance(
    planning_state: types.ModuleType,
    planning_lifecycle: types.ModuleType,
) -> types.ModuleType:
    """Return the acceptance gate, the one home of the authority policy."""
    return _load("planning_acceptance", ACCEPTANCE_PATH)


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


def _amend_c1(
    planning_lifecycle: types.ModuleType,
    root: Path,
    replacement: str,
    *,
    classification: str = "clarifies",
) -> None:
    """Propose and approve one C1 replacement through the writer."""
    proposed = planning_lifecycle.amend_objective(
        root,
        "OBJ-001",
        actor="planner",
        rationale="The criterion text needs the narrower reading.",
        criterion="C1",
        replacement=replacement,
        classification=classification,
        authority="EB-1",
        propose=True,
        decided_at=DECIDED,
    )
    planning_lifecycle.apply_transition(root, proposed)
    approved = planning_lifecycle.amend_objective(
        root,
        "OBJ-001",
        actor="validator",
        rationale="",
        criterion="C1",
        replacement=replacement,
        classification=classification,
        authority="EB-1",
        approve=True,
        decided_at=DECIDED,
    )
    planning_lifecycle.apply_transition(root, approved)


def _evidence_with_fingerprint(
    planning_lifecycle: types.ModuleType,
    *,
    c1: str | None = None,
    c2: str | None = None,
) -> tuple[object, ...]:
    """Return one proof per criterion, each optionally carrying a fingerprint."""
    return (
        planning_lifecycle.EvidenceDraft(
            criterion="C1",
            path=OBJECTIVES_PATH,
            revision="d13f07d2",
            observed="the effective criterion is proven",
            criterion_fingerprint=c1,
        ),
        planning_lifecycle.EvidenceDraft(
            criterion="C2",
            path=OBJECTIVES_PATH,
            revision="d13f07d2",
            observed="the unchanged criterion is proven",
            criterion_fingerprint=c2,
        ),
    )


def _criterion_row(
    planning_state: types.ModuleType,
    planning_acceptance: types.ModuleType,
    root: Path,
    criterion: str = "C1",
) -> object:
    """Return the gate's evidence table row for one criterion of OBJ-001."""
    corpus = planning_state.load_corpus(root)
    rows = planning_acceptance.criterion_evidence_table(
        root,
        corpus.registry.milestones[0],
        corpus.objectives.objectives,
    )
    return next(
        row
        for row in rows
        if row.kind == planning_acceptance.CRITERION_KIND and row.subject == criterion
    )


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
    assert planning_lifecycle.apply_transition(root, repeated).applied == ()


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
# Achievement and reopen - the fingerprint and the achieved state (437)
# ---------------------------------------------------------------------------


def test_a_fingerprint_row_proves_the_amended_criterion(
    planning_state: types.ModuleType,
    planning_lifecycle: types.ModuleType,
    planning_acceptance: types.ModuleType,
    tmp_path: Path,
) -> None:
    """The writer records the effective fingerprint and the gate accepts the row."""
    root = _repository(tmp_path)
    _admit(planning_lifecycle, root)
    _amend_c1(planning_lifecycle, root, "First criterion, clarified.")
    effective = _objective(planning_state, root).effective_criterion("C1")
    assert effective.amended

    transition = planning_lifecycle.achieve_objective(
        root,
        "OBJ-001",
        decided_by="validator",
        summary="The amended criterion is proven at the pinned revision.",
        rationale="Reviewed the replacement and the fresh row.",
        evidence=_evidence_with_fingerprint(
            planning_lifecycle,
            c1=effective.fingerprint,
        ),
        decided_at=DECIDED,
    )
    planning_lifecycle.apply_transition(root, transition)

    record = _objective(planning_state, root)
    row = next(item for item in record.result.evidence if item.criterion == "C1")
    assert row.criterion_fingerprint == effective.fingerprint
    assert (
        _criterion_row(planning_state, planning_acceptance, root).verdict
        == planning_acceptance.PROVEN
    )


def test_a_fingerprint_less_row_is_stale_on_an_amended_criterion(
    planning_state: types.ModuleType,
    planning_lifecycle: types.ModuleType,
    planning_acceptance: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A four-part row still writes, and stays stale once the text is amended."""
    root = _repository(tmp_path)
    _admit(planning_lifecycle, root)
    _amend_c1(planning_lifecycle, root, "First criterion, clarified.")

    transition = planning_lifecycle.achieve_objective(
        root,
        "OBJ-001",
        decided_by="validator",
        summary="The four-part row is recorded.",
        rationale="The writer is unchanged for a caller that omits the part.",
        evidence=_evidence_with_fingerprint(planning_lifecycle),
        decided_at=DECIDED,
    )
    planning_lifecycle.apply_transition(root, transition)

    recorded = _objective(planning_state, root)
    row = next(item for item in recorded.result.evidence if item.criterion == "C1")
    assert row.criterion_fingerprint is None
    verdict = _criterion_row(planning_state, planning_acceptance, root)
    assert verdict.verdict == planning_acceptance.BLOCKED
    assert verdict.code == planning_acceptance.STALE_EVIDENCE
    assert "no fingerprint" in verdict.detail


def test_the_pre_amendment_fingerprint_is_refused_after_a_strengthening(
    planning_state: types.ModuleType,
    planning_lifecycle: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A fingerprint binds one text, so the admitted value cannot prove the new one.

    The gate reads a legacy row carrying the admitted fingerprint as stale; the
    writer refuses to write one at all, so a revalidation cannot copy the old
    value forward by mistake.
    """
    root = _repository(tmp_path)
    _admit(planning_lifecycle, root)
    admitted = _objective(planning_state, root).effective_criterion("C1").fingerprint
    _amend_c1(
        planning_lifecycle,
        root,
        "First criterion, strengthened.",
        classification="strengthens",
    )

    with pytest.raises(planning_lifecycle.TransitionRefusal) as caught:
        planning_lifecycle.achieve_objective(
            root,
            "OBJ-001",
            decided_by="validator",
            summary="The pre-amendment fingerprint is recorded.",
            rationale="The row predates the strengthening.",
            evidence=_evidence_with_fingerprint(planning_lifecycle, c1=admitted),
            decided_at=DECIDED,
        )
    assert caught.value.code == "invalid-fingerprint"
    assert admitted in caught.value.detail
    assert _objective(planning_state, root).state == "active"


def test_a_supplied_mismatch_is_refused_naming_the_criterion_and_both_values(
    planning_state: types.ModuleType,
    planning_lifecycle: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A fingerprint that is not the effective text's is refused, not written."""
    root = _repository(tmp_path)
    _admit(planning_lifecycle, root)
    _amend_c1(planning_lifecycle, root, "First criterion, clarified.")
    effective = _objective(planning_state, root).effective_criterion("C1")

    with pytest.raises(planning_lifecycle.TransitionRefusal) as caught:
        planning_lifecycle.achieve_objective(
            root,
            "OBJ-001",
            decided_by="validator",
            summary="A mismatched fingerprint.",
            rationale="The supplied value is stale at birth.",
            evidence=_evidence_with_fingerprint(
                planning_lifecycle,
                c1="0" * planning_state.FINGERPRINT_LENGTH,
            ),
            decided_at=DECIDED,
        )
    assert caught.value.code == "invalid-fingerprint"
    assert "C1" in caught.value.detail
    assert "0" * planning_state.FINGERPRINT_LENGTH in caught.value.detail
    assert effective.fingerprint in caught.value.detail
    assert _objective(planning_state, root).state == "active"


def test_an_achieved_objective_reopens_with_its_prior_result_and_re_achieves(
    planning_state: types.ModuleType,
    planning_lifecycle: types.ModuleType,
    planning_acceptance: types.ModuleType,
    tmp_path: Path,
) -> None:
    """Reopen keeps the earlier outcome as history; the re-achieve proves again."""
    root = _repository(tmp_path)
    _admit(planning_lifecycle, root)
    first = planning_lifecycle.achieve_objective(
        root,
        "OBJ-001",
        decided_by="validator",
        summary="Both criteria are proven before the amendment.",
        rationale="The evidence is pinned at b3eff30.",
        evidence=_evidence(planning_lifecycle),
        decided_at=DECIDED,
    )
    planning_lifecycle.apply_transition(root, first)
    achieved = _objective(planning_state, root)
    before = {entry.criterion: entry for entry in achieved.result.evidence}

    reopened = planning_lifecycle.reopen_objective(
        root,
        "OBJ-001",
        actor="maintainer",
        rationale="The criterion was amended, so the result is reopened.",
        decided_at=date(2026, 12, 13),
    )
    planning_lifecycle.apply_transition(root, reopened)

    record = _objective(planning_state, root)
    assert record.state == "active"
    assert record.result is None
    assert record.disposition is None
    assert record.id == achieved.id
    assert record.statement == achieved.statement
    assert record.criteria == achieved.criteria
    amendment = record.amendments[-1]
    assert amendment.field == "state"
    assert amendment.actor == "maintainer"
    assert amendment.prior_result is not None
    assert (
        amendment.prior_result.summary
        == "Both criteria are proven before the amendment."
    )
    retained = {entry.criterion: entry for entry in amendment.prior_result.evidence}
    assert set(retained) == set(before)
    assert all(retained[key] == before[key] for key in before)

    second = planning_lifecycle.achieve_objective(
        root,
        "OBJ-001",
        decided_by="validator",
        summary="Both criteria are proven again at the pinned revision.",
        rationale="Revalidated after the reopen.",
        evidence=_evidence_with_fingerprint(
            planning_lifecycle,
            c1=_objective(planning_state, root).effective_criterion("C1").fingerprint,
        ),
        decided_at=date(2026, 12, 14),
    )
    planning_lifecycle.apply_transition(root, second)
    record = _objective(planning_state, root)
    assert record.state == "achieved"
    assert (
        record.result.summary
        == "Both criteria are proven again at the pinned revision."
    )
    assert (
        _criterion_row(planning_state, planning_acceptance, root).verdict
        == planning_acceptance.PROVEN
    )


def test_reopening_an_active_objective_is_refused_and_writes_nothing(
    planning_state: types.ModuleType,
    planning_lifecycle: types.ModuleType,
    tmp_path: Path,
) -> None:
    """Active is not a reopenable state: the refusal names it and the ledger is intact."""
    root = _repository(tmp_path)
    _admit(planning_lifecycle, root)
    before = (root / OBJECTIVES_PATH).read_bytes()

    with pytest.raises(planning_lifecycle.TransitionRefusal) as caught:
        planning_lifecycle.reopen_objective(
            root,
            "OBJ-001",
            actor="maintainer",
            rationale="There is nothing to reopen.",
            decided_at=date(2026, 12, 13),
        )
    assert caught.value.code == "wrong-state"
    assert "active" in caught.value.detail
    assert (root / OBJECTIVES_PATH).read_bytes() == before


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
# Criterion replacement: propose and approve (420)
# ---------------------------------------------------------------------------


def _replacement_request(
    planning_lifecycle: types.ModuleType,
    root: Path,
    *,
    actor: str = "planner",
    criterion: str = "C1",
    replacement: str = "First criterion, clarified.",
    classification: str = "clarifies",
    change_class: str | None = None,
    authority: str = "EB-1",
    rationale: str = "C1 overstates the requirement.",
    approved_by: str | None = None,
    approve: bool = False,
) -> object:
    """Return one proposal or approval request over OBJ-001."""
    return planning_lifecycle.amend_objective(
        root,
        "OBJ-001",
        actor=actor,
        rationale=rationale,
        criterion=criterion,
        replacement=replacement,
        classification=classification,
        change_class=change_class,
        authority=authority,
        approved_by=approved_by,
        propose=not approve,
        approve=approve,
        decided_at=DECIDED,
    )


def _applied(
    planning_lifecycle: types.ModuleType,
    root: Path,
    transition: object,
) -> object:
    """Apply one transition and return the result."""
    return planning_lifecycle.apply_transition(root, transition)


def test_a_proposal_is_pending_and_moves_the_text_only_once_approved(
    planning_state: types.ModuleType,
    planning_lifecycle: types.ModuleType,
    tmp_path: Path,
) -> None:
    """Propose records the replacement; approve makes it effective."""
    root = _repository(tmp_path)
    _admit(planning_lifecycle, root)
    proposed = _replacement_request(planning_lifecycle, root)
    assert not proposed.noop
    _applied(planning_lifecycle, root, proposed)

    record = _objective(planning_state, root)
    amendment = record.amendments[-1]
    assert amendment.kind == "replacement"
    assert amendment.state == "proposed"
    assert amendment.criterion == "C1"
    assert amendment.replacement == "First criterion, clarified."
    assert amendment.classification == "clarifies"
    assert amendment.authority == "EB-1"
    assert amendment.approved_by is None
    assert amendment.approved_at is None
    pending = record.effective_criterion("C1")
    assert pending.amended is False
    assert pending.effective == record.criteria[0].statement

    _applied(
        planning_lifecycle,
        root,
        _replacement_request(planning_lifecycle, root, actor="validator", approve=True),
    )
    record = _objective(planning_state, root)
    assert len(record.amendments) == 1
    approved = record.amendments[0]
    assert approved.state == "approved"
    assert approved.approved_by == "validator"
    assert approved.approved_at == DECIDED
    effective = record.effective_criterion("C1")
    assert effective.amended is True
    assert effective.effective == "First criterion, clarified."
    assert record.criteria[0].statement == "First criterion."


def test_a_proposal_is_pending_in_the_acceptance_gate(
    planning_state: types.ModuleType,
    planning_lifecycle: types.ModuleType,
    planning_acceptance: types.ModuleType,
    tmp_path: Path,
) -> None:
    """The gate is neither asked to credit nor blocked by a pending proposal."""
    root = _repository(tmp_path)
    _admit(planning_lifecycle, root)
    _applied(planning_lifecycle, root, _replacement_request(planning_lifecycle, root))
    record = _objective(planning_state, root)
    assert planning_acceptance.amendment_authority_refusals(record) == ()
    assert record.effective_criterion("C1").replacements == ()


def test_a_validator_approves_a_clarification_and_is_refused_a_weakening(
    planning_state: types.ModuleType,
    planning_lifecycle: types.ModuleType,
    tmp_path: Path,
) -> None:
    """The authority matrix decides the role, and the CLI adds no second one."""
    root = _repository(tmp_path)
    _admit(planning_lifecycle, root)
    _applied(planning_lifecycle, root, _replacement_request(planning_lifecycle, root))
    _applied(
        planning_lifecycle,
        root,
        _replacement_request(planning_lifecycle, root, actor="validator", approve=True),
    )
    assert _objective(planning_state, root).amendments[0].state == "approved"

    weakening = {
        "classification": "weakens",
        "authority": "AM-1",
        "replacement": "First criterion, weakened.",
        "rationale": "The verification is too expensive.",
    }
    _applied(
        planning_lifecycle,
        root,
        _replacement_request(planning_lifecycle, root, **weakening),
    )
    with pytest.raises(planning_lifecycle.TransitionRefusal) as caught:
        _replacement_request(
            planning_lifecycle,
            root,
            actor="validator",
            approve=True,
            **weakening,
        )
    assert caught.value.code == "unauthorised-approver"
    assert "maintainer" in caught.value.detail


def test_the_maintainer_approves_a_weakening(
    planning_state: types.ModuleType,
    planning_lifecycle: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A weakening is approved by the maintainer, with the instrument and date."""
    root = _repository(tmp_path)
    _admit(planning_lifecycle, root)
    weakening = {
        "classification": "weakens",
        "authority": "AM-1",
        "replacement": "First criterion, weakened.",
        "rationale": "The verification is too expensive.",
    }
    _applied(
        planning_lifecycle,
        root,
        _replacement_request(planning_lifecycle, root, **weakening),
    )
    _applied(
        planning_lifecycle,
        root,
        _replacement_request(
            planning_lifecycle,
            root,
            actor="maintainer",
            approve=True,
            **weakening,
        ),
    )
    record = _objective(planning_state, root)
    amendment = record.amendments[-1]
    assert amendment.state == "approved"
    assert amendment.classification == "weakens"
    assert amendment.authority == "AM-1"
    assert amendment.approved_by == "maintainer"
    assert amendment.approved_at == DECIDED
    assert record.effective_criterion("C1").effective == "First criterion, weakened."


def test_a_planner_cannot_approve_and_a_proposer_cannot_self_approve(
    planning_lifecycle: types.ModuleType,
    tmp_path: Path,
) -> None:
    """The refusing role and the refusing identity are two separate refusals."""
    root = _repository(tmp_path)
    _admit(planning_lifecycle, root)
    _applied(planning_lifecycle, root, _replacement_request(planning_lifecycle, root))
    with pytest.raises(planning_lifecycle.TransitionRefusal) as by_role:
        _replacement_request(
            planning_lifecycle,
            root,
            actor="planner",
            approve=True,
        )
    assert by_role.value.code == "unauthorised-approver"
    assert "planner" in by_role.value.detail

    root = _repository(tmp_path / "second")
    _admit(planning_lifecycle, root)
    _applied(
        planning_lifecycle,
        root,
        _replacement_request(planning_lifecycle, root, actor="validator"),
    )
    with pytest.raises(planning_lifecycle.TransitionRefusal) as by_identity:
        _replacement_request(
            planning_lifecycle,
            root,
            actor="validator",
            approve=True,
        )
    assert by_identity.value.code == "self-approval"


def test_an_approval_without_a_proposal_is_refused(
    planning_lifecycle: types.ModuleType,
    tmp_path: Path,
) -> None:
    """An approval names the proposal it approves; an absent one is refused."""
    root = _repository(tmp_path)
    _admit(planning_lifecycle, root)
    with pytest.raises(planning_lifecycle.TransitionRefusal) as caught:
        _replacement_request(
            planning_lifecycle,
            root,
            actor="validator",
            approved_by="validator",
            approve=True,
        )
    assert caught.value.code == "missing-proposal"


def test_an_already_approved_replacement_refuses_a_second_approval(
    planning_lifecycle: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A different approver of the same text is refused, not silently recorded."""
    root = _repository(tmp_path)
    _admit(planning_lifecycle, root)
    _applied(planning_lifecycle, root, _replacement_request(planning_lifecycle, root))
    _applied(
        planning_lifecycle,
        root,
        _replacement_request(planning_lifecycle, root, actor="validator", approve=True),
    )
    with pytest.raises(planning_lifecycle.TransitionRefusal) as caught:
        _replacement_request(
            planning_lifecycle,
            root,
            actor="maintainer",
            approve=True,
        )
    assert caught.value.code == "already-approved"


def test_an_achieved_objective_cannot_be_amended(
    planning_state: types.ModuleType,
    planning_lifecycle: types.ModuleType,
    tmp_path: Path,
) -> None:
    """An achieved objective is refused until it is reopened and revalidated."""
    root = _repository(tmp_path)
    _admit(planning_lifecycle, root)
    _applied(planning_lifecycle, root, _replacement_request(planning_lifecycle, root))
    achieved = planning_lifecycle.achieve_objective(
        root,
        "OBJ-001",
        decided_by="validator",
        summary="Built.",
        rationale="proven",
        evidence=_evidence(planning_lifecycle),
        decided_at=DECIDED,
    )
    _applied(planning_lifecycle, root, achieved)
    assert _objective(planning_state, root).state == "achieved"

    with pytest.raises(planning_lifecycle.TransitionRefusal) as caught:
        _replacement_request(
            planning_lifecycle,
            root,
            actor="validator",
            approve=True,
        )
    assert caught.value.code == "achieved-objective-stale"
    assert "OBJ-001" in caught.value.detail
    assert "reopen" in caught.value.detail
    assert "revalidate" in caught.value.detail
    assert "approve" in caught.value.detail
    assert caught.value.action


def test_a_repeated_proposal_and_approval_append_nothing(
    planning_state: types.ModuleType,
    planning_lifecycle: types.ModuleType,
    tmp_path: Path,
) -> None:
    """The candidate record is the idempotency key: a repeat is a no-op."""
    root = _repository(tmp_path)
    _admit(planning_lifecycle, root)
    first = _replacement_request(planning_lifecycle, root)
    assert not first.noop
    _applied(planning_lifecycle, root, first)
    again = _replacement_request(planning_lifecycle, root)
    assert again.noop
    assert len(_objective(planning_state, root).amendments) == 1

    approve = _replacement_request(
        planning_lifecycle,
        root,
        actor="validator",
        approve=True,
    )
    assert not approve.noop
    _applied(planning_lifecycle, root, approve)
    repeated = _replacement_request(
        planning_lifecycle,
        root,
        actor="validator",
        approve=True,
    )
    assert repeated.noop
    _applied(planning_lifecycle, root, repeated)
    record = _objective(planning_state, root)
    assert len(record.amendments) == 1
    assert record.amendments[0].state == "approved"


def test_two_replacements_stay_ordered_and_the_second_is_effective(
    planning_state: types.ModuleType,
    planning_lifecycle: types.ModuleType,
    tmp_path: Path,
) -> None:
    """History is append-only and the last approved replacement wins."""
    root = _repository(tmp_path)
    _admit(planning_lifecycle, root)
    for replacement, rationale in (
        ("First criterion, clarified.", "A first clarification."),
        ("First criterion, clarified and tightened.", "A later tightening."),
    ):
        _applied(
            planning_lifecycle,
            root,
            _replacement_request(
                planning_lifecycle,
                root,
                replacement=replacement,
                rationale=rationale,
            ),
        )
        _applied(
            planning_lifecycle,
            root,
            _replacement_request(
                planning_lifecycle,
                root,
                actor="validator",
                replacement=replacement,
                rationale=rationale,
                approve=True,
            ),
        )
    record = _objective(planning_state, root)
    assert len(record.amendments) == 2
    assert all(item.state == "approved" for item in record.amendments)
    effective = record.effective_criterion("C1")
    assert len(effective.replacements) == 2
    assert effective.effective == "First criterion, clarified and tightened."
    assert effective.admitted == "First criterion."


def test_the_approval_asks_the_one_authority_policy(
    planning_lifecycle: types.ModuleType,
    planning_acceptance: types.ModuleType,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """The decision is the policy's: no second role matrix exists in this module."""
    root = _repository(tmp_path)
    _admit(planning_lifecycle, root)
    _applied(planning_lifecycle, root, _replacement_request(planning_lifecycle, root))

    calls: list[tuple[str, str, str]] = []

    def recorder(classification: str, change_class: str, role: str) -> None:
        calls.append((classification, change_class, role))
        return None

    monkeypatch.setattr(planning_acceptance, "may_approve", recorder)
    _applied(
        planning_lifecycle,
        root,
        _replacement_request(planning_lifecycle, root, actor="validator", approve=True),
    )
    assert calls == [("clarifies", planning_acceptance.INSIDE_SCOPE, "validator")]

    root = _repository(tmp_path / "second")
    _admit(planning_lifecycle, root)
    _applied(planning_lifecycle, root, _replacement_request(planning_lifecycle, root))
    monkeypatch.setattr(
        planning_acceptance,
        "may_approve",
        lambda *arguments: "the policy refused it",
    )
    with pytest.raises(planning_lifecycle.TransitionRefusal) as caught:
        _replacement_request(
            planning_lifecycle,
            root,
            actor="validator",
            approve=True,
        )
    assert caught.value.code == "unauthorised-approver"
    assert "the policy refused it" in caught.value.detail
    assert not any(
        value
        for value in vars(planning_lifecycle).values()
        if isinstance(value, dict) and "clarifies" in value
    ), "the lifecycle module must not restate the authority matrix"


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


def test_a_proposal_records_the_change_class_and_the_approval_follows_it(
    planning_state: types.ModuleType,
    planning_lifecycle: types.ModuleType,
    tmp_path: Path,
) -> None:
    """The class is written with the proposal and read back when it is approved."""
    root = _repository(tmp_path)
    _admit(planning_lifecycle, root)
    _applied(
        planning_lifecycle,
        root,
        _replacement_request(planning_lifecycle, root, change_class="product-intent"),
    )
    proposal = _objective(planning_state, root).amendments[-1]
    assert proposal.state == "proposed"
    assert proposal.change_class == "product-intent"
    assert proposal.resolved_change_class == "product-intent"

    with pytest.raises(planning_lifecycle.TransitionRefusal) as caught:
        _replacement_request(
            planning_lifecycle,
            root,
            actor="validator",
            change_class="product-intent",
            approve=True,
        )
    assert caught.value.code == "unauthorised-approver"
    assert "maintainer" in caught.value.detail

    _applied(
        planning_lifecycle,
        root,
        _replacement_request(
            planning_lifecycle,
            root,
            actor="maintainer",
            change_class="product-intent",
            approve=True,
        ),
    )
    approved = _objective(planning_state, root).amendments[-1]
    assert approved.state == "approved"
    assert approved.approved_by == "maintainer"


@pytest.mark.parametrize(("change_class", "approver", "clears"), CHANGE_CLASS_MATRIX)
def test_each_recorded_change_class_is_decided_by_the_cli(
    planning_state: types.ModuleType,
    roadmap: types.ModuleType,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    change_class: str,
    approver: str,
    clears: bool,
) -> None:
    """Every class is carried by the CLI and decided by the recorded value."""
    root = _repository(tmp_path / change_class / approver)
    assert roadmap.main([*_admit_arguments(root), "--apply"]) == 0
    capsys.readouterr()
    assert (
        roadmap.main([
            *_replacement_arguments(root, change_class=change_class),
            "--apply",
        ])
        == 0
    )
    capsys.readouterr()

    code = roadmap.main([
        *_replacement_arguments(
            root,
            approve=True,
            actor=approver,
            change_class=change_class,
        ),
        "--apply",
    ])
    output = capsys.readouterr().out
    amendment = _objective(planning_state, root).amendments[-1]
    if clears:
        assert code == 0
        assert amendment.state == "approved"
        assert amendment.approved_by == approver
        return
    assert code == 1
    assert "refused [unauthorised-approver]" in output
    assert change_class in output
    assert "maintainer" in output
    assert amendment.state == "proposed"


def test_the_cli_refuses_a_clarifies_that_removes_an_obligation(
    planning_state: types.ModuleType,
    roadmap: types.ModuleType,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Negative control at the CLI: the recorded class, not the label, decides."""
    root = _repository(tmp_path)
    assert roadmap.main([*_admit_arguments(root), "--apply"]) == 0
    capsys.readouterr()
    assert (
        roadmap.main([
            *_replacement_arguments(root, change_class="obligation-removal"),
            "--apply",
        ])
        == 0
    )
    capsys.readouterr()

    refused = roadmap.main([
        *_replacement_arguments(
            root,
            approve=True,
            actor="validator",
            change_class="obligation-removal",
        ),
        "--apply",
    ])
    output = capsys.readouterr().out
    assert refused == 1
    assert "refused [unauthorised-approver]" in output
    assert "obligation-removal" in output
    assert _objective(planning_state, root).amendments[-1].state == "proposed"

    accepted = roadmap.main([
        *_replacement_arguments(
            root,
            approve=True,
            actor="maintainer",
            change_class="obligation-removal",
        ),
        "--apply",
    ])
    assert accepted == 0
    assert _objective(planning_state, root).amendments[-1].approved_by == "maintainer"


def test_the_cli_refuses_a_class_that_disagrees_with_the_record(
    planning_state: types.ModuleType,
    roadmap: types.ModuleType,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """An approval never takes the class from the act: a disagreement is refused."""
    root = _repository(tmp_path)
    assert roadmap.main([*_admit_arguments(root), "--apply"]) == 0
    capsys.readouterr()
    assert (
        roadmap.main([
            *_replacement_arguments(root, change_class="obligation-removal"),
            "--apply",
        ])
        == 0
    )
    capsys.readouterr()

    code = roadmap.main([
        *_replacement_arguments(
            root,
            approve=True,
            actor="maintainer",
            change_class="inside-approved-scope",
        ),
        "--apply",
    ])
    output = capsys.readouterr().out
    assert code == 1
    assert "refused [mismatched-change-class]" in output
    assert "obligation-removal" in output
    assert _objective(planning_state, root).amendments[-1].state == "proposed"


def test_the_cli_refuses_a_change_class_outside_the_vocabulary(
    planning_state: types.ModuleType,
    roadmap: types.ModuleType,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A value the policy does not name is refused with its field and values."""
    root = _repository(tmp_path)
    assert roadmap.main([*_admit_arguments(root), "--apply"]) == 0
    capsys.readouterr()

    code = roadmap.main([
        *_replacement_arguments(root, change_class="obligation-removed"),
        "--apply",
    ])
    output = capsys.readouterr().out
    assert code == 1
    assert "refused [invalid-amendment]" in output
    assert "change_class" in output
    assert "obligation-removal" in output
    assert _objective(planning_state, root).amendments == ()


def test_both_decisions_in_one_request_are_refused(
    planning_lifecycle: types.ModuleType,
    tmp_path: Path,
) -> None:
    """One amendment is proposed or approved, never both."""
    root = _repository(tmp_path)
    _admit(planning_lifecycle, root)
    with pytest.raises(planning_lifecycle.TransitionRefusal) as caught:
        planning_lifecycle.amend_objective(
            root,
            "OBJ-001",
            actor="planner",
            rationale="Both at once.",
            criterion="C1",
            replacement="First criterion, clarified.",
            classification="clarifies",
            authority="EB-1",
            propose=True,
            approve=True,
            decided_at=DECIDED,
        )
    assert caught.value.code == "ambiguous-request"


def test_a_replacement_that_breaks_the_schema_is_refused_as_an_amendment(
    planning_lifecycle: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A criterion the objective does not declare is refused before it is written."""
    root = _repository(tmp_path)
    _admit(planning_lifecycle, root)
    with pytest.raises(planning_lifecycle.TransitionRefusal) as generic:
        _replacement_request(planning_lifecycle, root, criterion=None)
    assert generic.value.code == "missing-field"

    with pytest.raises(planning_lifecycle.TransitionRefusal) as unknown:
        _replacement_request(planning_lifecycle, root, criterion="C9")
    assert unknown.value.code == "unknown-criterion"

    # A second replacement that shares the date, actor and rationale but not the
    # text is an ambiguous history: the model refuses it and the write path
    # records that as an amendment refusal rather than writing both entries.
    _applied(planning_lifecycle, root, _replacement_request(planning_lifecycle, root))
    with pytest.raises(planning_lifecycle.TransitionRefusal) as invalid:
        _replacement_request(planning_lifecycle, root, replacement="A second reading.")
    assert invalid.value.code == "invalid-amendment"
    assert invalid.value.detail


def test_the_amendment_refusals_name_a_next_action(
    planning_lifecycle: types.ModuleType,
) -> None:
    """Every new code is documented, so a caller can print what clears it."""
    for code in (
        "ambiguous-request",
        "missing-proposal",
        "already-approved",
        "self-approval",
        "unauthorised-approver",
        "achieved-objective-stale",
        "invalid-amendment",
    ):
        assert planning_lifecycle.REFUSAL_CODES[code]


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
            {"criteria": (planning_lifecycle.CriterionDraft(id="C1", statement=""),)},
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
        (
            "invalid-fingerprint",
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
                        revision="b3eff30",
                        observed="passes",
                        criterion_fingerprint="0" * 16,
                    ),
                ),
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


def test_the_cli_writes_the_fingerprint_and_a_four_part_row_without_one(
    planning_state: types.ModuleType,
    planning_lifecycle: types.ModuleType,
    roadmap: types.ModuleType,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The fifth part is applied, refused when wrong, absent when omitted."""
    root = _repository(tmp_path)
    assert roadmap.main([*_admit_arguments(root), "--apply"]) == 0
    capsys.readouterr()
    _amend_c1(planning_lifecycle, root, "First criterion, clarified.")
    effective = _objective(planning_state, root).effective_criterion("C1")
    base = [
        "objective",
        "achieve",
        "OBJ-001",
        "--decided-by",
        "validator",
        "--summary",
        "Both criteria are proven.",
        "--rationale",
        "proven at the pinned revision",
        "--date",
        "2026-12-12",
        "--root",
        str(root),
    ]

    stale = [
        *base,
        "--evidence",
        f"C1|{OBJECTIVES_PATH}|d13f07d2|stale|{'0' * 16}",
    ]
    assert roadmap.main([*stale, "--apply"]) == 1
    assert "invalid-fingerprint" in capsys.readouterr().out
    assert _objective(planning_state, root).state == "active"

    valid = [
        *base,
        "--evidence",
        f"C1|{OBJECTIVES_PATH}|d13f07d2|fresh|{effective.fingerprint}",
    ]
    assert roadmap.main(valid) == 0
    printed = capsys.readouterr().out
    assert f"criterion_fingerprint: {effective.fingerprint}" in printed
    assert _objective(planning_state, root).state == "active"

    assert roadmap.main([*valid, "--apply"]) == 0
    capsys.readouterr()
    record = _objective(planning_state, root)
    assert record.result.evidence[0].criterion_fingerprint == effective.fingerprint

    legacy_root = _repository(tmp_path / "legacy")
    assert roadmap.main([*_admit_arguments(legacy_root), "--apply"]) == 0
    assert (
        roadmap.main([
            "objective",
            "achieve",
            "OBJ-001",
            "--decided-by",
            "validator",
            "--summary",
            "The four-part row is recorded.",
            "--rationale",
            "the fingerprint part is omitted",
            "--date",
            "2026-12-12",
            "--evidence",
            f"C1|{OBJECTIVES_PATH}|d13f07d2|unchanged",
            "--apply",
            "--root",
            str(legacy_root),
        ])
        == 0
    )
    legacy = _objective(planning_state, legacy_root)
    assert legacy.result.evidence[0].criterion_fingerprint is None

    sixth = [
        *base,
        "--evidence",
        f"C1|{OBJECTIVES_PATH}|d13f07d2|extra|{effective.fingerprint}|extra",
    ]
    assert roadmap.main(sixth) == 2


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
    code = roadmap.main([
        "objective",
        "admit",
        "--owner",
        "tech-lead",
        "--root",
        str(root),
    ])
    assert code == 2


def _replacement_arguments(
    root: Path,
    *,
    approve: bool = False,
    actor: str = "planner",
    change_class: str | None = None,
) -> list[str]:
    """Return the CLI arguments that propose or approve the C1 replacement."""
    class_arguments = (
        ["--change-class", change_class] if change_class is not None else []
    )
    return [
        "objective",
        "amend",
        "--id",
        "OBJ-001",
        "--criterion",
        "C1",
        "--replacement",
        "First criterion, clarified.",
        "--classification",
        "clarifies",
        *class_arguments,
        "--authority",
        "EB-1",
        "--actor",
        actor,
        "--rationale",
        "C1 overstates the requirement.",
        "--date",
        "2026-12-12",
        "--approve" if approve else "--propose",
        "--root",
        str(root),
    ]


def test_the_amend_cli_proposes_dry_run_then_applies_and_approves(
    planning_state: types.ModuleType,
    roadmap: types.ModuleType,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The replacement verb keeps the diff-by-default and the apply journal."""
    root = _repository(tmp_path)
    assert roadmap.main([*_admit_arguments(root), "--apply"]) == 0
    capsys.readouterr()
    before = (root / OBJECTIVES_PATH).read_bytes()

    dry = roadmap.main(_replacement_arguments(root))
    output = capsys.readouterr().out
    assert dry == 0
    assert "--- a/.ai/objectives.yaml" in output
    assert "dry run" in output
    assert (root / OBJECTIVES_PATH).read_bytes() == before

    assert roadmap.main([*_replacement_arguments(root), "--apply"]) == 0
    assert "applied OBJ-001" in capsys.readouterr().out
    assert _objective(planning_state, root).amendments[-1].state == "proposed"

    assert roadmap.main([*_replacement_arguments(root), "--apply"]) == 0
    assert "no change" in capsys.readouterr().out
    assert len(_objective(planning_state, root).amendments) == 1

    approve = _replacement_arguments(root, approve=True, actor="validator")
    assert roadmap.main([*approve, "--apply"]) == 0
    capsys.readouterr()
    record = _objective(planning_state, root)
    assert record.amendments[0].state == "approved"
    assert record.effective_criterion("C1").effective == "First criterion, clarified."

    assert roadmap.main([*approve, "--apply"]) == 0
    assert "no change" in capsys.readouterr().out
    assert len(_objective(planning_state, root).amendments) == 1


def _weakening_arguments(
    root: Path,
    *,
    actor: str,
    approved_by: str | None = None,
    approve: bool = False,
) -> list[str]:
    """Return the CLI arguments that propose or approve a weakening of C1."""
    arguments = [
        "objective",
        "amend",
        "--id",
        "OBJ-001",
        "--criterion",
        "C1",
        "--replacement",
        "First criterion, weakened.",
        "--classification",
        "weakens",
        "--authority",
        "AM-1",
        "--actor",
        actor,
        "--rationale",
        "The verification is too expensive.",
        "--date",
        "2026-12-12",
        "--approve" if approve else "--propose",
        "--root",
        str(root),
    ]
    if approved_by is not None:
        arguments.extend(["--approved-by", approved_by])
    return arguments


def test_the_amend_cli_decides_a_weakening_on_the_role_not_the_instrument(
    planning_state: types.ModuleType,
    roadmap: types.ModuleType,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A validator's approval of a weakening citing ``AM-1`` is refused; the maintainer's applies."""
    root = _repository(tmp_path)
    assert roadmap.main([*_admit_arguments(root), "--apply"]) == 0
    capsys.readouterr()

    assert roadmap.main([*_weakening_arguments(root, actor="planner"), "--apply"]) == 0
    capsys.readouterr()

    refused = roadmap.main([
        *_weakening_arguments(
            root,
            actor="validator",
            approved_by="validator",
            approve=True,
        ),
        "--apply",
    ])
    output = capsys.readouterr().out
    assert refused == 1
    assert "refused [unauthorised-approver]" in output
    assert "maintainer" in output
    assert _objective(planning_state, root).amendments[-1].state == "proposed"

    accepted = roadmap.main([
        *_weakening_arguments(
            root,
            actor="maintainer",
            approved_by="maintainer",
            approve=True,
        ),
        "--apply",
    ])
    assert accepted == 0
    assert "applied OBJ-001" in capsys.readouterr().out
    record = _objective(planning_state, root)
    assert record.amendments[-1].state == "approved"
    assert record.amendments[-1].authority == "AM-1"
    assert record.amendments[-1].approved_by == "maintainer"
    assert record.effective_criterion("C1").effective == "First criterion, weakened."


def test_the_amend_cli_refuses_a_field_addressed_replacement(
    planning_state: types.ModuleType,
    roadmap: types.ModuleType,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """``field: statement`` is still a protected field, not an amendment path."""
    root = _repository(tmp_path)
    assert roadmap.main([*_admit_arguments(root), "--apply"]) == 0
    capsys.readouterr()
    code = roadmap.main([
        "objective",
        "amend",
        "--id",
        "OBJ-001",
        "--actor",
        "tech-lead",
        "--rationale",
        "A new promise.",
        "--field",
        "statement",
        "--replacement",
        "A rewritten statement.",
        "--root",
        str(root),
    ])
    output = capsys.readouterr().out
    assert code == 1
    assert "refused [protected-field]" in output
    assert _objective(planning_state, root).statement == (
        "One product problem the planning workflow must solve."
    )

    legacy = roadmap.main([
        "objective",
        "amend",
        "--id",
        "OBJ-001",
        "--actor",
        "tech-lead",
        "--rationale",
        "C1 is read as covering the ledger only.",
        "--field",
        "criteria",
        "--root",
        str(root),
    ])
    assert legacy == 0
    assert "--- a/.ai/objectives.yaml" in capsys.readouterr().out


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
