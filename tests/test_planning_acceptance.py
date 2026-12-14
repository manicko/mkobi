"""Contract tests for the objective and milestone acceptance cascade.

The module under test is ``.ai/tools/planning_acceptance.py`` and the CLI it
backs, ``roadmap.py milestone accept-check``. Each fixture is a miniature
planning repository under ``tmp_path``: a registry milestone, an objective ledger,
the task queue, a documentation tree with its inventory and review record, and
the evidence file a pinned criterion names. The loader rule of
``tests/test_planning_state.py`` applies: ``.ai/tools`` goes on ``sys.path`` and
every module is registered in ``sys.modules`` before ``exec_module``.

The negative cases are the deliverable: each of the six refusals with its exact
blocking line, the advisory case that must not block, the authorised
scope-amendment pair, a missing revision that stays ``BLOCKED``, a degraded
documentation checker that is never "clean", and a digest proof that the gate
writes nothing.
"""

from __future__ import annotations

import hashlib
import importlib.util
import re
import sys
import textwrap
import types
from dataclasses import replace
from datetime import date
from pathlib import Path
from typing import Any

import pytest
import yaml

_REPO_ROOT = Path(__file__).resolve().parents[1]
_TOOLS = _REPO_ROOT / ".ai" / "tools"
STATE_PATH = _TOOLS / "planning_state.py"
GRAPH_PATH = _TOOLS / "planning_graph.py"
RENDER_PATH = _TOOLS / "planning_render.py"
DOCS_PATH = _TOOLS / "planning_docs.py"
LIFECYCLE_PATH = _TOOLS / "planning_lifecycle.py"
WRITE_PATH = _TOOLS / "planning_write.py"
ACCEPTANCE_PATH = _TOOLS / "planning_acceptance.py"
ROADMAP_PATH = _TOOLS / "roadmap.py"

REGISTRY_PATH = ".ai/roadmap.yaml"
OBJECTIVES_PATH = ".ai/objectives.yaml"
ARCHIVE_PATH = "docs/roadmap/archive/2026.md"
RULES_PATH = "docs/00-overview/doc-maintenance-rules.md"
REPORT_PATH = "docs/00-overview/doc-review.md"
ALPHA_PATH = "docs/00-overview/alpha.md"
TRACK_PATH = "docs/roadmap/r-pwf.md"
EVIDENCE_PATH = "evidence/proof.txt"

#: Bounded exemption for the integrated upstream milestones whose acceptance
#: claims are still prose: the deferred retrofit task 454 migrates them into the
#: objective model. Membership is checked against the live ledger as well, so a
#: listed milestone that gains an objective fails instead of staying exempt.
_LEGACY_UNMIGRATED_MILESTONES = frozenset({"PERF-01", "PERF-02", "MAINT-01"})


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


# ---------------------------------------------------------------------------
# Module fixtures
# ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def planning_state() -> types.ModuleType:
    """Return the canonical planning model."""
    return _load("planning_state", STATE_PATH)


@pytest.fixture(scope="module")
def planning_graph(planning_state: types.ModuleType) -> types.ModuleType:
    """Return the shared readiness engine the gate reads through."""
    return _load("planning_graph", GRAPH_PATH)


@pytest.fixture(scope="module")
def planning_render(
    planning_state: types.ModuleType,
    planning_graph: types.ModuleType,
) -> types.ModuleType:
    """Return the renderer the documentation checker imports."""
    return _load("planning_render", RENDER_PATH)


@pytest.fixture(scope="module")
def planning_docs(
    planning_state: types.ModuleType,
    planning_render: types.ModuleType,
) -> types.ModuleType:
    """Return the documentation checker the gate delegates to."""
    return _load("planning_docs", DOCS_PATH)


@pytest.fixture(scope="module")
def planning_lifecycle(planning_state: types.ModuleType) -> types.ModuleType:
    """Return the objective lifecycle module the gate names its deciders from."""
    _load("planning_write", WRITE_PATH)
    return _load("planning_lifecycle", LIFECYCLE_PATH)


@pytest.fixture(scope="module")
def planning_acceptance(
    planning_state: types.ModuleType,
    planning_graph: types.ModuleType,
    planning_docs: types.ModuleType,
    planning_lifecycle: types.ModuleType,
) -> types.ModuleType:
    """Return the acceptance cascade under test."""
    return _load("planning_acceptance", ACCEPTANCE_PATH)


@pytest.fixture(scope="module")
def roadmap(
    planning_state: types.ModuleType,
    planning_graph: types.ModuleType,
    planning_docs: types.ModuleType,
    planning_lifecycle: types.ModuleType,
    planning_acceptance: types.ModuleType,
) -> types.ModuleType:
    """Return the roadmap CLI, sharing the loaded planning modules."""
    return _load("roadmap", ROADMAP_PATH)


# ---------------------------------------------------------------------------
# Fixture builders
# ---------------------------------------------------------------------------


def _write(root: Path, relative: str, text: str) -> Path:
    """Write dedented ``text`` at ``relative`` under ``root``."""
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(textwrap.dedent(text).lstrip("\n"), encoding="utf-8")
    return path


def _document(identifier: str, body: str) -> str:
    """Return one domain document with complete frontmatter."""
    return (
        "---\n"
        f"id: {identifier}\n"
        "domain: overview\n"
        "tags:\n"
        "  - planning\n"
        "related: []\n"
        "---\n\n"
        f"# {identifier}\n\n"
        f"{body}\n"
    )


def _rules_document(*, review: bool, next_due: str) -> str:
    """Return the maintenance-rules document with its inventory and review record."""
    body = (
        "## Documentation inventory\n\n"
        "| category | owner | source | check | cadence |\n"
        "| --- | --- | --- | --- | --- |\n"
        "| overview | tech-lead | docs/ | docs-link | monthly |\n"
    )
    if review:
        body += (
            "\n## Ownership and review cadence\n\n"
            "| owner | cadence_days | last_review | next_due | scope | report |\n"
            "| --- | --- | --- | --- | --- | --- |\n"
            f"| tech-lead | 31 | 2026-12-11 | {next_due} | key documents | "
            f"{REPORT_PATH} |\n"
        )
    return _document("doc-maintenance-rules", body)


def _docs_tree(
    root: Path,
    *,
    review: bool = True,
    next_due: str = "2030-01-11",
    alpha_body: str = "Alpha body.",
) -> None:
    """Write the smallest documentation tree the drift classes read."""
    _write(root, ALPHA_PATH, _document("alpha", alpha_body))
    _write(root, RULES_PATH, _rules_document(review=review, next_due=next_due))
    _write(root, TRACK_PATH, _document("r-pwf", "## M1\n"))
    if review:
        _write(
            root,
            REPORT_PATH,
            _document("doc-review", "Swept 2026-12-11. One routed finding."),
        )


def _milestone(**overrides: Any) -> dict[str, Any]:
    """Return one registry milestone row carrying a reference claim."""
    record: dict[str, Any] = {
        "id": "M1",
        "track": "pwf",
        "title": "Milestone one",
        "status": "in-progress",
        "owner": "tech-lead",
        "plan": ".ai/plans/97.md",
        "review_by": date(2027, 6, 1),
        "accepts_when": ["C1 · OBJ-001/C1 - alpha claim"],
    }
    record.update(overrides)
    return record


def _criteria(*ids: str) -> list[dict[str, Any]]:
    """Return one mandatory criterion per id."""
    return [
        {"id": identifier, "statement": f"Claim {identifier}", "mandatory": True}
        for identifier in ids
    ]


def _active_objective(
    criteria: tuple[str, ...] = ("C1",),
    *,
    sources: list[dict[str, Any]] | None = None,
    objective_id: str = "OBJ-001",
    amendments: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Return an active objective bound to ``M1``."""
    record: dict[str, Any] = {
        "id": objective_id,
        "statement": "Alpha",
        "owner": "tech-lead",
        "milestone": "M1",
        "kind": "product",
        "scope": "Alpha scope",
        "state": "active",
        "criteria": _criteria(*criteria),
        "sources": sources or [],
    }
    if amendments is not None:
        record["amendments"] = amendments
    return record


def _achieved_objective(
    criteria: tuple[str, ...] = ("C1",),
    *,
    revision: str = "abc1234",
    path: str = EVIDENCE_PATH,
    observed: str = "the proof ran",
    sources: list[dict[str, Any]] | None = None,
    objective_id: str = "OBJ-001",
    fingerprint: str | None = None,
    amendments: list[dict[str, Any]] | None = None,
    evidence: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Return an achieved objective with one pinned evidence entry per criterion.

    ``fingerprint`` stamps the same content value on every generated row (a
    single-criterion fixture); ``evidence`` replaces the generated rows verbatim
    when a fixture needs several rows for one criterion (a stale row beside a
    revalidation) or a fingerprint-less legacy row.
    """
    record = _active_objective(
        criteria,
        sources=sources,
        objective_id=objective_id,
        amendments=amendments,
    )
    record["state"] = "achieved"
    rows: list[dict[str, Any]] = []
    for identifier in criteria:
        row: dict[str, Any] = {
            "criterion": identifier,
            "path": path,
            "revision": revision,
            "observed": observed,
        }
        if fingerprint is not None:
            row["criterion_fingerprint"] = fingerprint
        rows.append(row)
    record["result"] = {
        "summary": "proven",
        "evidence": evidence if evidence is not None else rows,
    }
    record["disposition"] = {
        "decided_by": "validator",
        "decided_at": date(2026, 12, 12),
        "rationale": "proven at the pinned revision",
    }
    return record


def _task(**fields: Any) -> dict[str, Any]:
    """Return one task document with the fields the contract needs."""
    record: dict[str, Any] = {
        "id": "383",
        "title": "Task",
        "type": "implementation",
        "status": "done",
        "priority": "high",
        "roadmap_milestone": "M1",
        "objective": "OBJ-001",
    }
    record.update(fields)
    return record


def _repository(
    tmp_path: Path,
    *,
    objective: dict[str, Any] | None = None,
    objectives: list[dict[str, Any]] | None = None,
    milestone: dict[str, Any] | None = None,
    tasks: tuple[tuple[str, str, dict[str, Any]], ...] = (),
    review: bool = True,
    next_due: str = "2030-01-11",
    alpha_body: str = "Alpha body.",
    archive: bool = False,
    evidence: bool = True,
) -> Path:
    """Return a miniature planning repository and its tracks."""
    root = tmp_path / "repo"
    objective_rows = (
        objectives if objectives is not None else [objective or _active_objective()]
    )
    _write(
        root,
        REGISTRY_PATH,
        yaml.safe_dump(
            {
                "version": 1,
                "updated": date(2026, 12, 12),
                "tracks": {"pwf": TRACK_PATH},
                "milestones": [milestone or _milestone()],
            },
            sort_keys=False,
        ),
    )
    _write(
        root,
        OBJECTIVES_PATH,
        yaml.safe_dump(
            {
                "version": 1,
                "objectives": objective_rows,
            },
            sort_keys=False,
        ),
    )
    _docs_tree(root, review=review, next_due=next_due, alpha_body=alpha_body)
    for queue, name, fields in tasks:
        _write(
            root,
            f".ai/tasks/{queue}/{name}.yaml",
            yaml.safe_dump(fields, sort_keys=False),
        )
    if evidence:
        _write(root, EVIDENCE_PATH, "proof\n")
    if archive:
        _write(
            root,
            ARCHIVE_PATH,
            "# Archive\n\n```yaml\nmilestone: M9\nsatisfied_at: abc1234\n"
            "tasks:\n  - id: '900'\n    outcome: done\n```\n",
        )
    return root


def _blockers(result: Any, code: str | None = None) -> list[Any]:
    """Return the result's blockers, optionally filtered to one code."""
    return [
        blocker for blocker in result.blockers if code is None or blocker.code == code
    ]


def _digest(path: Path) -> str:
    """Return the SHA-256 digest of one file."""
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _command(roadmap: types.ModuleType, root: Path, milestone_id: str = "M1") -> int:
    """Run the milestone command against ``root``."""
    options = types.SimpleNamespace(
        command="milestone",
        verb="accept-check",
        milestone_id=milestone_id,
        root=None,
    )
    return roadmap.command_milestone(root, options)


# ---------------------------------------------------------------------------
# Refusal one: the mandatory objective
# ---------------------------------------------------------------------------


def test_an_active_objective_is_refused_with_its_owner(
    planning_acceptance: types.ModuleType,
    tmp_path: Path,
) -> None:
    """An active objective blocks acceptance and names the deciders who can clear it."""
    root = _repository(tmp_path)
    result = planning_acceptance.milestone_accept_check(root, "M1")
    blockers = _blockers(result, planning_acceptance.MANDATORY_OBJECTIVE)
    assert len(blockers) == 1
    assert blockers[0].line == (
        "[mandatory-objective] M1 blocked by OBJ-001: the associated mandatory "
        "objective is still active; owner 'tech-lead' must achieve it "
        "(maintainer, validator) or dispose it at a gate; task completion is not "
        "evidence"
    )
    assert not result.permitted


def test_a_deferred_objective_without_an_amendment_is_refused(
    planning_acceptance: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A deferral of required work blocks until an owner amendment exists."""
    objective = _active_objective()
    objective["state"] = "deferred"
    objective["disposition"] = {
        "decided_by": "validator",
        "decided_at": date(2026, 12, 12),
        "rationale": "waiting on the dependency",
        "reentry_when": "the dependency lands",
        "review_by": date(2027, 6, 1),
    }
    root = _repository(tmp_path, objective=objective)
    result = planning_acceptance.milestone_accept_check(root, "M1")
    blockers = _blockers(result, planning_acceptance.MANDATORY_OBJECTIVE)
    assert len(blockers) == 1
    assert "is deferred with mandatory criterion/criteria C1" in blockers[0].reason
    assert "no owner scope amendment" in blockers[0].reason


def test_a_deferred_objective_with_an_owner_amendment_is_quoted(
    planning_acceptance: types.ModuleType,
    tmp_path: Path,
) -> None:
    """The amendment clears the objective refusal and is quoted verbatim."""
    objective = _active_objective()
    objective["state"] = "deferred"
    objective["disposition"] = {
        "decided_by": "validator",
        "decided_at": date(2026, 12, 12),
        "rationale": "waiting on the dependency",
        "reentry_when": "the dependency lands",
        "review_by": date(2027, 6, 1),
    }
    objective["amendments"] = [
        {
            "actor": "maintainer",
            "date": date(2026, 12, 12),
            "rationale": "C1 is deferred until the dependency lands",
            "field": "criteria",
        }
    ]
    root = _repository(tmp_path, objective=objective)
    result = planning_acceptance.milestone_accept_check(root, "M1")
    assert not _blockers(result, planning_acceptance.MANDATORY_OBJECTIVE)
    assert len(result.amendments) == 1
    assert "C1 is deferred until the dependency lands" in result.amendments[0].quote
    assert any("C1 is deferred" in line for line in result.report())
    # The amendment removes the objective refusal; the unproven criterion still
    # blocks, because an amended deferral never proves the remaining work.
    assert _blockers(result, planning_acceptance.UNPROVEN_CRITERION)


# ---------------------------------------------------------------------------
# Refusal two: the undisposed finding and the disposition vocabulary
# ---------------------------------------------------------------------------


def _research(
    *,
    verdict: str | None = None,
    residuals: list[dict[str, Any]] | None = None,
    findings: tuple[str, ...] = ("F-1",),
    status: str = "done",
) -> dict[str, Any]:
    """Return a research task owned by the milestone."""
    fields: dict[str, Any] = {
        "id": "383",
        "title": "Research the model",
        "type": "research",
        "status": status,
        "priority": "high",
        "roadmap_milestone": "M1",
        "objective": "OBJ-001",
        "source_findings": list(findings),
    }
    if verdict is not None:
        fields["research_verdict"] = verdict
    if residuals is not None:
        fields["residual_items"] = residuals
    return fields


def test_a_research_record_without_a_verdict_is_a_blocking_undisposed_finding(
    planning_acceptance: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A legacy closure that recorded no verdict never reads as disposed."""
    root = _repository(
        tmp_path,
        objective=_achieved_objective(),
        tasks=(("done", "383-research", _research()),),
    )
    result = planning_acceptance.milestone_accept_check(root, "M1")
    blockers = _blockers(result, planning_acceptance.UNDISPOSED_FINDING)
    assert len(blockers) == 1
    assert blockers[0].line == (
        "[undisposed-finding] M1 blocked by F-1: task 383 (research) without a "
        "recorded research_verdict records no disposition; owner 'tech-lead' must "
        "record one disposition from the documented vocabulary, or classify it as "
        "advisory with its owner authorisation"
    )
    assert not result.permitted


def test_an_unrecognised_disposition_does_not_pass_as_one(
    planning_acceptance: types.ModuleType,
    tmp_path: Path,
) -> None:
    """Text the contract does not name is undisposed, not an author's opinion."""
    root = _repository(
        tmp_path,
        objective=_achieved_objective(),
        tasks=(
            (
                "done",
                "383-research",
                _research(
                    verdict="go",
                    residuals=[{"id": "F-1", "disposition": "looked at it"}],
                ),
            ),
        ),
    )
    result = planning_acceptance.milestone_accept_check(root, "M1")
    blockers = _blockers(result, planning_acceptance.UNDISPOSED_FINDING)
    assert len(blockers) == 1
    assert "not in the documented vocabulary" in blockers[0].reason


def test_a_required_deferral_without_an_amendment_blocks_and_with_one_passes(
    planning_acceptance: types.ModuleType,
    tmp_path: Path,
) -> None:
    """The paired cases: an unattributed deferral blocks; an attributed one is quoted."""
    unamended = _repository(
        tmp_path / "without",
        objective=_achieved_objective(),
        tasks=(
            (
                "done",
                "383-research",
                _research(
                    verdict="go",
                    residuals=[{"id": "F-1", "disposition": "bounded_deferred"}],
                ),
            ),
        ),
    )
    refused = planning_acceptance.milestone_accept_check(unamended, "M1")
    blockers = _blockers(refused, planning_acceptance.UNDISPOSED_FINDING)
    assert len(blockers) == 1
    assert "without an owner-attributed scope amendment" in blockers[0].reason

    amended = _repository(
        tmp_path / "with",
        objective=_achieved_objective(),
        tasks=(
            (
                "done",
                "383-research",
                _research(
                    verdict="go",
                    residuals=[
                        {
                            "id": "F-1",
                            "disposition": "bounded_deferred",
                            "owner": "tech-lead",
                            "detail": "returns when the dependency lands",
                        }
                    ],
                ),
            ),
        ),
    )
    permitted = planning_acceptance.milestone_accept_check(amended, "M1")
    assert not _blockers(permitted, planning_acceptance.UNDISPOSED_FINDING)
    assert permitted.permitted
    assert len(permitted.amendments) == 1
    assert "returns when the dependency lands" in permitted.amendments[0].quote
    assert any("scope amended by 'tech-lead'" in line for line in permitted.report())


def test_an_advisory_disposition_does_not_block_and_is_not_a_scope_reduction(
    planning_acceptance: types.ModuleType,
    tmp_path: Path,
) -> None:
    """An accepted bound is reported, changes no scope and refuses nothing."""
    root = _repository(
        tmp_path,
        objective=_achieved_objective(),
        tasks=(
            (
                "done",
                "383-research",
                _research(
                    verdict="go",
                    residuals=[
                        {
                            "id": "F-1",
                            "disposition": "accepted_as_bound",
                            "owner": "maintainer",
                            "detail": "the documented bound is accepted",
                        }
                    ],
                ),
            ),
        ),
    )
    result = planning_acceptance.milestone_accept_check(root, "M1")
    assert not _blockers(result, planning_acceptance.UNDISPOSED_FINDING)
    assert result.permitted
    assert result.amendments == ()
    assert [item.classification for item in result.findings] == [
        planning_acceptance.ADVISORY
    ]
    report = "\n".join(result.report())
    assert "advisory: F-1" in report
    assert "not a scope reduction" in report
    assert "scope amended" not in report


# ---------------------------------------------------------------------------
# Refusal three: the unproven criterion and the unpinned revision
# ---------------------------------------------------------------------------


def test_a_missing_revision_is_blocked_and_visible_in_the_table(
    planning_acceptance: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A whitespace revision is never assumed; the row and the blocker both show it."""
    root = _repository(
        tmp_path,
        objective=_achieved_objective(revision="   "),
    )
    result = planning_acceptance.milestone_accept_check(root, "M1")
    rows = [
        row
        for row in result.evidence
        if row.subject == "C1" and row.verdict != planning_acceptance.PROVEN
    ]
    assert rows
    assert all(row.verdict == planning_acceptance.BLOCKED for row in rows)
    assert all(row.cells[3] == "-" for row in rows)
    blockers = _blockers(result, planning_acceptance.UNPINNED_EVIDENCE)
    assert blockers
    assert blockers[0].line == (
        "[unpinned-evidence] M1 blocked by OBJ-001/C1 (accepts_when): the evidence "
        "for 'OBJ-001/C1' names no revision; an unpinned proof is never assumed; "
        "owner 'tech-lead' must pin the evidence to a revision that contains the "
        "artifact; an absent revision is never assumed"
    )


def test_a_claim_referencing_an_undeclared_criterion_is_blocked_not_passed(
    planning_acceptance: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A reference no bound criterion satisfies is refused, never treated as met."""
    root = _repository(tmp_path, objective=_active_objective(criteria=("C2",)))
    result = planning_acceptance.milestone_accept_check(root, "M1")
    accepts = [
        row
        for row in result.evidence
        if row.kind == planning_acceptance.ACCEPTS_WHEN_KIND
    ]
    assert accepts
    assert all(row.verdict == planning_acceptance.BLOCKED for row in accepts)
    assert all(row.code == planning_acceptance.CLAIM_REFERENCE for row in accepts)
    assert all("OBJ-001/C1" in row.detail for row in accepts)
    assert not result.permitted


def test_the_evidence_table_has_one_row_per_claim_and_per_mandatory_criterion(
    planning_acceptance: types.ModuleType,
    tmp_path: Path,
) -> None:
    """The table is complete, ordered and copyable, and the success case is permitted."""
    milestone = _milestone(
        accepts_when=[
            "C1 · OBJ-001/C1 - alpha claim",
            "C2 · OBJ-001/C2 - beta claim",
        ]
    )
    root = _repository(
        tmp_path,
        milestone=milestone,
        objective=_achieved_objective(criteria=("C1", "C2")),
    )
    result = planning_acceptance.milestone_accept_check(root, "M1")
    assert result.permitted
    assert len(result.evidence) == 4
    assert [row.cells[0] for row in result.evidence] == [
        "M1 C1",
        "M1 C2",
        "OBJ-001 C1",
        "OBJ-001 C2",
    ]
    assert all(row.verdict == planning_acceptance.PROVEN for row in result.evidence)
    assert all(row.revision == "abc1234" for row in result.evidence)
    assert result.evidence[0].line == (
        "| M1 C1 | C1 - Claim C1 | evidence/proof.txt | abc1234 | the proof ran | "
        "PROVEN |"
    )
    header = result.report()[0]
    assert (
        header
        == "| requirement | criterion | evidence path | revision | observation | verdict |"
    )


# ---------------------------------------------------------------------------
# Refusal four: documentation drift and the checker
# ---------------------------------------------------------------------------


def test_mandatory_documentation_drift_is_refused(
    planning_acceptance: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A FAIL from 393's checker blocks, naming the class and its owner."""
    root = _repository(
        tmp_path,
        objective=_achieved_objective(),
        alpha_body="See [missing](nope.md).",
    )
    result = planning_acceptance.milestone_accept_check(root, "M1")
    blockers = _blockers(result, planning_acceptance.DOCUMENTATION_DRIFT)
    assert len(blockers) == 1
    assert blockers[0].line == (
        "[documentation-drift] M1 blocked by docs-link: docs/00-overview/alpha.md "
        "links to missing 'nope.md'; owner '394' must correct the drifted "
        "documentation or remove the obligation; the gate never repairs its own "
        "finding"
    )


def test_a_declared_documentation_baseline_does_not_block(
    planning_acceptance: types.ModuleType,
    planning_docs: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A declared, owner-attributed ``WARN`` baseline is not drift."""
    root = _repository(
        tmp_path,
        objective=_achieved_objective(),
        alpha_body="See [declared](nope.md).",
    )
    declared = (
        planning_docs.Baseline(ALPHA_PATH, "nope.md", planning_docs.PROMOTION_OWNER),
    )

    class _DeclaredChecker:
        """393's checker with one declared row, as a checkout with a baseline has."""

        @staticmethod
        def check_docs_links(
            root: Path,
            findings: list[Any],
            *,
            exclude: Any = (),
            baseline: Any = (),
        ) -> None:
            planning_docs.check_docs_links(
                root,
                findings,
                exclude=exclude,
                baseline=declared,
            )

        @staticmethod
        def check_frontmatter(root: Path, findings: list[Any], **_kwargs: Any) -> None:
            planning_docs.check_frontmatter(root, findings, baseline=())

        @staticmethod
        def check_inventory(root: Path, findings: list[Any], **_kwargs: Any) -> None:
            planning_docs.check_inventory(root, findings, baseline=())

        @staticmethod
        def check_generated_freshness(root: Path, findings: list[Any]) -> None:
            planning_docs.check_generated_freshness(root, findings)

        @staticmethod
        def check_records(corpus: Any, findings: list[Any]) -> None:
            planning_docs.check_records(corpus, findings)

        @staticmethod
        def docs_audit_result(root: Path, today: Any = None) -> Any:
            return planning_docs.docs_audit_result(root, today)

    drift = planning_acceptance.documentation_drift(
        root,
        planning_acceptance.planning_state.load_corpus(root),
        checker=_DeclaredChecker(),
    )
    assert drift.available
    assert drift.findings == ()


def test_a_degraded_documentation_checker_is_blocked_never_clean(
    planning_acceptance: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A checker without its functions is ``BLOCKED``, not silently clean."""
    root = _repository(tmp_path, objective=_achieved_objective())
    result = planning_acceptance.milestone_accept_check(
        root,
        "M1",
        docs_checker=types.SimpleNamespace(),
    )
    blockers = _blockers(result, planning_acceptance.DOCS_CHECKER_UNAVAILABLE)
    assert len(blockers) == 1
    assert "incomplete or degraded" in blockers[0].reason
    assert "check_docs_links" in blockers[0].reason
    assert not result.permitted


def test_a_checker_that_raises_is_blocked(
    planning_acceptance: types.ModuleType,
    tmp_path: Path,
) -> None:
    """An exception inside the checker is a refusal, never a pass."""
    root = _repository(tmp_path, objective=_achieved_objective())

    def explode(*_args: Any, **_kwargs: Any) -> None:
        raise RuntimeError("checker exploded")

    checker = types.SimpleNamespace(
        check_docs_links=explode,
        check_frontmatter=explode,
        check_inventory=explode,
        check_generated_freshness=explode,
        check_records=explode,
        docs_audit_result=explode,
    )
    drift = planning_acceptance.documentation_drift(
        root,
        planning_acceptance.planning_state.load_corpus(root),
        checker=checker,
    )
    assert not drift.available
    assert "RuntimeError" in drift.missing[0]


# ---------------------------------------------------------------------------
# Refusal five: the documentation review cadence
# ---------------------------------------------------------------------------


def test_an_absent_review_record_blocks_acceptance_and_stays_a_warning_in_check(
    planning_acceptance: types.ModuleType,
    planning_docs: types.ModuleType,
    roadmap: types.ModuleType,
    tmp_path: Path,
) -> None:
    """The review fact is a hard gate here and the same ``WARN`` in ``check``."""
    root = _repository(tmp_path, objective=_achieved_objective(), review=False)
    result = planning_acceptance.milestone_accept_check(root, "M1")
    blockers = _blockers(result, planning_acceptance.DOCUMENTATION_REVIEW)
    assert len(blockers) == 1
    assert "no documentation review record exists" in blockers[0].reason
    assert "roadmap.py docs-audit --due" in blockers[0].reason
    assert blockers[0].owner == "tech-lead"

    warnings = [
        finding
        for finding in roadmap.run_checks(root)
        if finding.check == planning_docs.CHECK_REVIEW
    ]
    assert warnings
    assert all(finding.level == "WARN" for finding in warnings)

    audit = planning_docs.docs_audit_result(root, today=date(2027, 1, 1))
    assert audit.exit_code == 1
    assert roadmap.command_docs_audit(root) == 1


def test_an_overdue_review_blocks_acceptance_and_the_due_command_fails(
    planning_acceptance: types.ModuleType,
    planning_docs: types.ModuleType,
    roadmap: types.ModuleType,
    tmp_path: Path,
) -> None:
    """An elapsed sweep blocks the gate while ``check`` keeps it a warning."""
    root = _repository(
        tmp_path,
        objective=_achieved_objective(),
        next_due="2020-01-11",
    )
    result = planning_acceptance.milestone_accept_check(root, "M1")
    blockers = _blockers(result, planning_acceptance.DOCUMENTATION_REVIEW)
    assert len(blockers) == 1
    assert "is overdue by" in blockers[0].reason
    assert roadmap.command_docs_audit(root) == 1
    review_warnings = [
        finding
        for finding in roadmap.run_checks(root)
        if finding.check == planning_docs.CHECK_REVIEW
    ]
    assert review_warnings
    assert all(finding.level == "WARN" for finding in review_warnings)


def test_a_current_review_does_not_block(
    planning_acceptance: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A current record with its report clears the review refusal."""
    root = _repository(
        tmp_path,
        objective=_achieved_objective(),
        next_due="2030-01-11",
    )
    result = planning_acceptance.milestone_accept_check(root, "M1")
    assert not _blockers(result, planning_acceptance.DOCUMENTATION_REVIEW)
    assert result.permitted


# ---------------------------------------------------------------------------
# Refusal six: the admission rules
# ---------------------------------------------------------------------------


def test_an_unclassified_routine_maintenance_task_is_refused(
    planning_acceptance: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A task with no objective and no classification is refused by name."""
    unclassified = _repository(
        tmp_path / "unclassified",
        objective=_achieved_objective(),
        tasks=(
            (
                "todo",
                "500-lockfile",
                _task(
                    id="500",
                    title="Refresh the lockfile",
                    status="pending",
                    objective=None,
                ),
            ),
        ),
    )
    result = planning_acceptance.milestone_accept_check(unclassified, "M1")
    blockers = _blockers(result, planning_acceptance.UNCLASSIFIED_MAINTENANCE)
    assert len(blockers) == 1
    assert blockers[0].line == (
        "[unclassified-maintenance] M1 blocked by 500: 500 declares no objective "
        "and no routine-maintenance classification with its justification; owner "
        "'tech-lead' must record the routine-maintenance classification and its "
        "justification"
    )

    classified = _repository(
        tmp_path / "classified",
        objective=_achieved_objective(),
        tasks=(
            (
                "todo",
                "500-lockfile",
                _task(
                    id="500",
                    title="Refresh the lockfile",
                    status="pending",
                    objective=None,
                    type="maintenance",
                    maintenance_justification="keeps the lockfile current",
                ),
            ),
        ),
    )
    permitted = planning_acceptance.milestone_accept_check(classified, "M1")
    assert not _blockers(permitted, planning_acceptance.UNCLASSIFIED_MAINTENANCE)


def test_an_unauthorised_non_milestone_objective_is_refused(
    planning_acceptance: types.ModuleType,
) -> None:
    """A null milestone without its authorisation note is refused, with a clear message."""
    unauthorised = types.SimpleNamespace(
        id="OBJ-009",
        milestone=None,
        milestone_authorisation=None,
    )
    refusal = planning_acceptance.admit_non_milestone_objective(unauthorised)
    assert refusal is not None
    assert "OBJ-009" in refusal
    assert "milestone_authorisation" in refusal

    authorised = types.SimpleNamespace(
        id="OBJ-009",
        milestone=None,
        milestone_authorisation="authorised by the maintainer for the lockfile work",
    )
    assert planning_acceptance.admit_non_milestone_objective(authorised) is None

    bound = types.SimpleNamespace(
        id="OBJ-009",
        milestone="M1",
        milestone_authorisation=None,
    )
    assert planning_acceptance.admit_non_milestone_objective(bound) is None


# ---------------------------------------------------------------------------
# The command, the read-only proof and the edge cases
# ---------------------------------------------------------------------------


def test_the_command_exits_one_on_a_refusal_and_zero_when_permitted(
    roadmap: types.ModuleType,
    tmp_path: Path,
) -> None:
    """The CLI's exit code is the gate's answer, and it prints the verdict."""
    refused = _repository(tmp_path / "refused")
    assert _command(roadmap, refused) == 1

    permitted = _repository(
        tmp_path / "permitted",
        objective=_achieved_objective(),
    )
    assert _command(roadmap, permitted) == 0


def test_an_unknown_milestone_is_refused(
    planning_acceptance: types.ModuleType,
    roadmap: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A milestone the registry does not hold is a refusal, never a crash."""
    root = _repository(tmp_path, objective=_achieved_objective())
    result = planning_acceptance.milestone_accept_check(root, "NOPE-1")
    blockers = _blockers(result, planning_acceptance.UNKNOWN_MILESTONE)
    assert len(blockers) == 1
    assert "no milestone row carries this id" in blockers[0].reason
    assert _command(roadmap, root, "NOPE-1") == 1


def test_the_gate_is_read_only_by_digest(
    planning_acceptance: types.ModuleType,
    roadmap: types.ModuleType,
    tmp_path: Path,
) -> None:
    """The registry, ledger, archive and every task file are byte-identical after a run."""
    root = _repository(
        tmp_path,
        objective=_active_objective(criteria=("C1",)),
        tasks=(("done", "383-research", _research()),),
        archive=True,
    )
    watched = [
        root / REGISTRY_PATH,
        root / OBJECTIVES_PATH,
        root / ARCHIVE_PATH,
        *sorted((root / ".ai/tasks").rglob("*.yaml")),
    ]
    before = {path: _digest(path) for path in watched}
    planning_acceptance.milestone_accept_check(root, "M1")
    _command(roadmap, root)
    after = {path: _digest(path) for path in watched}
    assert before == after
    assert not (root / ".ai/tmp/planning-writes").exists()


# ---------------------------------------------------------------------------
# The execution-batch integrated acceptance
# ---------------------------------------------------------------------------

BATCH_REPORT_PATH = ".ai/tasks/validation/408-report.md"


def _batch_parent(
    *,
    closed_by: str = "validator",
    executor: str = "tech-lead",
) -> dict[str, Any]:
    """Return one done batch parent whose closure names a durable report."""
    return {
        "id": "408",
        "title": "Batch parent",
        "type": "batch",
        "status": "done",
        "priority": "high",
        "roadmap_milestone": "M1",
        "objective": "OBJ-001",
        "executor": executor,
        "acceptance_criteria": ["The integrated outcome is proven."],
        "closure": {
            "state": "done",
            "closed_by": closed_by,
            "closed_at": date(2026, 12, 12),
            "revision": "a" * 40,
            "evidence": [f"AC1: {BATCH_REPORT_PATH} at {'a' * 40} proves it"],
        },
    }


def _batch_member(identifier: str) -> dict[str, Any]:
    """Return one terminal member of the batch parent 408."""
    return {
        "id": identifier,
        "title": "Batch member",
        "type": "implementation",
        "status": "done",
        "priority": "high",
        "roadmap_milestone": "M1",
        "objective": "OBJ-001",
        "batch_parent": "408",
        "executor": "implementor",
    }


def test_a_self_accepted_batch_parent_blocks_the_milestone(
    planning_acceptance: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A done batch parent accepted by its executor is a BLOCKED precondition."""
    root = _repository(
        tmp_path / "refused",
        objective=_achieved_objective(),
        tasks=(
            ("done", "408-batch", _batch_parent(closed_by="tech-lead")),
            ("done", "500-member", _batch_member("500")),
        ),
    )
    _write(root, BATCH_REPORT_PATH, "proof\n")

    result = planning_acceptance.milestone_accept_check(root, "M1")

    blockers = _blockers(result, planning_acceptance.BATCH_ACCEPTANCE)
    assert len(blockers) == 1
    assert blockers[0].subject == "408"
    assert "BATCH-SELF-ACCEPTANCE" in blockers[0].reason
    assert not result.permitted


def test_an_independently_accepted_batch_parent_passes_the_cross_check(
    planning_acceptance: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A done parent whose helper answer is empty adds no batch blocker."""
    root = _repository(
        tmp_path / "permitted",
        objective=_achieved_objective(),
        tasks=(
            ("done", "408-batch", _batch_parent()),
            ("done", "500-member", _batch_member("500")),
        ),
    )
    _write(root, BATCH_REPORT_PATH, "proof\n")

    result = planning_acceptance.milestone_accept_check(root, "M1")

    assert _blockers(result, planning_acceptance.BATCH_ACCEPTANCE) == []
    assert result.permitted
    assert not (root / ".ai/tmp/planning-journal").exists()
    assert not (root / ".ai/tmp").exists()


# ---------------------------------------------------------------------------
# Refusal seven: evidence bound to the criterion revision (task 417)
# ---------------------------------------------------------------------------


def _replacement(**overrides: Any) -> dict[str, Any]:
    """Return one approved criterion replacement carrying every fact it needs.

    ``authority`` is the instrument the change rests on and ``approved_by`` the
    role that approved it; no fixture puts a role in ``authority``.
    """
    record: dict[str, Any] = {
        "actor": "tech-lead",
        "date": date(2026, 12, 12),
        "rationale": "The batch reading needs an explicit clause.",
        "kind": "replacement",
        "state": "approved",
        "criterion": "C1",
        "replacement": "Claim C1, strengthened.",
        "classification": "strengthens",
        "authority": "AM-1",
        "approved_by": "validator",
        "approved_at": date(2026, 12, 12),
    }
    record.update(overrides)
    return record


def _criterion_row(result: Any, module: types.ModuleType) -> Any:
    """Return the one criterion row for ``OBJ-001/C1``."""
    rows = [
        row
        for row in result.evidence
        if row.kind == module.CRITERION_KIND and row.subject == "C1"
    ]
    assert len(rows) == 1, rows
    return rows[0]


def test_two_objectives_declaring_one_bare_criterion_resolve_to_distinct_rows(
    planning_acceptance: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A bare ``C1`` of one objective cannot prove another objective's ``C1``.

    ``TRR-01`` binds four objectives that each declare ``C1`` and ``TRR-02``
    three, so a first-wins index keyed on the bare id would let a valid row of
    ``OBJ-006`` satisfy the identically named criterion of ``OBJ-009``. The
    fixture gives one objective a real path and the other a missing one: before
    the qualified key both rows were ``PROVEN`` from the first valid row.
    """
    sound = _achieved_objective(objective_id="OBJ-006")
    broken = _achieved_objective(
        objective_id="OBJ-009",
        path="evidence/missing.txt",
    )
    root = _repository(tmp_path, objectives=[sound, broken])

    result = planning_acceptance.milestone_accept_check(root, "M1")

    rows = {
        (row.requirement, row.subject): row
        for row in result.evidence
        if row.kind == planning_acceptance.CRITERION_KIND
    }
    first = rows[("OBJ-006", "C1")]
    second = rows[("OBJ-009", "C1")]
    assert first.verdict == planning_acceptance.PROVEN
    assert second.verdict == planning_acceptance.BLOCKED
    assert first.qualified == "OBJ-006/C1"
    assert second.qualified == "OBJ-009/C1"
    assert not result.permitted


def test_a_claim_naming_no_qualified_criterion_is_refused_across_objectives(
    planning_acceptance: types.ModuleType,
    tmp_path: Path,
) -> None:
    """Two objectives sharing ``C1`` never let a bare-id claim resolve to one of them."""
    root = _repository(
        tmp_path,
        milestone=_milestone(accepts_when=["C1 \u2014 Alpha claim"]),
        objectives=[
            _achieved_objective(objective_id="OBJ-006"),
            _achieved_objective(objective_id="OBJ-009"),
        ],
    )

    result = planning_acceptance.milestone_accept_check(root, "M1")

    claim = next(
        row
        for row in result.evidence
        if row.kind == planning_acceptance.ACCEPTS_WHEN_KIND
    )
    assert claim.verdict == planning_acceptance.BLOCKED
    assert claim.code == planning_acceptance.CLAIM_REFERENCE
    assert "OBJ-NNN/Cn" in claim.detail
    assert not result.permitted


def test_a_fingerprint_of_the_effective_text_proves_the_criterion(
    planning_acceptance: types.ModuleType,
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A row whose fingerprint matches the effective text is a proof."""
    fingerprint = planning_state.criterion_fingerprint("Claim C1")
    root = _repository(
        tmp_path,
        objective=_achieved_objective(fingerprint=fingerprint),
    )

    result = planning_acceptance.milestone_accept_check(root, "M1")

    row = _criterion_row(result, planning_acceptance)
    assert row.verdict == planning_acceptance.PROVEN
    assert result.permitted


def test_a_fingerprint_of_the_admitted_text_is_stale_after_a_strengthening(
    planning_acceptance: types.ModuleType,
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """Prior evidence never satisfies an amended criterion; the difference is named."""
    admitted_fingerprint = planning_state.criterion_fingerprint("Claim C1")
    effective_text = "Claim C1, strengthened."
    root = _repository(
        tmp_path,
        objective=_achieved_objective(
            fingerprint=admitted_fingerprint,
            amendments=[_replacement(replacement=effective_text)],
        ),
    )

    result = planning_acceptance.milestone_accept_check(root, "M1")

    row = _criterion_row(result, planning_acceptance)
    assert row.verdict == planning_acceptance.BLOCKED
    assert row.code == planning_acceptance.STALE_EVIDENCE
    assert "Claim C1" in row.detail
    assert effective_text in row.detail
    assert planning_state.criterion_fingerprint(effective_text) in row.detail
    assert "next:" in row.detail
    assert _blockers(result, planning_acceptance.STALE_EVIDENCE)
    assert not result.permitted


def test_a_fingerprint_less_row_proves_an_unamended_criterion(
    planning_acceptance: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A legacy row with no fingerprint keeps its proof while the text is unchanged."""
    root = _repository(tmp_path, objective=_achieved_objective())

    result = planning_acceptance.milestone_accept_check(root, "M1")

    row = _criterion_row(result, planning_acceptance)
    assert row.verdict == planning_acceptance.PROVEN
    assert result.permitted


def test_a_fingerprint_less_row_is_stale_once_the_criterion_is_amended(
    planning_acceptance: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A legacy row cannot prove an amended criterion, whenever it was written."""
    root = _repository(
        tmp_path,
        objective=_achieved_objective(amendments=[_replacement()]),
    )

    result = planning_acceptance.milestone_accept_check(root, "M1")

    row = _criterion_row(result, planning_acceptance)
    assert row.verdict == planning_acceptance.BLOCKED
    assert row.code == planning_acceptance.STALE_EVIDENCE
    assert "no fingerprint" in row.detail


def test_a_revalidated_row_proves_beside_a_stale_one(
    planning_acceptance: types.ModuleType,
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """Revalidation appends: the matching row proves and the stale row is not reused."""
    effective_text = "Claim C1, strengthened."
    evidence = [
        {
            "criterion": "C1",
            "path": "evidence/old.txt",
            "revision": "old1234",
            "observed": "the old proof",
            "criterion_fingerprint": planning_state.criterion_fingerprint("Claim C1"),
        },
        {
            "criterion": "C1",
            "path": EVIDENCE_PATH,
            "revision": "new5678",
            "observed": "the revalidated proof",
            "criterion_fingerprint": planning_state.criterion_fingerprint(
                effective_text
            ),
        },
    ]
    root = _repository(
        tmp_path,
        objective=_achieved_objective(
            amendments=[_replacement(replacement=effective_text)],
            evidence=evidence,
        ),
    )

    result = planning_acceptance.milestone_accept_check(root, "M1")

    row = _criterion_row(result, planning_acceptance)
    assert row.verdict == planning_acceptance.PROVEN
    assert row.path == EVIDENCE_PATH
    assert row.revision == "new5678"
    assert result.permitted


def test_the_writer_and_the_reopen_round_trip_clear_the_stale_gate(
    planning_state: types.ModuleType,
    planning_lifecycle: types.ModuleType,
    planning_acceptance: types.ModuleType,
    tmp_path: Path,
) -> None:
    """The only writer's fresh row, recorded after a reopen, proves the amended text.

    This is the end-to-end gate reading the task repairs: a four-part row written
    before the amendment is stale, the achieved objective reopens with its prior
    result retained, and the re-achievement's fingerprinted row is ``PROVEN``.
    """
    root = _repository(tmp_path)
    replacement = "Claim C1, strengthened."
    for actor, approve in (("planner", False), ("validator", True)):
        transition = planning_lifecycle.amend_objective(
            root,
            "OBJ-001",
            actor=actor,
            rationale="The claim needs the stronger reading." if not approve else "",
            criterion="C1",
            replacement=replacement,
            classification="strengthens",
            authority="EB-1",
            propose=not approve,
            approve=approve,
            decided_at=date(2026, 12, 12),
        )
        planning_lifecycle.apply_transition(root, transition)
    effective = (
        planning_state.load_objectives(root, []).objectives[0].effective_criterion("C1")
    )

    legacy = planning_lifecycle.EvidenceDraft(
        criterion="C1",
        path=EVIDENCE_PATH,
        revision="abc1234",
        observed="the proof ran before the amendment",
    )
    planning_lifecycle.apply_transition(
        root,
        planning_lifecycle.achieve_objective(
            root,
            "OBJ-001",
            decided_by="validator",
            summary="Proven before the amendment.",
            rationale="The recorded row predates the change.",
            evidence=(legacy,),
            decided_at=date(2026, 12, 12),
        ),
    )
    stale = _criterion_row(
        planning_acceptance.milestone_accept_check(root, "M1"),
        planning_acceptance,
    )
    assert stale.verdict == planning_acceptance.BLOCKED
    assert stale.code == planning_acceptance.STALE_EVIDENCE

    planning_lifecycle.apply_transition(
        root,
        planning_lifecycle.reopen_objective(
            root,
            "OBJ-001",
            actor="maintainer",
            rationale="The criterion was amended; revalidate it.",
            decided_at=date(2026, 12, 13),
        ),
    )
    reopened = planning_state.load_objectives(root, []).objectives[0]
    assert reopened.state == "active"
    assert reopened.result is None
    assert reopened.amendments[-1].prior_result is not None
    assert reopened.amendments[-1].prior_result.evidence[0].criterion == "C1"

    fresh = planning_lifecycle.EvidenceDraft(
        criterion="C1",
        path=EVIDENCE_PATH,
        revision="def5678",
        observed="the revalidated proof ran",
        criterion_fingerprint=effective.fingerprint,
    )
    planning_lifecycle.apply_transition(
        root,
        planning_lifecycle.achieve_objective(
            root,
            "OBJ-001",
            decided_by="validator",
            summary="Proven again against the effective text.",
            rationale="The fresh row carries the effective fingerprint.",
            evidence=(fresh,),
            decided_at=date(2026, 12, 14),
        ),
    )
    result = planning_acceptance.milestone_accept_check(root, "M1")
    row = _criterion_row(result, planning_acceptance)
    assert row.verdict == planning_acceptance.PROVEN
    assert row.revision == "def5678"
    assert not _blockers(result, planning_acceptance.STALE_EVIDENCE)
    assert result.permitted


# ---------------------------------------------------------------------------
# Refusal eight: the effective criterion and the amendment authority (task 418)
# ---------------------------------------------------------------------------


class _QuietDocs:
    """A documentation checker that reports nothing, so a table test measures the table."""

    @staticmethod
    def check_docs_links(root: Path, findings: list[Any], **_: Any) -> None:
        """Record no link finding."""

    @staticmethod
    def check_frontmatter(root: Path, findings: list[Any], **_: Any) -> None:
        """Record no frontmatter finding."""

    @staticmethod
    def check_inventory(root: Path, findings: list[Any], **_: Any) -> None:
        """Record no inventory finding."""

    @staticmethod
    def check_generated_freshness(root: Path, findings: list[Any]) -> None:
        """Record no stale generated region."""

    @staticmethod
    def check_records(corpus: Any, findings: list[Any]) -> None:
        """Record no record-schema finding."""

    @staticmethod
    def docs_audit_result(root: Path, today: Any) -> None:
        """Report no review record and therefore no review finding."""


def _deferred_objective(
    criteria: tuple[str, ...] = ("C1",),
    *,
    rationale: str,
    field: str = "criteria",
    actor: str = "maintainer",
) -> dict[str, Any]:
    """Return a deferred objective carrying one owner amendment."""
    objective = _active_objective(criteria)
    objective["state"] = "deferred"
    objective["disposition"] = {
        "decided_by": "validator",
        "decided_at": date(2026, 12, 12),
        "rationale": "waiting on the dependency",
        "reentry_when": "the dependency lands",
        "review_by": date(2027, 6, 1),
    }
    objective["amendments"] = [
        {
            "actor": actor,
            "date": date(2026, 12, 12),
            "rationale": rationale,
            "field": field,
        }
    ]
    return objective


def _tampered_corpus(
    planning_state: types.ModuleType,
    root: Path,
    *,
    amendment: dict[str, Any],
) -> tuple[Any, Any]:
    """Return the loaded corpus with ``OBJ-001`` carrying a hand-built replacement.

    The typed loader refuses the shape, so the entry is constructed without
    validation. That is exactly the defence in depth this fixture exercises: the
    corpus a loader refuses can still be handed to the gate, and the gate answers
    on its own. The validated record is returned beside the corpus so the test can
    prove the loader refuses the same entry.
    """
    corpus = planning_state.load_corpus(root)
    objective = corpus.objective("OBJ-001")
    assert objective is not None
    assert corpus.objectives is not None
    entry = planning_state.AmendmentRecord.model_construct(**amendment)
    fields = {name: getattr(objective, name) for name in type(objective).model_fields}
    fields["amendments"] = (entry,)
    tampered = planning_state.ObjectiveRecord.model_construct(**fields)
    ledger = corpus.objectives.model_copy(update={"objectives": (tampered,)})
    return replace(corpus, objectives=ledger), fields


def test_an_amended_criterion_prints_both_texts_and_follows_the_effective_text(
    planning_acceptance: types.ModuleType,
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """The row uses the effective text, prints both and keeps the six cells."""
    effective_text = "Claim C1, strengthened."
    root = _repository(
        tmp_path,
        objective=_achieved_objective(
            fingerprint=planning_state.criterion_fingerprint(effective_text),
            amendments=[_replacement(replacement=effective_text)],
        ),
    )

    result = planning_acceptance.milestone_accept_check(root, "M1")

    row = _criterion_row(result, planning_acceptance)
    assert row.verdict == planning_acceptance.PROVEN
    assert row.criterion == f"C1 - {effective_text}"
    assert len(row.cells) == 6
    assert row.amended
    assert row.amendment_line == (
        'amended: OBJ-001/C1 admitted "Claim C1" -> effective '
        '"Claim C1, strengthened." (strengthens, authority AM-1)'
    )
    report = result.report()
    assert row.line in report
    start = report.index(row.line)
    assert report[start + 1] == row.amendment_line
    claim = next(
        item
        for item in result.evidence
        if item.kind == planning_acceptance.ACCEPTS_WHEN_KIND
    )
    assert claim.amended
    assert claim.amendment_line == row.amendment_line
    assert result.permitted


def test_the_amended_sub_line_is_absent_when_the_texts_agree(
    planning_acceptance: types.ModuleType,
    tmp_path: Path,
) -> None:
    """An unchanged criterion renders exactly as before: no marker, no sub-line."""
    root = _repository(tmp_path, objective=_achieved_objective())

    result = planning_acceptance.milestone_accept_check(root, "M1")

    row = _criterion_row(result, planning_acceptance)
    assert not row.amended
    assert row.amendment_line == ""
    assert not any(line.startswith("amended:") for line in result.report())


def test_stale_evidence_names_the_amendment_that_invalidated_it(
    planning_acceptance: types.ModuleType,
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A superseded requirement blocks against stale proof and names the amendment."""
    admitted_fingerprint = planning_state.criterion_fingerprint("Claim C1")
    effective_text = "Claim C1, strengthened."
    root = _repository(
        tmp_path,
        objective=_achieved_objective(
            fingerprint=admitted_fingerprint,
            amendments=[_replacement(replacement=effective_text)],
        ),
    )

    result = planning_acceptance.milestone_accept_check(root, "M1")

    row = _criterion_row(result, planning_acceptance)
    assert row.verdict == planning_acceptance.BLOCKED
    assert row.code == planning_acceptance.STALE_EVIDENCE
    assert "The effective text was set by the amendment by 'tech-lead'" in row.detail
    assert "2026-12-12" in row.detail
    assert "strengthens" in row.detail
    assert "authority AM-1" in row.detail
    assert "next:" in row.detail
    blocker = _blockers(result, planning_acceptance.STALE_EVIDENCE)[0]
    assert "the amendment by 'tech-lead'" in blocker.reason
    assert not result.permitted


def test_a_weakening_approved_by_a_validator_is_refused_at_the_gate(
    planning_acceptance: types.ModuleType,
    planning_state: types.ModuleType,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """The gate refuses a weakening whose recorded approver is not the maintainer."""
    root = _repository(tmp_path, objective=_achieved_objective())
    patched, fields = _tampered_corpus(
        planning_state,
        root,
        amendment=_replacement(
            replacement="Claim C1, weakened.",
            classification="weakens",
            authority="AM-1",
        ),
    )
    monkeypatch.setattr(
        planning_acceptance.planning_state, "load_corpus", lambda _root: patched
    )

    result = planning_acceptance.milestone_accept_check(root, "M1")

    blockers = _blockers(result, planning_acceptance.UNAUTHORISED_AMENDMENT)
    assert len(blockers) == 1
    assert blockers[0].code == "unauthorised-amendment"
    assert "OBJ-001/C1" in blockers[0].reason
    assert "'validator'" in blockers[0].reason
    assert "maintainer" in blockers[0].reason
    assert blockers[0].subject == "OBJ-001"
    assert not result.permitted
    # The loader refuses the same entry, so the gate's answer is defence in
    # depth rather than the only check, and its code is not a loader class.
    with pytest.raises(ValueError):
        planning_state.ObjectiveRecord(**fields)
    assert planning_acceptance.UNAUTHORISED_AMENDMENT not in {
        finding.check for finding in patched.findings
    }


def test_a_replacement_recording_no_authority_is_refused_at_the_gate(
    planning_acceptance: types.ModuleType,
    planning_state: types.ModuleType,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """An absent authority is refused, never invented or assumed."""
    root = _repository(tmp_path, objective=_achieved_objective())
    patched, _ = _tampered_corpus(
        planning_state,
        root,
        amendment=_replacement(authority=None),
    )
    monkeypatch.setattr(
        planning_acceptance.planning_state, "load_corpus", lambda _root: patched
    )

    result = planning_acceptance.milestone_accept_check(root, "M1")

    blockers = _blockers(result, planning_acceptance.UNAUTHORISED_AMENDMENT)
    assert len(blockers) == 1
    assert "records no authority" in blockers[0].reason
    assert "OBJ-001/C1" in blockers[0].reason
    assert "amendment to" not in blockers[0].line


def test_a_clarification_and_a_strengthening_are_approved_by_the_validator(
    planning_acceptance: types.ModuleType,
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """Both in-scope classifications are acceptable with a validator approver."""
    for classification in ("clarifies", "strengthens"):
        text = f"Claim C1, {classification}."
        root = _repository(
            tmp_path / classification,
            objective=_achieved_objective(
                fingerprint=planning_state.criterion_fingerprint(text),
                amendments=[
                    _replacement(
                        replacement=text,
                        classification=classification,
                        authority="AM-1",
                    )
                ],
            ),
        )

        result = planning_acceptance.milestone_accept_check(root, "M1")

        assert not _blockers(result, planning_acceptance.UNAUTHORISED_AMENDMENT)
        assert result.permitted


def test_a_maintainer_approved_weakening_clears_the_gate(
    planning_acceptance: types.ModuleType,
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A weakening citing its instrument and approved by the maintainer is admissible."""
    text = "Claim C1, weakened."
    root = _repository(
        tmp_path,
        objective=_achieved_objective(
            fingerprint=planning_state.criterion_fingerprint(text),
            amendments=[
                _replacement(
                    replacement=text,
                    classification="weakens",
                    authority="AM-1",
                    approved_by="maintainer",
                )
            ],
        ),
    )

    result = planning_acceptance.milestone_accept_check(root, "M1")

    assert not _blockers(result, planning_acceptance.UNAUTHORISED_AMENDMENT)
    assert result.permitted


def test_a_role_recorded_as_the_instrument_clears_nothing_at_the_gate(
    planning_acceptance: types.ModuleType,
    planning_state: types.ModuleType,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """Negative control: ``authority: maintainer`` is a citation, not the approver."""
    root = _repository(tmp_path, objective=_achieved_objective())
    patched, _ = _tampered_corpus(
        planning_state,
        root,
        amendment=_replacement(
            replacement="Claim C1, weakened.",
            classification="weakens",
            authority="maintainer",
            approved_by="validator",
        ),
    )
    monkeypatch.setattr(
        planning_acceptance.planning_state, "load_corpus", lambda _root: patched
    )

    result = planning_acceptance.milestone_accept_check(root, "M1")

    blockers = _blockers(result, planning_acceptance.UNAUTHORISED_AMENDMENT)
    assert len(blockers) == 1
    assert "'validator'" in blockers[0].reason
    assert not result.permitted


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


@pytest.mark.parametrize(("change_class", "approver", "clears"), CHANGE_CLASS_MATRIX)
def test_each_recorded_change_class_resolves_at_the_gate(
    planning_acceptance: types.ModuleType,
    planning_state: types.ModuleType,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    change_class: str,
    approver: str,
    clears: bool,
) -> None:
    """The gate asks the one matrix for the class the record carries."""
    text = "Claim C1, clarified."
    amendment = _replacement(
        replacement=text,
        classification="clarifies",
        change_class=change_class,
        approved_by=approver,
    )
    if clears:
        root = _repository(
            tmp_path,
            objective=_achieved_objective(
                fingerprint=planning_state.criterion_fingerprint(text),
                amendments=[amendment],
            ),
        )
        result = planning_acceptance.milestone_accept_check(root, "M1")
        assert not _blockers(result, planning_acceptance.UNAUTHORISED_AMENDMENT)
        assert result.permitted
        return

    root = _repository(tmp_path, objective=_achieved_objective())
    patched, _ = _tampered_corpus(planning_state, root, amendment=amendment)
    monkeypatch.setattr(
        planning_acceptance.planning_state, "load_corpus", lambda _root: patched
    )
    result = planning_acceptance.milestone_accept_check(root, "M1")
    blockers = _blockers(result, planning_acceptance.UNAUTHORISED_AMENDMENT)
    assert len(blockers) == 1
    assert "OBJ-001/C1" in blockers[0].reason
    assert change_class in blockers[0].reason
    assert f"'{approver}'" in blockers[0].reason
    assert "maintainer" in blockers[0].reason
    assert not result.permitted


def test_a_clarifies_that_removes_an_obligation_is_refused_at_the_gate(
    planning_acceptance: types.ModuleType,
    planning_state: types.ModuleType,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """Negative control at the gate: the same record is refused or cleared by the role."""
    amendment = _replacement(
        replacement="Claim C1, clarified.",
        classification="clarifies",
        change_class="obligation-removal",
        authority="maintainer",
        approved_by="validator",
    )
    root = _repository(tmp_path, objective=_achieved_objective())
    patched, _ = _tampered_corpus(planning_state, root, amendment=amendment)
    monkeypatch.setattr(
        planning_acceptance.planning_state, "load_corpus", lambda _root: patched
    )

    result = planning_acceptance.milestone_accept_check(root, "M1")

    blockers = _blockers(result, planning_acceptance.UNAUTHORISED_AMENDMENT)
    assert len(blockers) == 1
    assert "obligation-removal" in blockers[0].reason
    assert "'validator'" in blockers[0].reason
    assert "maintainer" in blockers[0].reason
    assert not result.permitted

    cleared, _ = _tampered_corpus(
        planning_state,
        root,
        amendment={**amendment, "approved_by": "maintainer"},
    )
    monkeypatch.setattr(
        planning_acceptance.planning_state, "load_corpus", lambda _root: cleared
    )
    assert not _blockers(
        planning_acceptance.milestone_accept_check(root, "M1"),
        planning_acceptance.UNAUTHORISED_AMENDMENT,
    )


def test_a_generic_scope_authorisation_clears_nothing(
    planning_acceptance: types.ModuleType,
    tmp_path: Path,
) -> None:
    """An amendment whose rationale names no criterion authorises no requirement."""
    root = _repository(
        tmp_path,
        objective=_deferred_objective(rationale="scope reduction for this objective"),
    )

    result = planning_acceptance.milestone_accept_check(root, "M1")

    blockers = _blockers(result, planning_acceptance.MANDATORY_OBJECTIVE)
    assert len(blockers) == 1
    assert "no owner scope amendment naming C1" in blockers[0].reason
    assert result.amendments == ()


def test_a_criterion_named_scope_authorisation_clears_that_criterion_only(
    planning_acceptance: types.ModuleType,
    tmp_path: Path,
) -> None:
    """The named criterion clears; the neighbour the rationale does not name stays."""
    cleared = _repository(
        tmp_path / "named",
        objective=_deferred_objective(rationale="C1 is deferred until it lands"),
    )
    result = planning_acceptance.milestone_accept_check(cleared, "M1")
    assert not _blockers(result, planning_acceptance.MANDATORY_OBJECTIVE)
    assert len(result.amendments) == 1
    # The quote carries what the record holds and invents no authority.
    quote = result.amendments[0].quote
    assert quote.startswith("C1 scope amended by 'maintainer' on 2026-12-12")
    assert "(field criteria)" in quote
    assert "amendment to" not in quote
    assert any("C1 is deferred" in line for line in result.report())

    near_miss = _repository(
        tmp_path / "near-miss",
        objective=_deferred_objective(
            criteria=("C1", "C10"),
            rationale="C10 is deferred until it lands",
        ),
    )
    partial = planning_acceptance.milestone_accept_check(near_miss, "M1")
    blockers = _blockers(partial, planning_acceptance.MANDATORY_OBJECTIVE)
    assert len(blockers) == 1
    assert "naming C1" in blockers[0].reason
    assert len(partial.amendments) == 1


def test_the_authority_policy_is_the_one_export_task_420_consumes(
    planning_acceptance: types.ModuleType,
) -> None:
    """One matrix, one refusal function: the seam 420's CLI calls instead of copying."""
    policy = planning_acceptance.authority_policy()
    assert policy is planning_acceptance.authority_policy()
    leaf = sys.modules["planning_authority"]
    assert planning_acceptance.authority_policy is leaf.authority_policy
    assert planning_acceptance.may_approve is leaf.may_approve
    assert planning_acceptance.INSIDE_SCOPE == leaf.INSIDE_SCOPE
    assert planning_acceptance.PROPOSER_ROLES == leaf.PROPOSER_ROLES
    assert policy == {
        ("clarifies", "inside-approved-scope"): frozenset({
            "validator",
            "maintainer",
            "product-owner",
        }),
        ("strengthens", "inside-approved-scope"): frozenset({
            "validator",
            "maintainer",
            "product-owner",
        }),
        ("weakens", "inside-approved-scope"): frozenset({"maintainer"}),
        ("*", "product-intent"): frozenset({"maintainer"}),
        ("*", "mandatory-scope-expansion"): frozenset({"maintainer"}),
        ("*", "obligation-removal"): frozenset({"maintainer"}),
    }
    assert planning_acceptance.PROPOSER_ROLES == frozenset({"planner"})
    may = planning_acceptance.may_approve
    assert may("clarifies", "inside-approved-scope", "validator") is None
    assert may("strengthens", "inside-approved-scope", "maintainer") is None
    assert may("weakens", "inside-approved-scope", "validator") is not None
    assert may("clarifies", "inside-approved-scope", "tech-lead") is not None
    assert may("weakens", "product-intent", "maintainer") is None
    assert may("clarifies", "product-intent", "validator") is not None
    assert may("clarifies", "no-such-change", "maintainer") is not None
    # The product authority may approve a clarification; every class the ruling
    # reserves to the maintainer stays reserved to the maintainer.
    assert may("clarifies", "inside-approved-scope", "product-owner") is None
    assert may("strengthens", "inside-approved-scope", "product-owner") is None
    assert may("weakens", "inside-approved-scope", "product-owner") is not None


def test_the_evidence_header_is_the_six_published_cells(
    planning_acceptance: types.ModuleType,
    tmp_path: Path,
) -> None:
    """The header task 396 embeds stays six cells, byte-identical, even when amended."""
    assert planning_acceptance.EVIDENCE_HEADER == (
        "requirement",
        "criterion",
        "evidence path",
        "revision",
        "observation",
        "verdict",
    )
    root = _repository(
        tmp_path,
        objective=_achieved_objective(amendments=[_replacement()]),
    )

    result = planning_acceptance.milestone_accept_check(root, "M1")

    header = next(line for line in result.report() if line.startswith("| requirement"))
    assert header == (
        "| requirement | criterion | evidence path | revision | observation | verdict |"
    )
    assert all(len(row.cells) == 6 for row in result.evidence)
    assert all(row.line.count("|") == 7 for row in result.evidence)


def test_the_live_evidence_tables_carry_the_amended_criteria(
    planning_acceptance: types.ModuleType,
    planning_state: types.ModuleType,
) -> None:
    """The live ledger's three approved replacements are R08, OBJ-006/C1 and OBJ-019/C1.

    The claim migration of task 419 gave every milestone claim a reference, so the
    tables resolve the referenced criterion and print its text; ``OBJ-001``/C8 is
    R08's reconstruction, ``OBJ-006``/C1 is the amendment the planning repair
    recorded, and ``OBJ-019``/C1 is the 2026-12-14 actualisation of the mandatory-gate
    criterion, so ``PWF-01`` alone shows the amended pair among these milestones and
    the six published cells are unchanged. The documentation checker is replaced by
    a silent double: this test measures the evidence table, and the documentation
    lane has its own tests.
    """
    corpus = planning_state.load_corpus(_REPO_ROOT)
    assert corpus.objectives is not None
    replacements = {
        (objective.id, amendment.criterion)
        for objective in corpus.objectives.objectives
        for amendment in objective.amendments
        if amendment.is_replacement
    }
    assert replacements == {
        ("OBJ-001", "C8"),
        ("OBJ-006", "C1"),
        ("OBJ-019", "C1"),
    }
    for milestone in ("PWF-01", "EB-01", "AMD-01"):
        result = planning_acceptance.milestone_accept_check(
            _REPO_ROOT, milestone, docs_checker=_QuietDocs
        )
        report = result.report()
        header = next(line for line in report if line.startswith("| requirement"))
        assert header == (
            "| requirement | criterion | evidence path | revision | observation | "
            "verdict |"
        )
        assert all(len(row.cells) == 6 for row in result.evidence)
        assert {row.qualified for row in result.evidence if row.amended} == (
            {"OBJ-001/C8"} if milestone == "PWF-01" else set()
        )
        assert sum(1 for line in report if line.startswith("amended:")) == sum(
            1 for row in result.evidence if row.amended
        )
        assert sum(1 for line in report if line.startswith("| ")) == (
            len(result.evidence) + 1
        )
        claims = [
            row
            for row in result.evidence
            if row.kind == planning_acceptance.ACCEPTS_WHEN_KIND
        ]
        assert claims, milestone
        assert not [
            row for row in claims if row.code == planning_acceptance.CLAIM_REFERENCE
        ], milestone
        assert all(row.criterion.startswith(f"{row.subject} - ") for row in claims)


# ---------------------------------------------------------------------------
# Claims as references to objective criteria (task 419)
# ---------------------------------------------------------------------------

#: The insertion recovered from commit ``472886e8`` (audit 415 section 11.1),
#: byte for byte. A test may quote it because the audit is the evidence.
R08_INSERTION = (
    "; hierarchy amended to include an optional batch parent by the Product Owner "
    "ruling of 2026-12-12"
)


def _claim_row(result: Any, module: types.ModuleType) -> Any:
    """Return the one ``accepts_when`` row of a single-claim fixture."""
    rows = [row for row in result.evidence if row.kind == module.ACCEPTS_WHEN_KIND]
    assert len(rows) == 1, rows
    return rows[0]


def test_a_claim_reference_resolves_to_the_referenced_criterion_text(
    planning_acceptance: types.ModuleType,
    tmp_path: Path,
) -> None:
    """The row keeps the claim id and prints the criterion's effective text."""
    root = _repository(tmp_path, objective=_achieved_objective())

    result = planning_acceptance.milestone_accept_check(root, "M1")

    claim = _claim_row(result, planning_acceptance)
    criterion = _criterion_row(result, planning_acceptance)
    assert claim.subject == "C1"
    assert claim.qualified == "OBJ-001/C1"
    assert claim.cells[0] == "M1 C1"
    assert claim.criterion == criterion.criterion == "C1 - Claim C1"
    assert claim.verdict == planning_acceptance.PROVEN
    assert claim.detail == ""
    assert result.permitted


def test_a_broken_claim_reference_blocks_and_names_the_target(
    planning_acceptance: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A legacy text, a mislabelled claim and a dangling target are all refused."""
    cases = {
        "legacy": "C1 \u2014 Alpha claim",
        "mislabelled": "C2 · OBJ-001/C1 - mislabelled claim",
        "unknown-criterion": "C9 · OBJ-001/C9 - unknown criterion",
        "unbound-objective": "C1 · OBJ-009/C1 - unbound objective",
    }
    for name, claim_text in cases.items():
        root = _repository(
            tmp_path / name,
            milestone=_milestone(accepts_when=[claim_text]),
            objective=_active_objective(),
        )

        result = planning_acceptance.milestone_accept_check(root, "M1")

        claim = _claim_row(result, planning_acceptance)
        assert claim.verdict == planning_acceptance.BLOCKED, name
        assert claim.code == planning_acceptance.CLAIM_REFERENCE, name
        assert "position 1 of M1" in claim.detail, name
        assert "next:" in claim.detail, name
        assert not result.permitted
        blocker = _blockers(result, planning_acceptance.CLAIM_REFERENCE)[0]
        assert blocker.line.startswith("[claim-reference] M1 blocked by "), name
        assert blocker.owner == "tech-lead", name
    # The target is named, never guessed at or silently resolved.
    dangling = _repository(
        tmp_path / "named",
        milestone=_milestone(accepts_when=["C9 · OBJ-001/C9 - unknown criterion"]),
        objective=_active_objective(),
    )
    detail = _claim_row(
        planning_acceptance.milestone_accept_check(dangling, "M1"),
        planning_acceptance,
    ).detail
    assert "OBJ-001/C9" in detail
    assert "no objective bound to M1 declares" in detail


def test_a_mapping_claim_is_refused_without_printing_its_content(
    planning_acceptance: types.ModuleType,
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A mapping claim is refused by shape, and a stringified one is never echoed."""
    root = _repository(tmp_path)
    corpus = planning_state.load_corpus(root)
    objective = corpus.objective("OBJ-001")
    assert objective is not None
    criteria = planning_acceptance._criterion_ids((objective,))

    mapping = planning_acceptance.resolve_claim_reference(
        {"C1": "Alpha claim", "evidence": "x"}, "M1", 2, criteria
    )
    assert mapping.target is None
    assert "dict" in mapping.problem
    assert "{" not in mapping.problem
    assert "Alpha claim" not in mapping.problem

    stringified = planning_acceptance.resolve_claim_reference(
        "{'C1': 'Alpha claim'}", "M1", 2, criteria
    )
    assert stringified.target is None
    assert "stringified collection" in stringified.problem
    assert "Alpha claim" not in stringified.problem


def test_an_amended_criterion_shows_the_amended_line_through_a_claim_reference(
    planning_acceptance: types.ModuleType,
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A reference follows the effective text and the amended pair is printed once."""
    effective_text = "Claim C1, clarified."
    root = _repository(
        tmp_path,
        objective=_achieved_objective(
            fingerprint=planning_state.criterion_fingerprint(effective_text),
            amendments=[
                _replacement(
                    replacement=effective_text,
                    classification="clarifies",
                    authority="validator",
                )
            ],
        ),
    )

    result = planning_acceptance.milestone_accept_check(root, "M1")

    claim = _claim_row(result, planning_acceptance)
    criterion = _criterion_row(result, planning_acceptance)
    assert claim.verdict == planning_acceptance.PROVEN
    assert claim.criterion == f"C1 - {effective_text}"
    assert claim.amended
    assert claim.amendment_line == criterion.amendment_line
    report = result.report()
    assert claim.line in report
    assert report[report.index(claim.line) + 1] == claim.amendment_line
    assert sum(1 for line in report if line.startswith("amended:")) == 2
    assert result.permitted


def test_every_live_claim_is_a_reference_to_a_criterion_of_its_own_milestone(
    planning_acceptance: types.ModuleType,
    planning_state: types.ModuleType,
) -> None:
    """Every registry claim is a string that resolves inside its own milestone.

    The expected count is derived from the milestones' ``accepts_when`` entries
    rather than pinned to the corpus snapshot, so admitting a milestone with
    legitimate claims cannot turn a correct corpus red.

    The bounded exemption is the integrated upstream milestones in
    :data:`_LEGACY_UNMIGRATED_MILESTONES` whose claims are still prose pending
    the deferred retrofit task 454: each must have no objectives in the ledger
    and only string claims, and contributes no expected count. Any other
    milestone keeps the strict reference rule.
    """
    corpus = planning_state.load_corpus(_REPO_ROOT)
    assert corpus.registry is not None
    assert corpus.objectives is not None
    by_id = {milestone.id: milestone for milestone in corpus.registry.milestones}
    assert _LEGACY_UNMIGRATED_MILESTONES <= set(by_id)
    for identifier in sorted(_LEGACY_UNMIGRATED_MILESTONES):
        assert by_id[identifier].accepts_when, identifier
    all_claims = [
        claim
        for milestone in corpus.registry.milestones
        for claim in milestone.accepts_when
    ]
    assert all(isinstance(claim, str) for claim in all_claims)
    expected = sum(
        len(milestone.accepts_when)
        for milestone in corpus.registry.milestones
        if milestone.id not in _LEGACY_UNMIGRATED_MILESTONES
    )
    assert expected > 0
    seen = 0
    for milestone in corpus.registry.milestones:
        objectives = [
            objective
            for objective in corpus.objectives.objectives
            if objective.milestone == milestone.id
        ]
        if milestone.id in _LEGACY_UNMIGRATED_MILESTONES:
            assert objectives == [], milestone.id
            assert all(isinstance(claim, str) for claim in milestone.accepts_when), (
                milestone.id
            )
            continue
        criteria = planning_acceptance._criterion_ids(objectives)
        assert milestone.accepts_when, milestone.id
        for position, claim in enumerate(milestone.accepts_when, start=1):
            assert isinstance(claim, str), (milestone.id, position)
            reference = planning_acceptance.resolve_claim_reference(
                claim, milestone.id, position, criteria
            )
            assert reference.problem == "", (milestone.id, position, claim)
            assert reference.target is not None
            assert reference.target.objective.milestone == milestone.id
            assert reference.label == reference.target.criterion.id
            assert claim == (
                f"{reference.label} · {reference.qualified} - {reference.handle}"
            )
            seen += 1
    assert seen == expected, (seen, expected)


def test_no_live_claim_duplicates_the_criterion_it_references(
    planning_acceptance: types.ModuleType,
    planning_state: types.ModuleType,
) -> None:
    """A handle is a label, never the criterion text and never a long run of it.

    The rule is the one ``AMD-01`` states: a claim references the criterion and
    does not copy it. A handle that is a prefix, a suffix or a substring of the
    effective statement is a copy; so is one that shares a contiguous verbatim run
    of five or more words with it. Every migrated live claim satisfies the rule.

    The bounded exemption is the integrated upstream milestones in
    :data:`_LEGACY_UNMIGRATED_MILESTONES` whose claims are still prose pending
    the deferred retrofit task 454: each must have no objectives in the ledger
    and only string claims, and contributes no expected count. Any other
    milestone keeps the strict duplication rule. The expected count is derived
    from the milestones' ``accepts_when`` entries, not pinned to the corpus
    snapshot.
    """
    corpus = planning_state.load_corpus(_REPO_ROOT)
    assert corpus.registry is not None
    assert corpus.objectives is not None
    by_id = {milestone.id: milestone for milestone in corpus.registry.milestones}
    assert _LEGACY_UNMIGRATED_MILESTONES <= set(by_id)
    for identifier in sorted(_LEGACY_UNMIGRATED_MILESTONES):
        assert by_id[identifier].accepts_when, identifier
    all_claims = [
        claim
        for milestone in corpus.registry.milestones
        for claim in milestone.accepts_when
    ]
    assert all(isinstance(claim, str) for claim in all_claims)
    expected = sum(
        len(milestone.accepts_when)
        for milestone in corpus.registry.milestones
        if milestone.id not in _LEGACY_UNMIGRATED_MILESTONES
    )
    assert expected > 0
    checked = 0
    for milestone in corpus.registry.milestones:
        objectives = [
            objective
            for objective in corpus.objectives.objectives
            if objective.milestone == milestone.id
        ]
        if milestone.id in _LEGACY_UNMIGRATED_MILESTONES:
            assert objectives == [], milestone.id
            assert all(isinstance(claim, str) for claim in milestone.accepts_when), (
                milestone.id
            )
            continue
        criteria = planning_acceptance._criterion_ids(objectives)
        for position, claim in enumerate(milestone.accepts_when, start=1):
            reference = planning_acceptance.resolve_claim_reference(
                claim, milestone.id, position, criteria
            )
            assert reference.target is not None
            statement = reference.target.objective.effective_criterion(
                reference.target.criterion.id
            ).effective
            handle = _normalised(reference.handle)
            assert handle, (milestone.id, position)
            assert handle not in _normalised(statement), (milestone.id, claim)
            assert not _shares_five_words(handle, _normalised(statement)), (
                milestone.id,
                claim,
            )
            checked += 1
    assert checked == expected, (checked, expected)


def test_the_r08_pair_is_the_admitted_text_plus_the_recovered_insertion(
    planning_state: types.ModuleType,
) -> None:
    """R08 is repaired as an amendment: admitted intact, effective recovered."""
    corpus = planning_state.load_corpus(_REPO_ROOT)
    objective = corpus.objective("OBJ-001")
    assert objective is not None
    text = objective.effective_criterion("C8")
    assert len(R08_INSERTION) == 97
    admitted = text.admitted.strip()
    assert admitted.endswith(".")
    assert text.effective == admitted[:-1] + R08_INSERTION + "."
    amendment = text.replacements[-1]
    assert amendment.criterion == "C8"
    assert amendment.classification == "clarifies"
    assert amendment.authority == "EB-1"
    assert amendment.actor == "product-owner"
    assert amendment.state == "approved"
    assert amendment.approved_by == "product-owner"
    assert amendment.approved_at == date(2026, 12, 12)
    assert "415" in amendment.rationale
    # The repair appends an amendment: no other criterion moved, and no other
    # criterion of OBJ-001 carries a replacement.
    for criterion in objective.criteria:
        effective = objective.effective_criterion(criterion.id)
        assert effective.admitted == criterion.statement
        if criterion.id != "C8":
            assert not effective.amended, criterion.id
            assert effective.effective == criterion.statement
    assert len(objective.criteria) == 10


def test_the_live_r08_replacement_resolves_at_the_gate(
    planning_acceptance: types.ModuleType,
    planning_state: types.ModuleType,
) -> None:
    """The live replacement carries no class, resolves to unchanged scope and clears.

    ``OBJ-001/C8`` was approved before the field existed, so the compatibility
    rule keeps it loading, rendering and resolving: the gate records no authority
    refusal and the effective text is the recorded replacement.
    """
    corpus = planning_state.load_corpus(_REPO_ROOT)
    objective = corpus.objective("OBJ-001")
    assert objective is not None
    assert planning_acceptance.amendment_authority_refusals(objective) == ()
    amendment = objective.effective_criterion("C8").replacements[-1]
    assert amendment.change_class is None
    assert amendment.resolved_change_class == planning_acceptance.INSIDE_SCOPE
    assert objective.effective_criterion("C8").effective == amendment.replacement


def _normalised(text: str) -> str:
    """Return one text lowercased with its whitespace collapsed to single spaces."""
    return " ".join(text.lower().split())


def _words(text: str) -> list[str]:
    """Return the word tokens of one normalised text, keeping underscores."""
    return [token for token in re.split(r"[^0-9a-z_]+", text) if token]


def _shares_five_words(handle: str, statement: str) -> bool:
    """Return whether the two texts share a contiguous verbatim run of five words."""
    handle_words = _words(handle)
    statement_text = " " + " ".join(_words(statement)) + " "
    for start in range(len(handle_words) - 4):
        run = " ".join(handle_words[start : start + 5])
        if f" {run} " in statement_text:
            return True
    return False
