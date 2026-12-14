"""Contract tests for the guarded acceptance apply and the safe retention purge.

The module under test is ``.ai/tools/planning_retention.py`` and the CLI it backs,
``roadmap.py milestone accept-apply``. Every fixture is a miniature planning
repository under ``tmp_path``: two registry milestones, an achieved objective
with pinned evidence, the finished and open task queues, the plan and research a
milestone cites, its validation, lane, audit and scratch artifacts, a decision
register and the archive document. The loader rule of
``tests/test_planning_state.py`` applies: ``.ai/tools`` goes on ``sys.path`` and
``planning_retention`` imports its siblings by name.

Scenario A35 is the end-to-end acceptance with a dependent milestone, a shared
artifact and a double cleanup. Scenario A36 is the shared-evidence refusal and
the interruption between the archive write and the deletions. The negative
cases are the deliverable: each preflight class with the owner it names, the
out-of-sync replay that refuses with both digests, the usage refusals and the
digest proof that a dry run writes nothing.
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
RETENTION_PATH = _TOOLS / "planning_retention.py"
STATE_PATH = _TOOLS / "planning_state.py"
WRITE_PATH = _TOOLS / "planning_write.py"
ROADMAP_PATH = _TOOLS / "roadmap.py"
ACCEPTANCE_PATH = _TOOLS / "planning_acceptance.py"

REGISTRY_PATH = ".ai/roadmap.yaml"
OBJECTIVES_PATH = ".ai/objectives.yaml"
ARCHIVE_PATH = "docs/roadmap/archive/2026.md"
RULES_PATH = "docs/00-overview/doc-maintenance-rules.md"
REPORT_PATH = "docs/00-overview/doc-review.md"
ALPHA_PATH = "docs/00-overview/alpha.md"
TRACK_PATH = "docs/roadmap/r-pwf.md"
DECISION_PATH = "docs/00-overview/decision-register.md"
PLAN_1 = ".ai/plans/97.md"
PLAN_2 = ".ai/plans/98.md"
RESEARCH = ".ai/research/r1.md"
DONE_383 = ".ai/tasks/done/383-implementation.yaml"
TODO_500 = ".ai/tasks/todo/500-dependent.yaml"
VALIDATION = ".ai/tasks/validation/m1-report.md"
LANE = ".ai/tmp/validate-impl/m1-batch.md"
AUDIT = ".ai/audit/05-data-pipeline/m1-findings.md"
MENTION_ONLY = ".ai/tasks/validation/joint-review.md"
SCRATCH = ".ai/tmp/m1-scratch/notes.md"
EVIDENCE = "evidence/proof.txt"
SHARED = "evidence/shared.txt"
ADMITTED_TEXT = "Claim C1"
AMENDED_TEXT = "Claim C1 amended: the proof is pinned beside the admitted text."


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
def planning_retention() -> types.ModuleType:
    """Return the retention module under test."""
    return _load("planning_retention", RETENTION_PATH)


@pytest.fixture(scope="module")
def planning_state() -> types.ModuleType:
    """Return the canonical planning model the module reads through."""
    return _load("planning_state", STATE_PATH)


@pytest.fixture(scope="module")
def planning_write() -> types.ModuleType:
    """Return the write protocol the module journals through."""
    return _load("planning_write", WRITE_PATH)


@pytest.fixture(scope="module")
def planning_acceptance() -> types.ModuleType:
    """Return the acceptance gate that resolves an ``OBJ-NNN/Cn`` claim."""
    _load("planning_retention", RETENTION_PATH)
    return _load("planning_acceptance", ACCEPTANCE_PATH)


@pytest.fixture(scope="module")
def roadmap() -> types.ModuleType:
    """Return the CLI that backs the ``milestone accept-apply`` verb."""
    _load("planning_retention", RETENTION_PATH)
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


def _rules_document() -> str:
    """Return the maintenance-rules document with its inventory and review record."""
    body = (
        "## Documentation inventory\n\n"
        "| category | owner | source | check | cadence |\n"
        "| --- | --- | --- | --- | --- |\n"
        "| overview | tech-lead | docs/ | docs-link | monthly |\n"
        "\n## Ownership and review cadence\n\n"
        "| owner | cadence_days | last_review | next_due | scope | report |\n"
        "| --- | --- | --- | --- | --- | --- |\n"
        f"| tech-lead | 31 | 2026-12-11 | 2030-01-11 | key documents | {REPORT_PATH} |\n"
    )
    return _document("doc-maintenance-rules", body)


def _archive_document() -> str:
    """Return the archive document the acceptance row is appended to."""
    body = (
        "## Rule\n\n"
        "Append-only.\n\n"
        "## Accepted\n\n"
        "| ID | Milestone | Accepted | Evidence |\n"
        "| --- | --- | --- | --- |\n"
        "| `OLD-1` | Seed row | accepted | `0000000` |\n"
    )
    return _document("roadmap-archive-2026", body)


def _docs_tree(root: Path) -> None:
    """Write the smallest documentation tree the drift classes read."""
    _write(root, ALPHA_PATH, _document("alpha", "Alpha body."))
    _write(root, RULES_PATH, _rules_document())
    _write(root, TRACK_PATH, _document("r-pwf", "## M1\n"))
    _write(
        root,
        REPORT_PATH,
        _document("doc-review", "Swept 2026-12-11. One routed finding."),
    )
    _write(root, ARCHIVE_PATH, _archive_document())


def _milestone(
    identifier: str,
    *,
    title: str,
    owner: str,
    plan: str,
    status: str = "in-progress",
) -> dict[str, Any]:
    """Return one registry milestone row carrying a reference claim."""
    return {
        "id": identifier,
        "track": "pwf",
        "title": title,
        "status": status,
        "owner": owner,
        "plan": plan,
        "review_by": date(2027, 6, 1),
        "accepts_when": [f"C1 · OBJ-001/C1 - {title} claim"],
    }


def _achieved_objective(*, state: str = "achieved", evidence: str = EVIDENCE) -> dict:
    """Return an objective bound to M1 with one pinned proof per criterion."""
    record: dict[str, Any] = {
        "id": "OBJ-001",
        "statement": "Alpha",
        "owner": "tech-lead",
        "milestone": "M1",
        "kind": "product",
        "scope": "Alpha scope",
        "state": state,
        "criteria": [
            {"id": "C1", "statement": "Claim C1", "mandatory": True},
        ],
        "sources": [],
    }
    if state == "achieved":
        record["result"] = {
            "summary": "proven",
            "evidence": [
                {
                    "criterion": "C1",
                    "path": evidence,
                    "revision": "abc1234",
                    "observed": "the proof ran",
                }
            ],
        }
        record["disposition"] = {
            "decided_by": "validator",
            "decided_at": date(2026, 12, 12),
            "rationale": "proven at the pinned revision",
        }
    return record


def _active_citing_objective(
    path: str,
    *,
    identifier: str = "OBJ-002",
    milestone: str = "M2",
) -> dict[str, Any]:
    """Return an active objective on another milestone that cites ``path``."""
    return {
        "id": identifier,
        "statement": "Beta",
        "owner": "tech-lead",
        "milestone": milestone,
        "kind": "product",
        "scope": "Beta scope",
        "state": "active",
        "criteria": [
            {
                "id": "C1",
                "statement": f"Claim C1 against `{path}`",
                "mandatory": True,
            },
        ],
        "sources": [],
    }


def _amended_objective(
    *,
    replacement: str = AMENDED_TEXT,
    rationale: str = f"Proven by the pinned `{EVIDENCE}`.",
    evidence: str = EVIDENCE,
) -> dict[str, Any]:
    """Return an achieved objective whose admitted C1 is replaced by an amendment."""
    record = _achieved_objective(evidence=evidence)
    record["amendments"] = [
        {
            "actor": "product-owner",
            "date": date(2026, 12, 12),
            "kind": "replacement",
            "state": "approved",
            "criterion": "C1",
            "replacement": replacement,
            "classification": "clarifies",
            "authority": "EB-1",
            "approved_by": "product-owner",
            "approved_at": date(2026, 12, 12),
            "rationale": rationale,
        }
    ]
    return record


def _amended_repository(
    tmp_path: Path,
    planning_state: types.ModuleType,
    *,
    replacement: str = AMENDED_TEXT,
    rationale: str | None = None,
    evidence: str = EVIDENCE,
) -> Path:
    """Return a repository whose M1 objective carries one approved replacement.

    The proof is fingerprinted against the effective text, exactly as a
    revalidated evidence row is, so the acceptance gate sees the amended
    criterion as proven rather than stale.
    """
    objective = _amended_objective(
        replacement=replacement,
        rationale=rationale or f"Proven by the pinned `{evidence}`.",
        evidence=evidence,
    )
    objective["result"]["evidence"][0]["criterion_fingerprint"] = (
        planning_state.criterion_fingerprint(replacement)
    )
    return _repository(tmp_path, objective=objective)


def _task(
    identifier: str,
    *,
    status: str,
    milestone: str,
    **fields: Any,
) -> dict[str, Any]:
    """Return one task document with the fields the contract needs."""
    record: dict[str, Any] = {
        "id": identifier,
        "title": f"Task {identifier}",
        "type": "implementation",
        "status": status,
        "priority": "high",
        "roadmap_milestone": milestone,
    }
    record.update(fields)
    return record


def _decision_document(path: str) -> str:
    """Return a decision register that cites ``path``."""
    body = (
        "## Product rules\n\n"
        "| ID | Decision | Rejected alternative | Consequence | Status | Evidence |\n"
        "| --- | --- | --- | --- | --- | --- |\n"
        f"| `D-1` | Alpha | Beta | Gamma | active | ruling `D-1`; `{path}` |\n"
    )
    return _document("decision-register", body)


def _repository(
    tmp_path: Path,
    *,
    objective: dict[str, Any] | None = None,
    objectives: list[dict[str, Any]] | None = None,
    task_383_status: str = "done",
    m1_plan_body: str | None = None,
    m2_plan_body: str | None = None,
    m2_status: str = "in-progress",
    m2_task_files: list[dict[str, str]] | None = None,
    decision_cites: str = EVIDENCE,
    open_m1_task: dict[str, Any] | None = None,
) -> Path:
    """Return a miniature planning repository ready for an acceptance apply."""
    root = tmp_path / "repo"
    _write(
        root,
        REGISTRY_PATH,
        yaml.safe_dump(
            {
                "version": 1,
                "updated": date(2026, 12, 12),
                "tracks": {"pwf": TRACK_PATH},
                "milestones": [
                    _milestone(
                        "M1",
                        title="Milestone one",
                        owner="tech-lead",
                        plan=PLAN_1,
                    ),
                    _milestone(
                        "M2",
                        title="Milestone two",
                        owner="maintainer",
                        plan=PLAN_2,
                        status=m2_status,
                    ),
                ],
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
                "objectives": objectives or [objective or _achieved_objective()],
            },
            sort_keys=False,
        ),
    )
    _docs_tree(root)
    _write(
        root,
        PLAN_1,
        m1_plan_body
        or "# 97 - milestone one\n\nUses `.ai/research/r1.md` and `evidence/shared.txt`.\n",
    )
    _write(
        root,
        PLAN_2,
        m2_plan_body or "# 98 - milestone two\n\nUses `evidence/shared.txt`.\n",
    )
    _write(root, RESEARCH, "The research record for M1.\n")
    _write(root, EVIDENCE, "proof\n")
    _write(root, SHARED, "shared evidence\n")
    _write(
        root,
        DONE_383,
        yaml.safe_dump(
            _task(
                "383",
                status=task_383_status,
                milestone="M1",
                objective="OBJ-001",
                files=[{"path": RESEARCH, "targets": []}],
            ),
            sort_keys=False,
        ),
    )
    _write(
        root,
        TODO_500,
        yaml.safe_dump(
            _task(
                "500",
                status="pending",
                milestone="M2",
                depends_on=["383"],
                files=m2_task_files or [{"path": SHARED, "targets": []}],
            ),
            sort_keys=False,
        ),
    )
    if open_m1_task is not None:
        _write(
            root,
            ".ai/tasks/todo/501-open.yaml",
            yaml.safe_dump(open_m1_task, sort_keys=False),
        )
    _write(root, VALIDATION, "Validation report for M1.\n")
    _write(root, LANE, "Lane report for M1.\n")
    _write(root, AUDIT, "Audit findings that justify M1.\n")
    _write(root, MENTION_ONLY, "A joint review that names M1 in its text.\n")
    _write(root, SCRATCH, "Scratch note for M1.\n")
    _write(root, DECISION_PATH, _decision_document(decision_cites))
    return root


def _digest(path: Path) -> str:
    """Return the SHA-256 digest of one file."""
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _files_containing(root: Path, text: str) -> list[str]:
    """Return every repository file whose text contains ``text``."""
    found: list[str] = []
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        try:
            content = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        if text in content:
            found.append(path.relative_to(root).as_posix())
    return found


def _milestone_record(root: Path, planning_state: types.ModuleType) -> Any:
    """Return the M1 milestone record from ``root``."""
    corpus = planning_state.load_corpus(root)
    return next(
        milestone for milestone in corpus.registry.milestones if milestone.id == "M1"
    )


def _scope(planning_retention: types.ModuleType, *paths: str) -> Any:
    """Return a purge scope over exactly ``paths``."""
    return planning_retention.PurgeScope(
        milestone="M1",
        artifacts=tuple(
            planning_retention.DisposableArtifact(path, "research") for path in paths
        ),
    )


def _codes(refusals: Any) -> list[str]:
    """Return the refusal codes a preflight produced."""
    return [refusal.code for refusal in refusals]


# ---------------------------------------------------------------------------
# A35: the end-to-end acceptance with a dependent milestone and a second apply
# ---------------------------------------------------------------------------


def test_a35_acceptance_removes_only_safe_artifacts_and_keeps_the_outcome(
    planning_retention: types.ModuleType,
    planning_state: types.ModuleType,
    planning_write: types.ModuleType,
    tmp_path: Path,
) -> None:
    """One row, one receipts block, the disposable files gone and the outcome kept."""
    root = _repository(tmp_path)
    milestone = _milestone_record(root, planning_state)
    corpus = planning_state.load_corpus(root)
    scope = planning_retention.purge_scope(root, milestone, corpus=corpus)
    expected = set(scope.paths)
    assert expected == {
        PLAN_1,
        RESEARCH,
        DONE_383,
        VALIDATION,
        LANE,
        AUDIT,
        SCRATCH,
    }
    # A report whose text names the milestone and which no record claims is not
    # disposable: the mention is retained, not silently deleted.
    assert MENTION_ONLY not in scope.paths
    pinned = planning_write.state_revision(root, sorted(expected))
    snapshot = {relative: (root / relative).read_bytes() for relative in expected}
    before = {relative: _digest(root / relative) for relative in expected}
    print(f"A35 before: {sorted(before)}")

    report = planning_retention.accept_apply(
        root,
        "M1",
        accepted_by="maintainer",
        revision=pinned,
        apply=True,
        accepted_at=date(2026, 12, 12),
        today=date(2026, 12, 12),
    )
    print("\n".join(report.lines()))

    assert report.applied and report.permitted
    assert not report.dry_run and not report.idempotent
    assert report.row_status == "appended"
    assert report.receipts_status == "appended"
    assert report.satisfied_at == pinned
    assert set(report.deleted) == expected
    assert all(not (root / relative).exists() for relative in expected)
    print(f"A35 after: deleted {sorted(report.deleted)}")

    # The shared artifact, the pinned evidence and the decision record survive.
    assert (root / SHARED).read_text(encoding="utf-8") == "shared evidence\n"
    assert (root / EVIDENCE).read_text(encoding="utf-8") == "proof\n"
    assert (root / DECISION_PATH).is_file()
    assert (root / MENTION_ONLY).is_file()
    # The objective result and its evidence revision are untouched.
    kept = planning_state.load_corpus(root).objective("OBJ-001")
    assert kept is not None and kept.state == "achieved"
    assert kept.result is not None
    assert kept.result.evidence[0].path == EVIDENCE
    assert kept.result.evidence[0].revision == "abc1234"
    # One archive row and one receipts block, both carrying the pinned revision.
    archive = (root / ARCHIVE_PATH).read_text(encoding="utf-8")
    assert archive.count("| `M1` |") == 1
    assert archive.count("milestone: M1") == 1
    receipts = planning_state.load_receipts(root)
    assert receipts.satisfies("383")
    entry = receipts.resolve("383")
    assert entry is not None and entry.satisfied_at == pinned
    assert entry.milestone == "M1"
    # The dependent still resolves through the receipt, not the deleted file.
    assert receipts.satisfies("383")
    # The recorded revision still holds the deleted evidence, byte for byte.
    content = snapshot[RESEARCH].decode("utf-8").replace("\r\n", "\n")
    assert content == "The research record for M1.\n"
    assert report.satisfied_at == pinned


def test_a35_the_second_apply_appends_nothing_and_deletes_nothing(
    planning_retention: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A rerun is a no-op and the archive file is byte-identical."""
    root = _repository(tmp_path)
    first = planning_retention.accept_apply(
        root,
        "M1",
        accepted_by="maintainer",
        revision="pinned-abc",
        apply=True,
        accepted_at=date(2026, 12, 12),
        today=date(2026, 12, 12),
    )
    assert first.applied
    digest = _digest(root / ARCHIVE_PATH)

    second = planning_retention.accept_apply(
        root,
        "M1",
        accepted_by="maintainer",
        revision="pinned-abc",
        apply=True,
        accepted_at=date(2026, 12, 12),
        today=date(2026, 12, 12),
    )
    assert second.idempotent and not second.applied
    assert second.deleted == ()
    assert second.row_status == "already present"
    assert second.receipts_status == "already present"
    assert _digest(root / ARCHIVE_PATH) == digest
    assert (root / ARCHIVE_PATH).read_text(encoding="utf-8").count("| `M1` |") == 1


def test_a35_a_cancelled_prerequisite_never_satisfies_its_dependent(
    planning_retention: types.ModuleType,
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A cancelled outcome blocks the dependent and never appears satisfying."""
    root = _repository(tmp_path, task_383_status="cancelled")
    milestone = _milestone_record(root, planning_state)
    corpus = planning_state.load_corpus(root)
    scope = planning_retention.purge_scope(root, milestone, corpus=corpus)
    refusals = planning_retention.cleanup_preflight(
        root, milestone, scope, corpus=corpus
    )
    dependent = [item for item in refusals if item.code == "cross-milestone-dependent"]
    assert dependent
    assert dependent[0].artifact == DONE_383
    assert "500" in dependent[0].entity
    assert dependent[0].owner == "maintainer"

    report = planning_retention.accept_apply(
        root,
        "M1",
        accepted_by="maintainer",
        revision="pinned-abc",
        apply=True,
        accepted_at=date(2026, 12, 12),
        today=date(2026, 12, 12),
    )
    assert not report.applied
    assert "cross-milestone-dependent" in _codes(report.refusals)
    assert (root / PLAN_1).is_file()
    assert "| `M1` |" not in (root / ARCHIVE_PATH).read_text(encoding="utf-8")

    # A cancelled receipt is recorded but never resolves the dependent.
    _write(
        root,
        ARCHIVE_PATH,
        (root / ARCHIVE_PATH).read_text(encoding="utf-8")
        + "\n```yaml\nmilestone: M9\nsatisfied_at: rev-1\n"
        "tasks:\n  - id: '900'\n    outcome: cancelled\n```\n",
    )
    receipts = planning_state.load_receipts(root)
    assert not receipts.satisfies("900")
    assert receipts.resolve("900") is not None


# ---------------------------------------------------------------------------
# A36: the shared-evidence refusal and the interrupted cleanup
# ---------------------------------------------------------------------------


def test_a36_a_live_plan_citation_retains_the_artifact_and_the_purge_proceeds(
    planning_retention: types.ModuleType,
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """Another live milestone's plan retains the cited artifact; the rest is purged."""
    root = _repository(
        tmp_path,
        m2_plan_body=(
            "# 98 - milestone two\n\nDepends on `.ai/plans/97.md` and "
            "`evidence/shared.txt`.\n"
        ),
    )
    milestone = _milestone_record(root, planning_state)
    corpus = planning_state.load_corpus(root)
    scope = planning_retention.purge_scope(root, milestone, corpus=corpus)

    assert PLAN_1 not in scope.paths
    assert RESEARCH in scope.paths
    kept = {artifact.path: artifact.kind for artifact in scope.retained}
    assert kept[PLAN_1] == planning_retention.LIVE_CONSUMER_RETAINED_CLASS
    assert (
        planning_retention.cleanup_preflight(root, milestone, scope, corpus=corpus)
        == ()
    )

    report = planning_retention.accept_apply(
        root,
        "M1",
        accepted_by="maintainer",
        revision="pinned-abc",
        apply=True,
        accepted_at=date(2026, 12, 12),
        today=date(2026, 12, 12),
    )
    assert report.applied
    assert any(artifact.path == PLAN_1 for artifact in report.kept)
    assert (root / PLAN_1).is_file()
    assert (root / SHARED).is_file()
    assert not (root / RESEARCH).exists()
    assert "| `M1` |" in (root / ARCHIVE_PATH).read_text(encoding="utf-8")


def test_a36_the_preflight_still_refuses_a_forced_shared_plan(
    planning_retention: types.ModuleType,
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A hand-built scope that ignores the live citation is refused as before."""
    root = _repository(
        tmp_path,
        m2_plan_body="# 98 - milestone two\n\nDepends on `.ai/plans/97.md`.\n",
    )
    milestone = _milestone_record(root, planning_state)
    corpus = planning_state.load_corpus(root)
    forced = planning_retention.PurgeScope(
        milestone="M1",
        artifacts=(planning_retention.DisposableArtifact(PLAN_1, "plan"),),
    )

    refusals = planning_retention.cleanup_preflight(
        root, milestone, forced, corpus=corpus
    )
    shared = [item for item in refusals if item.code == "shared-evidence"]
    assert shared
    assert shared[0].artifact == PLAN_1
    assert "M2" in shared[0].entity
    assert shared[0].owner == "maintainer"


def test_a_live_objective_retains_its_citation_and_the_purge_proceeds(
    planning_retention: types.ModuleType,
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """An active objective on another milestone keeps its citation, not the pass."""
    root = _repository(
        tmp_path,
        objectives=[_achieved_objective(), _active_citing_objective(RESEARCH)],
    )
    milestone = _milestone_record(root, planning_state)
    corpus = planning_state.load_corpus(root)
    scope = planning_retention.purge_scope(root, milestone, corpus=corpus)

    assert RESEARCH not in scope.paths
    assert DONE_383 in scope.paths
    kept = {artifact.path: artifact.kind for artifact in scope.retained}
    assert kept[RESEARCH] == planning_retention.LIVE_CONSUMER_RETAINED_CLASS
    assert (
        planning_retention.cleanup_preflight(root, milestone, scope, corpus=corpus)
        == ()
    )

    report = planning_retention.accept_apply(
        root,
        "M1",
        accepted_by="maintainer",
        revision="pinned-abc",
        apply=True,
        accepted_at=date(2026, 12, 12),
        today=date(2026, 12, 12),
    )
    assert report.applied
    assert (root / RESEARCH).is_file()
    assert not (root / DONE_383).exists()


def test_an_open_foreign_task_retains_the_record_and_the_purge_proceeds(
    planning_retention: types.ModuleType,
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A non-terminal foreign task names the record, so it stays while the pass runs."""
    root = _repository(
        tmp_path,
        m2_task_files=[{"path": RESEARCH, "targets": []}],
    )
    milestone = _milestone_record(root, planning_state)
    corpus = planning_state.load_corpus(root)
    scope = planning_retention.purge_scope(root, milestone, corpus=corpus)

    assert RESEARCH not in scope.paths
    assert (
        planning_retention.cleanup_preflight(root, milestone, scope, corpus=corpus)
        == ()
    )

    report = planning_retention.accept_apply(
        root,
        "M1",
        accepted_by="maintainer",
        revision="pinned-abc",
        apply=True,
        accepted_at=date(2026, 12, 12),
        today=date(2026, 12, 12),
    )
    assert report.applied
    assert (root / RESEARCH).is_file()


def test_a_terminal_task_and_an_achieved_objective_retain_nothing(
    planning_retention: types.ModuleType,
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A done task and an achieved objective are no live consumer of their evidence."""
    root = _repository(tmp_path)
    milestone = _milestone_record(root, planning_state)
    corpus = planning_state.load_corpus(root)
    scope = planning_retention.purge_scope(root, milestone, corpus=corpus)

    assert RESEARCH in scope.paths
    assert DONE_383 in scope.paths
    assert (
        planning_retention.cleanup_preflight(root, milestone, scope, corpus=corpus)
        == ()
    )

    report = planning_retention.accept_apply(
        root,
        "M1",
        accepted_by="maintainer",
        revision="pinned-abc",
        apply=True,
        accepted_at=date(2026, 12, 12),
        today=date(2026, 12, 12),
    )
    assert report.applied
    assert not (root / RESEARCH).exists()
    assert not (root / DONE_383).exists()


def test_an_accepted_milestones_plan_retains_nothing(
    planning_retention: types.ModuleType,
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A plan outside the retention window is no live consumer of what it cites."""
    root = _repository(
        tmp_path,
        m2_plan_body="# 98 - milestone two\n\nDepends on `.ai/plans/97.md`.\n",
        m2_status="accepted",
    )
    milestone = _milestone_record(root, planning_state)
    scope = planning_retention.purge_scope(
        root, milestone, corpus=planning_state.load_corpus(root)
    )

    assert PLAN_1 in scope.paths
    assert not any(artifact.path == PLAN_1 for artifact in scope.retained)


def test_an_owned_render_directory_is_deleted_in_full(
    planning_retention: types.ModuleType,
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """Every suffix under a directory named for the milestone leaves together."""
    root = _repository(tmp_path)
    owned = ".ai/tasks/validation/m1-mermaid-render"
    contents = (
        "hierarchy.mmd",
        "hierarchy.svg",
        "extract_blocks.py",
        "verify_svg.py",
        "README.md",
        "__pycache__/extract_blocks.cpython-313.pyc",
    )
    for name in contents:
        _write(root, f"{owned}/{name}", "content\n")
    foreign = ".ai/tasks/validation/m2-mermaid-render/other.mmd"
    _write(root, foreign, "content\n")
    milestone = _milestone_record(root, planning_state)
    corpus = planning_state.load_corpus(root)
    scope = planning_retention.purge_scope(root, milestone, corpus=corpus)

    for name in contents:
        assert f"{owned}/{name}" in scope.paths
    assert foreign not in scope.paths
    assert (
        planning_retention.cleanup_preflight(root, milestone, scope, corpus=corpus)
        == ()
    )

    report = planning_retention.accept_apply(
        root,
        "M1",
        accepted_by="maintainer",
        revision="pinned-abc",
        apply=True,
        accepted_at=date(2026, 12, 12),
        today=date(2026, 12, 12),
    )
    assert report.applied
    for name in contents:
        assert not (root / f"{owned}/{name}").exists()
    assert (root / foreign).is_file()


def test_a36_an_interruption_between_archive_and_deletion_recovers(
    planning_retention: types.ModuleType,
    planning_state: types.ModuleType,
    planning_write: types.ModuleType,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The archive is durable, the deletions resume, and the evidence is retrievable."""
    root = _repository(tmp_path)
    milestone = _milestone_record(root, planning_state)
    scope = planning_retention.purge_scope(
        root, milestone, corpus=planning_state.load_corpus(root)
    )
    pinned = planning_write.state_revision(root, sorted(scope.paths))
    snapshot = {relative: (root / relative).read_bytes() for relative in scope.paths}

    real_delete = planning_retention._delete
    calls = {"count": 0}

    def interrupt(path: Path) -> None:
        calls["count"] += 1
        if calls["count"] == 2:
            raise OSError("simulated process death")
        real_delete(path)

    monkeypatch.setattr(planning_retention, "_delete", interrupt)
    with pytest.raises(planning_write.WriteConflict) as caught:
        planning_retention.accept_apply(
            root,
            "M1",
            accepted_by="maintainer",
            revision=pinned,
            apply=True,
            accepted_at=date(2026, 12, 12),
            today=date(2026, 12, 12),
        )
    assert caught.value.code == "cleanup-interrupted"
    assert "| `M1` |" in (root / ARCHIVE_PATH).read_text(encoding="utf-8")
    manifests = sorted((root / planning_retention.MANIFEST_DIR).glob("*.json"))
    assert len(manifests) == 1
    remaining = [path for path in scope.paths if (root / path).is_file()]
    assert 0 < len(remaining) < len(scope.paths)

    monkeypatch.setattr(planning_retention, "_delete", real_delete)
    recovered = planning_retention.recover_cleanup(root)
    assert recovered == ("M1",)
    assert all(not (root / path).exists() for path in scope.paths)
    assert not (root / planning_retention.MANIFEST_DIR).exists() or not list(
        (root / planning_retention.MANIFEST_DIR).glob("*.json")
    )
    receipts = planning_state.load_receipts(root)
    entry = receipts.resolve("383")
    assert entry is not None and entry.satisfied_at == pinned
    content = snapshot[RESEARCH].decode("utf-8").replace("\r\n", "\n")
    assert content == "The research record for M1.\n"
    # The recovered state is idempotent: a further apply appends nothing.
    again = planning_retention.accept_apply(
        root,
        "M1",
        accepted_by="maintainer",
        revision=pinned,
        apply=True,
        accepted_at=date(2026, 12, 12),
        today=date(2026, 12, 12),
    )
    assert again.idempotent
    assert (root / ARCHIVE_PATH).read_text(encoding="utf-8").count("| `M1` |") == 1


def test_a36_a_changed_artifact_refuses_the_replay_with_both_digests(
    planning_retention: types.ModuleType,
    planning_state: types.ModuleType,
    planning_write: types.ModuleType,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A file edited after the plan was recorded stops the replay and names both."""
    root = _repository(tmp_path)
    real_delete = planning_retention._delete
    calls = {"count": 0}

    def interrupt(path: Path) -> None:
        calls["count"] += 1
        if calls["count"] == 1:
            raise OSError("simulated process death")
        real_delete(path)

    monkeypatch.setattr(planning_retention, "_delete", interrupt)
    with pytest.raises(planning_write.WriteConflict):
        planning_retention.accept_apply(
            root,
            "M1",
            accepted_by="maintainer",
            revision="pinned-abc",
            apply=True,
            accepted_at=date(2026, 12, 12),
            today=date(2026, 12, 12),
        )
    monkeypatch.setattr(planning_retention, "_delete", real_delete)
    manifest = next(iter((root / planning_retention.MANIFEST_DIR).glob("*.json")))
    recorded = yaml.safe_load(manifest.read_text(encoding="utf-8"))
    first = recorded["deletions"][0]
    target = root / first["path"]
    target.write_text("edited by hand\n", encoding="utf-8")
    found = _digest(target)

    with pytest.raises(planning_write.WriteConflict) as caught:
        planning_retention.recover_cleanup(root)
    assert caught.value.code == "cleanup-conflict"
    assert first["digest"] in caught.value.detail
    assert found in caught.value.detail
    assert target.is_file()
    assert manifest.is_file()


# ---------------------------------------------------------------------------
# The preflight classes
# ---------------------------------------------------------------------------


def test_preflight_refuses_shared_evidence(
    planning_retention: types.ModuleType,
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A path another milestone's plan cites is refused with its owner."""
    root = _repository(
        tmp_path,
        m2_plan_body=f"# 98 - milestone two\n\nDepends on `{RESEARCH}`.\n",
    )
    milestone = _milestone_record(root, planning_state)
    refusals = planning_retention.cleanup_preflight(
        root, milestone, _scope(planning_retention, RESEARCH)
    )
    assert "shared-evidence" in _codes(refusals)
    shared = [item for item in refusals if item.code == "shared-evidence"]
    assert shared[0].artifact == RESEARCH
    assert "M2" in shared[0].entity
    assert shared[0].owner == "maintainer"


def test_preflight_refuses_sole_objective_evidence(
    planning_retention: types.ModuleType,
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """The only proof of an achieved criterion is refused, naming the objective."""
    root = _repository(
        tmp_path,
        objective=_achieved_objective(evidence=RESEARCH),
    )
    milestone = _milestone_record(root, planning_state)
    refusals = planning_retention.cleanup_preflight(
        root, milestone, _scope(planning_retention, RESEARCH)
    )
    sole = [item for item in refusals if item.code == "sole-evidence"]
    assert sole
    assert sole[0].artifact == RESEARCH
    assert "OBJ-001" in sole[0].entity
    assert sole[0].owner == "tech-lead"


def test_preflight_refuses_a_live_task_reference(
    planning_retention: types.ModuleType,
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """An open task that reads the artifact blocks its deletion."""
    root = _repository(
        tmp_path,
        m2_task_files=[{"path": RESEARCH, "targets": []}],
    )
    milestone = _milestone_record(root, planning_state)
    refusals = planning_retention.cleanup_preflight(
        root, milestone, _scope(planning_retention, RESEARCH)
    )
    live = [item for item in refusals if item.code == "live-task-reference"]
    assert live
    assert live[0].artifact == RESEARCH
    assert "500" in live[0].entity
    assert live[0].owner == "maintainer"


def test_preflight_refuses_an_open_objective(
    planning_retention: types.ModuleType,
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """An active objective that cites the artifact blocks its deletion."""
    objective = _achieved_objective(state="active")
    objective["sources"] = [{"source": RESEARCH, "section": "## Method"}]
    root = _repository(tmp_path, objective=objective)
    milestone = _milestone_record(root, planning_state)
    refusals = planning_retention.cleanup_preflight(
        root, milestone, _scope(planning_retention, RESEARCH)
    )
    opened = [item for item in refusals if item.code == "open-objective"]
    assert opened
    assert opened[0].artifact == RESEARCH
    assert "OBJ-001" in opened[0].entity
    assert opened[0].owner == "tech-lead"


def test_preflight_refuses_a_cross_milestone_dependent(
    planning_retention: types.ModuleType,
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A dependent that cannot be satisfied by the receipt blocks the deletion."""
    root = _repository(tmp_path, task_383_status="cancelled")
    milestone = _milestone_record(root, planning_state)
    refusals = planning_retention.cleanup_preflight(
        root, milestone, _scope(planning_retention, DONE_383)
    )
    dependent = [item for item in refusals if item.code == "cross-milestone-dependent"]
    assert dependent
    assert dependent[0].artifact == DONE_383
    assert "500" in dependent[0].entity
    assert dependent[0].owner == "maintainer"


def test_preflight_refuses_a_decision_reference(
    planning_retention: types.ModuleType,
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A register row that cites the artifact blocks its deletion."""
    root = _repository(tmp_path, decision_cites=RESEARCH)
    milestone = _milestone_record(root, planning_state)
    refusals = planning_retention.cleanup_preflight(
        root, milestone, _scope(planning_retention, RESEARCH)
    )
    decision = [item for item in refusals if item.code == "decision-reference"]
    assert decision
    assert decision[0].artifact == RESEARCH
    assert "D-1" in decision[0].entity
    assert decision[0].owner == "maintainer"


def test_preflight_refuses_an_only_copy_outside_a_disposable_home(
    planning_retention: types.ModuleType,
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A file that is not a milestone working record may not be deleted."""
    root = _repository(tmp_path)
    milestone = _milestone_record(root, planning_state)
    refusals = planning_retention.cleanup_preflight(
        root, milestone, _scope(planning_retention, SHARED)
    )
    only_copy = [item for item in refusals if item.code == "only-copy"]
    assert only_copy
    assert only_copy[0].artifact == SHARED
    assert only_copy[0].owner == "maintainer"


def test_purge_scope_refuses_a_retained_class_by_construction(
    planning_retention: types.ModuleType,
    planning_state: types.ModuleType,
    planning_write: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A plan that is itself a decision record never enters the deletion set."""
    root = _repository(tmp_path)
    registry = (root / REGISTRY_PATH).read_text(encoding="utf-8")
    registry = registry.replace(f"plan: {PLAN_1}", f"plan: {DECISION_PATH}")
    (root / REGISTRY_PATH).write_text(registry, encoding="utf-8")
    milestone = _milestone_record(root, planning_state)
    with pytest.raises(planning_write.WriteConflict) as caught:
        planning_retention.purge_scope(root, milestone)
    assert caught.value.code == "retained-in-scope"
    assert DECISION_PATH in caught.value.detail


# ---------------------------------------------------------------------------
# RS-1: research enters the scope by ownership, never by citation
# ---------------------------------------------------------------------------


def _m1_scope(
    planning_retention: types.ModuleType,
    planning_state: types.ModuleType,
    root: Path,
) -> Any:
    """Return the M1 purge scope of the repository at ``root``."""
    milestone = _milestone_record(root, planning_state)
    return planning_retention.purge_scope(
        root, milestone, corpus=planning_state.load_corpus(root)
    )


def _apply_m1(planning_retention: types.ModuleType, root: Path) -> Any:
    """Apply the M1 acceptance over the repository at ``root`` and return it."""
    return planning_retention.accept_apply(
        root,
        "M1",
        accepted_by="maintainer",
        revision="pinned-abc",
        apply=True,
        accepted_at=date(2026, 12, 12),
        today=date(2026, 12, 12),
    )


# ---------------------------------------------------------------------------
# REP-1: reports enter the scope by ownership, never by mention (task 431)
# ---------------------------------------------------------------------------

M1_REPORT = ".ai/tasks/validation/acceptance-alpha.md"
M2_REPORT = ".ai/tasks/validation/m2-verification.md"
OWN_CLOSURE_REPORT = ".ai/tasks/validation/closed-on-alpha.md"
FOREIGN_CLOSURE_REPORT = ".ai/tasks/validation/closed-on-beta.md"
SHARED_REPORT = ".ai/tasks/validation/shared-review.md"
NAMED_REPORT = ".ai/tasks/validation/m1-named-report.md"


def _done_evidence_task(
    root: Path,
    identifier: str,
    *,
    milestone: str = "M1",
    files: list[dict[str, Any]] | None = None,
    closure_evidence: list[str] | None = None,
) -> None:
    """Write one done task of ``milestone`` that names its evidence sources."""
    record = _task(
        identifier,
        status="done",
        milestone=milestone,
        closure={
            "state": "done",
            "closed_by": "validator",
            "closed_at": date(2026, 12, 12),
            "revision": "abc1234",
            "evidence": closure_evidence or [],
        },
    )
    if milestone == "M1":
        record["objective"] = "OBJ-001"
    if files is not None:
        record["files"] = files
    _write(
        root,
        f".ai/tasks/done/{identifier}-evidence.yaml",
        yaml.safe_dump(record, sort_keys=False),
    )


def _milestone_scope(
    planning_retention: types.ModuleType,
    planning_state: types.ModuleType,
    root: Path,
    milestone_id: str,
) -> Any:
    """Return the purge scope of ``milestone_id`` over ``root``."""
    corpus = planning_state.load_corpus(root)
    milestone = next(
        item for item in corpus.registry.milestones if item.id == milestone_id
    )
    return planning_retention.purge_scope(root, milestone, corpus=corpus)


def test_the_mutual_reports_each_belong_to_their_own_milestone(
    planning_retention: types.ModuleType,
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """Two reports name each other, yet each scope deletes only its own report."""
    root = _repository(tmp_path)
    _write(
        root,
        M1_REPORT,
        "The acceptance report for M1 reviews the evidence of M2.\n",
    )
    _write(
        root,
        M2_REPORT,
        "The verification report for M2 cites M1 fourteen times.\n",
    )
    # M1's report is claimed by a task's produced deliverable; M2's by its path.
    _done_evidence_task(root, "520", files=[{"path": M1_REPORT, "targets": []}])
    assert (root / M1_REPORT).is_file()
    assert (root / M2_REPORT).is_file()

    m1 = _milestone_scope(planning_retention, planning_state, root, "M1")
    assert M1_REPORT in m1.paths
    assert M2_REPORT not in m1.paths
    m2 = _milestone_scope(planning_retention, planning_state, root, "M2")
    assert M2_REPORT in m2.paths
    assert M1_REPORT not in m2.paths
    assert (
        planning_retention.cleanup_preflight(
            root,
            _milestone_record(root, planning_state),
            m1,
            corpus=planning_state.load_corpus(root),
        )
        == ()
    )

    report = _apply_m1(planning_retention, root)
    assert report.applied and report.permitted
    assert M1_REPORT in report.deleted
    assert not (root / M1_REPORT).exists()
    # The neighbouring report is a decision, not a deletion: it still exists.
    assert (root / M2_REPORT).is_file()


def test_a_report_cited_only_by_the_milestones_own_closure_evidence_is_deleted(
    planning_retention: types.ModuleType,
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A report one of the milestone's own tasks closed on is the milestone's."""
    root = _repository(tmp_path)
    _write(root, OWN_CLOSURE_REPORT, "A delivery report with no milestone word.\n")
    _done_evidence_task(
        root,
        "521",
        closure_evidence=[f"AC1: proven by `{OWN_CLOSURE_REPORT}`"],
    )
    scope = _m1_scope(planning_retention, planning_state, root)
    assert OWN_CLOSURE_REPORT in scope.paths
    report = _apply_m1(planning_retention, root)
    assert report.applied and report.permitted
    assert OWN_CLOSURE_REPORT in report.deleted
    assert not (root / OWN_CLOSURE_REPORT).exists()


def test_a_report_cited_only_by_another_milestones_closure_evidence_is_retained(
    planning_retention: types.ModuleType,
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A report only a foreign task closed on is another owner's evidence."""
    root = _repository(tmp_path)
    _write(root, FOREIGN_CLOSURE_REPORT, "A report M1 commissioned; it names M1.\n")
    _done_evidence_task(
        root,
        "522",
        milestone="M2",
        closure_evidence=[f"AC1: proven by `{FOREIGN_CLOSURE_REPORT}`"],
    )
    scope = _m1_scope(planning_retention, planning_state, root)
    assert FOREIGN_CLOSURE_REPORT not in scope.paths
    assert (root / FOREIGN_CLOSURE_REPORT).is_file()


def test_a_mention_only_report_is_retained(
    planning_retention: types.ModuleType,
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A report whose text names the milestone and which no record claims survives."""
    root = _repository(tmp_path)
    scope = _m1_scope(planning_retention, planning_state, root)
    assert MENTION_ONLY not in scope.paths
    assert (root / MENTION_ONLY).is_file()
    report = _apply_m1(planning_retention, root)
    assert report.applied and report.permitted
    assert MENTION_ONLY not in report.deleted
    assert (root / MENTION_ONLY).is_file()


def test_a_report_two_milestones_claim_is_retained_by_both(
    planning_retention: types.ModuleType,
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A joint report two milestones claim and no path names is retained by each."""
    root = _repository(tmp_path)
    _write(root, SHARED_REPORT, "A joint review of two milestones.\n")
    _done_evidence_task(
        root,
        "523",
        closure_evidence=[f"AC1: proven by `{SHARED_REPORT}`"],
    )
    _done_evidence_task(
        root,
        "524",
        milestone="M2",
        closure_evidence=[f"AC1: proven by `{SHARED_REPORT}`"],
    )
    m1 = _milestone_scope(planning_retention, planning_state, root, "M1")
    assert SHARED_REPORT not in m1.paths
    m2 = _milestone_scope(planning_retention, planning_state, root, "M2")
    assert SHARED_REPORT not in m2.paths
    assert (root / SHARED_REPORT).is_file()


def test_a_report_named_for_a_milestone_is_disposable_only_to_it(
    planning_retention: types.ModuleType,
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A path that names the milestone wins over another milestone's citation."""
    root = _repository(tmp_path)
    _write(root, NAMED_REPORT, "A verification report with no milestone word.\n")
    _done_evidence_task(
        root,
        "525",
        milestone="M2",
        closure_evidence=[f"cites `{NAMED_REPORT}`"],
    )
    m1 = _milestone_scope(planning_retention, planning_state, root, "M1")
    assert NAMED_REPORT in m1.paths
    m2 = _milestone_scope(planning_retention, planning_state, root, "M2")
    assert NAMED_REPORT not in m2.paths

    report = _apply_m1(planning_retention, root)
    assert report.applied and report.permitted
    assert NAMED_REPORT in report.deleted
    assert not (root / NAMED_REPORT).exists()


def test_the_preflight_still_refuses_a_forced_foreign_report(
    planning_retention: types.ModuleType,
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """The construction excludes the report, and the unchanged guard refuses it."""
    root = _repository(tmp_path)
    _write(root, M2_REPORT, "The verification report for M2.\n")
    _write(root, DECISION_PATH, _decision_document(M2_REPORT))
    milestone = _milestone_record(root, planning_state)
    corpus = planning_state.load_corpus(root)
    assert (
        M2_REPORT
        not in planning_retention.purge_scope(root, milestone, corpus=corpus).paths
    )

    forced = _scope(planning_retention, M2_REPORT)
    refusals = planning_retention.cleanup_preflight(
        root, milestone, forced, corpus=corpus
    )
    codes = _codes(refusals)
    assert "shared-evidence" in codes
    assert "decision-reference" in codes
    shared = [item for item in refusals if item.code == "shared-evidence"]
    assert shared[0].artifact == M2_REPORT
    assert "M2" in shared[0].entity
    assert shared[0].owner == "maintainer"
    assert shared[0].line.startswith(f"refuse [shared-evidence] {M2_REPORT}:")
    decision = [item for item in refusals if item.code == "decision-reference"]
    assert decision[0].artifact == M2_REPORT
    assert "D-1" in decision[0].entity
    assert decision[0].owner == "maintainer"


def test_a_second_milestones_plan_keeps_a_research_record_out_of_the_scope(
    planning_retention: types.ModuleType,
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """M1 cites the record, M2's plan cites it too, so it belongs to neither purge."""
    root = _repository(
        tmp_path,
        m2_plan_body=f"# 98 - milestone two\n\nCites `{RESEARCH}`.\n",
    )
    scope = _m1_scope(planning_retention, planning_state, root)
    assert RESEARCH not in scope.paths
    # The exclusion is a decision, not a deletion: the record still exists.
    assert (root / RESEARCH).is_file()
    assert RESEARCH not in _apply_m1(planning_retention, root).deleted
    assert (root / RESEARCH).is_file()


def test_a_second_milestones_task_source_reference_keeps_the_record_out(
    planning_retention: types.ModuleType,
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """An M2 task reads the record as its source, so M1 may not dispose of it."""
    root = _repository(tmp_path)
    _write(
        root,
        ".ai/tasks/todo/502-consumer.yaml",
        yaml.safe_dump(
            _task("502", status="pending", milestone="M2", source_reference=RESEARCH),
            sort_keys=False,
        ),
    )
    scope = _m1_scope(planning_retention, planning_state, root)
    assert RESEARCH not in scope.paths
    assert (root / RESEARCH).is_file()
    assert RESEARCH not in _apply_m1(planning_retention, root).deleted
    assert (root / RESEARCH).is_file()


def test_a_second_milestones_task_files_keeps_the_record_out(
    planning_retention: types.ModuleType,
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """An M2 task names the record under ``files``, so it is that task's evidence."""
    root = _repository(tmp_path, m2_task_files=[{"path": RESEARCH, "targets": []}])
    scope = _m1_scope(planning_retention, planning_state, root)
    assert RESEARCH not in scope.paths
    assert (root / RESEARCH).is_file()
    assert RESEARCH not in _apply_m1(planning_retention, root).deleted
    assert (root / RESEARCH).is_file()


def test_a_decision_record_keeps_the_research_record_out(
    planning_retention: types.ModuleType,
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A register row or an ADR that cites the record rules on text that survives."""
    registered = _repository(tmp_path / "register", decision_cites=RESEARCH)
    scope = _m1_scope(planning_retention, planning_state, registered)
    assert RESEARCH not in scope.paths
    assert (registered / RESEARCH).is_file()

    ruled = _repository(tmp_path / "adr")
    _write(
        ruled,
        "docs/90-adr/adr-099-research-provenance.md",
        _document("adr-099", f"The ruling rests on `{RESEARCH}`."),
    )
    scope = _m1_scope(planning_retention, planning_state, ruled)
    assert RESEARCH not in scope.paths
    assert (ruled / RESEARCH).is_file()


def test_the_milestones_own_research_in_the_mapping_form_is_deleted(
    planning_retention: types.ModuleType,
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A record its own task names under ``files`` is disposable without a citation."""
    root = _repository(
        tmp_path,
        m1_plan_body="# 97 - milestone one\n\nNo research record is cited here.\n",
    )
    scope = _m1_scope(planning_retention, planning_state, root)
    assert RESEARCH in scope.paths
    report = _apply_m1(planning_retention, root)
    assert report.applied and report.permitted
    assert RESEARCH in report.deleted
    assert not (root / RESEARCH).exists()


def test_the_milestones_own_research_in_the_legacy_string_form_is_deleted(
    planning_retention: types.ModuleType,
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A record its own task lists under ``deliverables`` is disposable too."""
    root = _repository(
        tmp_path,
        m1_plan_body="# 97 - milestone one\n\nNo research record is cited here.\n",
    )
    _write(
        root,
        DONE_383,
        yaml.safe_dump(
            _task(
                "383",
                status="done",
                milestone="M1",
                objective="OBJ-001",
                deliverables=[RESEARCH],
            ),
            sort_keys=False,
        ),
    )
    scope = _m1_scope(planning_retention, planning_state, root)
    assert RESEARCH in scope.paths
    report = _apply_m1(planning_retention, root)
    assert report.applied and report.permitted
    assert RESEARCH in report.deleted
    assert not (root / RESEARCH).exists()


def test_a_plan_cited_research_record_nobody_else_claims_is_deleted(
    planning_retention: types.ModuleType,
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A plan citation of an unclaimed record remains a disposal claim."""
    root = _repository(tmp_path)
    _write(
        root,
        DONE_383,
        yaml.safe_dump(
            _task("383", status="done", milestone="M1", objective="OBJ-001"),
            sort_keys=False,
        ),
    )
    scope = _m1_scope(planning_retention, planning_state, root)
    assert RESEARCH in scope.paths
    report = _apply_m1(planning_retention, root)
    assert report.applied and report.permitted
    assert RESEARCH in report.deleted
    assert not (root / RESEARCH).exists()


def test_the_preflight_still_refuses_a_forced_foreign_research_record(
    planning_retention: types.ModuleType,
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """The construction excludes the record, and the unchanged guard still refuses it."""
    root = _repository(
        tmp_path,
        m2_plan_body=f"# 98 - milestone two\n\nCites `{RESEARCH}`.\n",
        decision_cites=RESEARCH,
    )
    milestone = _milestone_record(root, planning_state)
    corpus = planning_state.load_corpus(root)
    assert (
        RESEARCH
        not in planning_retention.purge_scope(root, milestone, corpus=corpus).paths
    )

    forced = _scope(planning_retention, RESEARCH)
    refusals = planning_retention.cleanup_preflight(
        root, milestone, forced, corpus=corpus
    )
    codes = _codes(refusals)
    assert "shared-evidence" in codes
    assert "decision-reference" in codes
    shared = [item for item in refusals if item.code == "shared-evidence"]
    assert shared[0].artifact == RESEARCH
    assert "M2" in shared[0].entity
    assert shared[0].owner == "maintainer"
    decision = [item for item in refusals if item.code == "decision-reference"]
    assert decision[0].artifact == RESEARCH
    assert "D-1" in decision[0].entity
    assert decision[0].owner == "maintainer"


# ---------------------------------------------------------------------------
# The contract: dry run, usage, the never-accepts proof and the CLI
# ---------------------------------------------------------------------------


def test_a_dry_run_is_read_only_by_digest(
    planning_retention: types.ModuleType,
    tmp_path: Path,
) -> None:
    """The diff is printed and every file is byte-identical afterwards."""
    root = _repository(tmp_path)
    watched = [path for path in root.rglob("*") if path.is_file()]
    before = {path: _digest(path) for path in watched}
    report = planning_retention.accept_apply(
        root,
        "M1",
        accepted_by="maintainer",
        revision="pinned-abc",
        apply=False,
        accepted_at=date(2026, 12, 12),
        today=date(2026, 12, 12),
    )
    assert report.dry_run and not report.applied
    assert "| `M1` |" in report.diff
    assert PLAN_1 in report.planned
    after = {path: _digest(path) for path in watched if path.is_file()}
    assert before == after
    assert not (root / ".ai/tmp/planning-writes").exists()
    assert not (root / ".ai/tmp/planning-journal").exists()
    assert not (root / planning_retention.MANIFEST_DIR).exists()


def test_the_apply_requires_an_actor_and_a_pinned_revision(
    planning_retention: types.ModuleType,
    tmp_path: Path,
) -> None:
    """Omitting either input is a usage refusal and never a write."""
    root = _repository(tmp_path)
    with pytest.raises(planning_retention.ApplyUsageError):
        planning_retention.accept_apply(
            root, "M1", accepted_by="", revision="abc", apply=True
        )
    with pytest.raises(planning_retention.ApplyUsageError):
        planning_retention.accept_apply(
            root, "M1", accepted_by="maintainer", revision="   ", apply=True
        )
    assert "| `M1` |" not in (root / ARCHIVE_PATH).read_text(encoding="utf-8")


def test_the_tool_never_accepts_a_milestone(
    planning_retention: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A gate refusal blocks the apply and the registry is never written."""
    objective = _achieved_objective(state="active")
    root = _repository(tmp_path, objective=objective)
    registry_digest = _digest(root / REGISTRY_PATH)
    report = planning_retention.accept_apply(
        root,
        "M1",
        accepted_by="maintainer",
        revision="pinned-abc",
        apply=True,
        accepted_at=date(2026, 12, 12),
        today=date(2026, 12, 12),
    )
    assert not report.applied
    assert report.blockers
    assert "| `M1` |" not in (root / ARCHIVE_PATH).read_text(encoding="utf-8")
    assert (root / PLAN_1).is_file()
    assert _digest(root / REGISTRY_PATH) == registry_digest
    source = Path(planning_retention.__file__).read_text(encoding="utf-8")
    assert REGISTRY_PATH not in source


def test_the_cli_exit_codes(
    roadmap: types.ModuleType,
    tmp_path: Path,
) -> None:
    """Usage is 2, a refusal is 1 and a dry run or an apply is 0."""
    permitted = _repository(tmp_path / "permitted")
    base = ["milestone", "accept-apply", "M1", "--root", str(permitted)]
    assert roadmap.main([*base]) == 2
    assert roadmap.main([*base, "--accepted-by", "maintainer"]) == 2
    assert (
        roadmap.main([*base, "--accepted-by", "maintainer", "--revision", "pinned-abc"])
        == 0
    )
    assert (
        roadmap.main([
            *base,
            "--accepted-by",
            "maintainer",
            "--revision",
            "pinned-abc",
            "--apply",
        ])
        == 0
    )

    refused = _repository(
        tmp_path / "refused", objective=_achieved_objective(state="active")
    )
    assert (
        roadmap.main([
            "milestone",
            "accept-apply",
            "M1",
            "--accepted-by",
            "maintainer",
            "--revision",
            "pinned-abc",
            "--apply",
            "--root",
            str(refused),
        ])
        == 1
    )


# ---------------------------------------------------------------------------
# A37: the execution-batch retention cases
# ---------------------------------------------------------------------------

BATCH_PARENT = ".ai/tasks/done/700-batch.yaml"
BATCH_MEMBERS = (
    ".ai/tasks/done/701-member.yaml",
    ".ai/tasks/done/702-member.yaml",
    ".ai/tasks/done/703-member.yaml",
)


def _batch_parent_record() -> dict[str, Any]:
    """Return one done batch parent whose integrated acceptance is complete."""
    return {
        "id": "700",
        "title": "Batch seven hundred",
        "type": "batch",
        "status": "done",
        "priority": "high",
        "roadmap_milestone": "M1",
        "objective": ["OBJ-001"],
        "acceptance_criteria": ["The integrated outcome is accepted once."],
        "batch_context": {"constraints": ["One implementor at a time."]},
        "executor": "implementor",
        "closure": {
            "state": "done",
            "closed_by": "validator",
            "closed_at": date(2026, 12, 12),
            "revision": "abc1234",
            "evidence": [
                f"AC1: the integrated outcome is proven by `{VALIDATION}`",
            ],
        },
    }


def _member_record(
    identifier: str,
    *,
    milestone: str = "M1",
    status: str = "done",
    replaced_by: str | None = None,
) -> dict[str, Any]:
    """Return one terminal batch member of the seven-hundred batch."""
    record: dict[str, Any] = {
        "id": identifier,
        "title": f"Member {identifier}",
        "type": "implementation",
        "status": status,
        "priority": "high",
        "roadmap_milestone": milestone,
        "objective": ["OBJ-001"],
        "batch_parent": "700",
    }
    if replaced_by is not None:
        record["replaced_by"] = replaced_by
    return record


def _batch_repository(
    tmp_path: Path,
    *,
    objective: dict[str, Any] | None = None,
    member_milestone: str = "M1",
) -> Path:
    """Return a miniature repository holding one accepted execution batch."""
    root = _repository(tmp_path, objective=objective)
    _write(
        root,
        BATCH_PARENT,
        yaml.safe_dump(_batch_parent_record(), sort_keys=False),
    )
    _write(
        root,
        BATCH_MEMBERS[0],
        yaml.safe_dump(
            _member_record("701", milestone=member_milestone),
            sort_keys=False,
        ),
    )
    _write(
        root,
        BATCH_MEMBERS[1],
        yaml.safe_dump(
            _member_record("702", status="superseded", replaced_by="703"),
            sort_keys=False,
        ),
    )
    _write(
        root,
        BATCH_MEMBERS[2],
        yaml.safe_dump(_member_record("703"), sort_keys=False),
    )
    # The dependent of another milestone now waits on a member, not on 383.
    _write(
        root,
        TODO_500,
        yaml.safe_dump(
            _task(
                "500",
                status="pending",
                milestone="M2",
                depends_on=["701"],
                files=[{"path": SHARED, "targets": []}],
            ),
            sort_keys=False,
        ),
    )
    return root


def test_a37_a_batch_purge_records_the_parent_and_every_member(
    planning_retention: types.ModuleType,
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """The whole batch is one deletion unit and every id resolves afterwards."""
    root = _batch_repository(
        tmp_path,
        objective=_achieved_objective(evidence=VALIDATION),
    )
    milestone = _milestone_record(root, planning_state)
    corpus = planning_state.load_corpus(root)
    scope = planning_retention.purge_scope(root, milestone, corpus=corpus)
    expected = set(scope.paths)
    assert {BATCH_PARENT, *BATCH_MEMBERS, VALIDATION} <= expected
    assert (
        planning_retention.cleanup_preflight(root, milestone, scope, corpus=corpus)
        == ()
    )

    report = planning_retention.accept_apply(
        root,
        "M1",
        accepted_by="maintainer",
        revision="pinned-abc",
        apply=True,
        accepted_at=date(2026, 12, 12),
        today=date(2026, 12, 12),
    )
    print("\n".join(report.lines()))
    assert report.applied and report.permitted
    assert expected <= set(report.deleted)

    receipts = planning_state.load_receipts(root)
    print((root / ARCHIVE_PATH).read_text(encoding="utf-8"))
    for identifier in ("700", "701", "703"):
        entry = receipts.resolve(identifier)
        assert entry is not None
        assert entry.satisfied_at == "pinned-abc"
        assert entry.milestone == "M1"
        assert receipts.satisfies(identifier)
    superseded = receipts.resolve("702")
    assert superseded is not None
    assert superseded.outcome == "superseded"
    assert superseded.replaced_by == "703"
    assert not receipts.satisfies("702")
    # The dependent of another milestone resolves through the member's receipt.
    assert receipts.resolve("701") is not None
    # The integrated outcome survives in the objective at the pinned revision.
    kept = planning_state.load_corpus(root).objective("OBJ-001")
    assert kept is not None and kept.result is not None
    assert [(entry.path, entry.revision) for entry in kept.result.evidence] == [
        (VALIDATION, "abc1234")
    ]
    assert not (root / VALIDATION).exists()
    assert all(not (root / path).exists() for path in BATCH_MEMBERS)


def test_a37_the_preflight_refuses_when_the_integrated_evidence_has_no_home(
    planning_retention: types.ModuleType,
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A batch report about to be deleted must already live in the ledger."""
    root = _batch_repository(
        tmp_path,
        objective=_achieved_objective(evidence=SHARED),
    )
    milestone = _milestone_record(root, planning_state)
    corpus = planning_state.load_corpus(root)
    scope = planning_retention.purge_scope(root, milestone, corpus=corpus)
    refusals = planning_retention.cleanup_preflight(
        root, milestone, scope, corpus=corpus
    )
    missing = [item for item in refusals if item.code == "integrated-evidence-missing"]
    assert missing
    assert missing[0].artifact == BATCH_PARENT
    assert "700" in missing[0].entity
    assert missing[0].owner == "tech-lead"
    assert VALIDATION in missing[0].detail

    report = planning_retention.accept_apply(
        root,
        "M1",
        accepted_by="maintainer",
        revision="pinned-abc",
        apply=True,
        accepted_at=date(2026, 12, 12),
        today=date(2026, 12, 12),
    )
    assert not report.applied
    assert "integrated-evidence-missing" in _codes(report.refusals)
    assert all((root / path).is_file() for path in (BATCH_PARENT, *BATCH_MEMBERS))
    assert (root / VALIDATION).is_file()
    assert "| `M1` |" not in (root / ARCHIVE_PATH).read_text(encoding="utf-8")


def test_a37_the_preflight_admits_when_the_objective_proves_the_report(
    planning_retention: types.ModuleType,
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A pinned ledger entry is the report's durable home, so the set is admitted."""
    root = _batch_repository(
        tmp_path,
        objective=_achieved_objective(evidence=VALIDATION),
    )
    milestone = _milestone_record(root, planning_state)
    corpus = planning_state.load_corpus(root)
    scope = planning_retention.purge_scope(root, milestone, corpus=corpus)
    codes = _codes(
        planning_retention.cleanup_preflight(root, milestone, scope, corpus=corpus)
    )
    assert "integrated-evidence-missing" not in codes
    # The report is not sole evidence either: its provenance is in the ledger.
    assert "sole-evidence" not in codes
    assert VALIDATION in scope.paths


def test_a37_an_interruption_recovers_the_whole_batch(
    planning_retention: types.ModuleType,
    planning_state: types.ModuleType,
    planning_write: types.ModuleType,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A parent deleted before its members is completed by the same plan."""
    root = _batch_repository(
        tmp_path,
        objective=_achieved_objective(evidence=VALIDATION),
    )
    milestone = _milestone_record(root, planning_state)
    scope = planning_retention.purge_scope(
        root, milestone, corpus=planning_state.load_corpus(root)
    )
    pinned = planning_write.state_revision(root, sorted(scope.paths))
    order = sorted(scope.paths)
    first_member = order.index(BATCH_MEMBERS[1])

    real_delete = planning_retention._delete
    calls = {"count": 0}

    def interrupt(path: Path) -> None:
        calls["count"] += 1
        if calls["count"] == first_member + 1:
            raise OSError("simulated process death")
        real_delete(path)

    monkeypatch.setattr(planning_retention, "_delete", interrupt)
    with pytest.raises(planning_write.WriteConflict) as caught:
        planning_retention.accept_apply(
            root,
            "M1",
            accepted_by="maintainer",
            revision=pinned,
            apply=True,
            accepted_at=date(2026, 12, 12),
            today=date(2026, 12, 12),
        )
    assert caught.value.code == "cleanup-interrupted"
    # The dangerous partial state: the parent is gone while a member is alive.
    assert not (root / BATCH_PARENT).exists()
    assert any((root / path).is_file() for path in BATCH_MEMBERS)

    monkeypatch.setattr(planning_retention, "_delete", real_delete)
    assert planning_retention.recover_cleanup(root) == ("M1",)
    assert all(not (root / path).exists() for path in BATCH_MEMBERS)
    assert not (root / VALIDATION).exists()
    receipts = planning_state.load_receipts(root)
    assert receipts.satisfies("701") and receipts.satisfies("703")
    again = planning_retention.accept_apply(
        root,
        "M1",
        accepted_by="maintainer",
        revision=pinned,
        apply=True,
        accepted_at=date(2026, 12, 12),
        today=date(2026, 12, 12),
    )
    assert again.idempotent


def test_a37_a_second_batch_apply_appends_nothing(
    planning_retention: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A rerun writes no duplicate row, receipt or deletion."""
    root = _batch_repository(
        tmp_path,
        objective=_achieved_objective(evidence=VALIDATION),
    )
    first = planning_retention.accept_apply(
        root,
        "M1",
        accepted_by="maintainer",
        revision="pinned-abc",
        apply=True,
        accepted_at=date(2026, 12, 12),
        today=date(2026, 12, 12),
    )
    assert first.applied
    digest = _digest(root / ARCHIVE_PATH)
    second = planning_retention.accept_apply(
        root,
        "M1",
        accepted_by="maintainer",
        revision="pinned-abc",
        apply=True,
        accepted_at=date(2026, 12, 12),
        today=date(2026, 12, 12),
    )
    assert second.idempotent and not second.applied
    assert second.deleted == ()
    assert _digest(root / ARCHIVE_PATH) == digest
    archive = (root / ARCHIVE_PATH).read_text(encoding="utf-8")
    assert archive.count("milestone: M1") == 1
    assert archive.count("id: '701'") == 1


def test_a37_a_member_belongs_to_its_parents_deletion_unit(
    planning_retention: types.ModuleType,
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A member whose own milestone field is wrong is still its parent's unit."""
    root = _batch_repository(
        tmp_path,
        objective=_achieved_objective(evidence=VALIDATION),
        member_milestone="M7",
    )
    milestone = _milestone_record(root, planning_state)
    corpus = planning_state.load_corpus(root)
    scope = planning_retention.purge_scope(root, milestone, corpus=corpus)
    assert BATCH_MEMBERS[0] in scope.paths
    assert (
        planning_retention.cleanup_preflight(root, milestone, scope, corpus=corpus)
        == ()
    )
    plan = planning_retention.accept_apply(
        root,
        "M1",
        accepted_by="maintainer",
        revision="pinned-abc",
        apply=False,
        accepted_at=date(2026, 12, 12),
        today=date(2026, 12, 12),
    )
    assert BATCH_MEMBERS[0] in plan.planned
    assert any(item.startswith("701 ") for item in plan.receipts)
    assert (root / BATCH_MEMBERS[0]).is_file()


def test_a37_a_non_batch_purge_is_byte_for_byte_unchanged(
    planning_retention: types.ModuleType,
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A milestone with no batch keeps its exact scope, receipts and verdict."""
    root = _repository(tmp_path)
    milestone = _milestone_record(root, planning_state)
    corpus = planning_state.load_corpus(root)
    scope = planning_retention.purge_scope(root, milestone, corpus=corpus)
    assert scope.paths == (
        ".ai/audit/05-data-pipeline/m1-findings.md",
        ".ai/plans/97.md",
        ".ai/research/r1.md",
        ".ai/tasks/done/383-implementation.yaml",
        ".ai/tasks/validation/m1-report.md",
        ".ai/tmp/m1-scratch/notes.md",
        ".ai/tmp/validate-impl/m1-batch.md",
    )
    tasks = planning_retention._receipt_tasks(corpus, milestone)
    assert [(task.id, task.outcome, task.replaced_by) for task in tasks] == [
        ("383", "done", None)
    ]
    assert planning_retention._receipts_block("M1", "pinned-abc", tasks) == (
        "```yaml\n"
        "milestone: M1\n"
        "satisfied_at: pinned-abc\n"
        "tasks:\n"
        "- id: '383'\n"
        "  outcome: done\n"
        "  replaced_by: null\n"
        "```\n"
    )
    assert [(artifact.path, artifact.kind) for artifact in scope.retained] == [
        (".ai/objectives.yaml", "objective-record"),
        ("docs/00-overview/decision-register.md", "decision-record"),
        ("docs/roadmap/archive/2026.md", "archive-row"),
        (EVIDENCE, "objective-evidence"),
    ]
    assert (
        planning_retention.cleanup_preflight(root, milestone, scope, corpus=corpus)
        == ()
    )


# ---------------------------------------------------------------------------
# AMD-01: the amendment history is retained outcome evidence
# ---------------------------------------------------------------------------


def test_the_amendment_history_survives_an_accept_apply(
    planning_retention: types.ModuleType,
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """The ledger and its amendment outlive cleanup; both texts stay readable."""
    root = _amended_repository(tmp_path, planning_state)
    milestone = _milestone_record(root, planning_state)
    corpus = planning_state.load_corpus(root)
    scope = planning_retention.purge_scope(root, milestone, corpus=corpus)
    kinds = {
        artifact.kind for artifact in scope.retained if artifact.path == OBJECTIVES_PATH
    }
    assert kinds == {"objective-record", "objective-amendment"}
    assert (
        planning_retention.cleanup_preflight(root, milestone, scope, corpus=corpus)
        == ()
    )
    ledger = _digest(root / OBJECTIVES_PATH)

    report = planning_retention.accept_apply(
        root,
        "M1",
        accepted_by="maintainer",
        revision="pinned-abc",
        apply=True,
        accepted_at=date(2026, 12, 12),
        today=date(2026, 12, 12),
    )
    print("\n".join(report.lines()))
    assert report.applied and report.permitted
    assert (OBJECTIVES_PATH, "objective-record") in [
        (artifact.path, artifact.kind) for artifact in report.kept
    ]
    assert (OBJECTIVES_PATH, "objective-amendment") in [
        (artifact.path, artifact.kind) for artifact in report.kept
    ]
    # The ledger is not rewritten, so the history is not a cleanup byproduct.
    assert _digest(root / OBJECTIVES_PATH) == ledger

    kept = planning_state.load_corpus(root).objective("OBJ-001")
    assert kept is not None and len(kept.amendments) == 1
    amendment = kept.amendments[0]
    assert amendment.is_replacement
    assert amendment.state == "approved"
    assert amendment.criterion == "C1"
    text = kept.effective_criterion("C1")
    assert text.admitted == ADMITTED_TEXT
    assert text.effective == AMENDED_TEXT
    assert text.amended
    assert kept.result is not None
    assert kept.result.evidence[0].criterion_fingerprint == text.fingerprint
    # No second store: the effective text is copied into no receipt or report.
    assert _files_containing(root, AMENDED_TEXT) == [OBJECTIVES_PATH]


def test_a_claim_reference_still_resolves_after_cleanup(
    planning_retention: types.ModuleType,
    planning_state: types.ModuleType,
    planning_acceptance: types.ModuleType,
    tmp_path: Path,
) -> None:
    """``C1 · OBJ-001/C1`` resolves through the surviving ledger, not the files."""
    root = _amended_repository(tmp_path, planning_state)
    report = planning_retention.accept_apply(
        root,
        "M1",
        accepted_by="maintainer",
        revision="pinned-abc",
        apply=True,
        accepted_at=date(2026, 12, 12),
        today=date(2026, 12, 12),
    )
    assert report.applied and report.permitted
    corpus = planning_state.load_corpus(root)
    milestone = next(item for item in corpus.registry.milestones if item.id == "M1")
    objective = corpus.objective("OBJ-001")
    assert objective is not None
    claim = milestone.accepts_when[0]
    reference = planning_acceptance.resolve_claim_reference(
        claim,
        "M1",
        1,
        planning_acceptance._criterion_ids((objective,)),
    )
    print(f"claim: {claim}")
    print(f"resolved: {reference.qualified} problem={reference.problem!r}")
    assert reference.problem == ""
    assert reference.target is not None
    effective = reference.target.objective.effective_criterion(
        reference.target.criterion.id
    )
    assert effective.effective == AMENDED_TEXT
    assert effective.admitted == ADMITTED_TEXT


def test_the_preflight_refuses_a_scope_that_deletes_the_amendment_ledger(
    planning_retention: types.ModuleType,
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """The ledger is the only carrier of an amendment, so deleting it is refused."""
    root = _amended_repository(tmp_path, planning_state)
    milestone = _milestone_record(root, planning_state)
    refusals = planning_retention.cleanup_preflight(
        root, milestone, _scope(planning_retention, OBJECTIVES_PATH)
    )
    history = [item for item in refusals if item.code == "amendment-history"]
    assert history
    print(history[0].line)
    assert history[0].artifact == OBJECTIVES_PATH
    assert "OBJ-001" in history[0].entity
    assert history[0].owner == "tech-lead"


def test_the_preflight_refuses_an_unpinned_evidence_source_an_amendment_cites(
    planning_retention: types.ModuleType,
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A replacement's cited source is refused while the objective cannot prove it."""
    root = _amended_repository(
        tmp_path,
        planning_state,
        rationale=f"Proven by `{RESEARCH}` at revision 472886e8.",
    )
    milestone = _milestone_record(root, planning_state)
    refusals = planning_retention.cleanup_preflight(
        root, milestone, _scope(planning_retention, RESEARCH)
    )
    unpinned = [item for item in refusals if item.code == "amendment-evidence-unpinned"]
    assert unpinned
    print(unpinned[0].line)
    assert unpinned[0].artifact == RESEARCH
    assert "OBJ-001" in unpinned[0].entity
    assert "C1" in unpinned[0].entity
    assert unpinned[0].owner == "tech-lead"

    # The same cited path stops being this refusal once the objective pins it.
    pinned = _amended_repository(
        tmp_path / "pinned",
        planning_state,
        rationale=f"Proven by `{RESEARCH}` at revision 472886e8.",
        evidence=RESEARCH,
    )
    pinned_milestone = _milestone_record(pinned, planning_state)
    pinned_refusals = planning_retention.cleanup_preflight(
        pinned, pinned_milestone, _scope(planning_retention, RESEARCH)
    )
    assert "amendment-evidence-unpinned" not in _codes(pinned_refusals)


def test_the_amendment_history_recovers_after_an_interrupted_apply(
    planning_retention: types.ModuleType,
    planning_state: types.ModuleType,
    planning_write: types.ModuleType,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The ledger survives the interruption, the replay resumes, a rerun is a no-op."""
    root = _amended_repository(tmp_path, planning_state)
    milestone = _milestone_record(root, planning_state)
    corpus = planning_state.load_corpus(root)
    scope = planning_retention.purge_scope(root, milestone, corpus=corpus)
    pinned = planning_write.state_revision(root, sorted(scope.paths))

    real_delete = planning_retention._delete
    calls = {"count": 0}

    def interrupt(path: Path) -> None:
        calls["count"] += 1
        if calls["count"] == 2:
            raise OSError("simulated process death")
        real_delete(path)

    monkeypatch.setattr(planning_retention, "_delete", interrupt)
    with pytest.raises(planning_write.WriteConflict) as caught:
        planning_retention.accept_apply(
            root,
            "M1",
            accepted_by="maintainer",
            revision=pinned,
            apply=True,
            accepted_at=date(2026, 12, 12),
            today=date(2026, 12, 12),
        )
    assert caught.value.code == "cleanup-interrupted"
    interrupted = planning_state.load_corpus(root).objective("OBJ-001")
    assert interrupted is not None
    assert interrupted.effective_criterion("C1").effective == AMENDED_TEXT

    monkeypatch.setattr(planning_retention, "_delete", real_delete)
    assert planning_retention.recover_cleanup(root) == ("M1",)
    again = planning_retention.accept_apply(
        root,
        "M1",
        accepted_by="maintainer",
        revision=pinned,
        apply=True,
        accepted_at=date(2026, 12, 12),
        today=date(2026, 12, 12),
    )
    assert again.idempotent and not again.applied
    assert again.deleted == ()
    assert (root / ARCHIVE_PATH).read_text(encoding="utf-8").count("| `M1` |") == 1
    final = planning_state.load_corpus(root).objective("OBJ-001")
    assert final is not None
    assert final.effective_criterion("C1").effective == AMENDED_TEXT
    assert final.amendments == interrupted.amendments


def test_an_objective_without_an_amendment_is_retained_as_before(
    planning_retention: types.ModuleType,
    planning_state: types.ModuleType,
    tmp_path: Path,
) -> None:
    """The negative control: no amendment means no amendment class, batch included."""
    root = _repository(tmp_path)
    milestone = _milestone_record(root, planning_state)
    corpus = planning_state.load_corpus(root)
    scope = planning_retention.purge_scope(root, milestone, corpus=corpus)
    assert [(artifact.path, artifact.kind) for artifact in scope.retained] == [
        (OBJECTIVES_PATH, "objective-record"),
        (DECISION_PATH, "decision-record"),
        (ARCHIVE_PATH, "archive-row"),
        (EVIDENCE, "objective-evidence"),
    ]
    assert (
        planning_retention.cleanup_preflight(root, milestone, scope, corpus=corpus)
        == ()
    )
    ledger = _digest(root / OBJECTIVES_PATH)
    report = planning_retention.accept_apply(
        root,
        "M1",
        accepted_by="maintainer",
        revision="pinned-abc",
        apply=True,
        accepted_at=date(2026, 12, 12),
        today=date(2026, 12, 12),
    )
    assert report.applied and report.permitted
    assert (OBJECTIVES_PATH, "objective-amendment") not in [
        (artifact.path, artifact.kind) for artifact in report.kept
    ]
    kept = planning_state.load_corpus(root).objective("OBJ-001")
    assert kept is not None
    assert kept.amendments == ()
    assert not kept.effective_criterion("C1").amended
    assert kept.effective_criterion("C1").effective == ADMITTED_TEXT
    assert _digest(root / OBJECTIVES_PATH) == ledger

    batch = _batch_repository(
        tmp_path / "batch",
        objective=_achieved_objective(evidence=VALIDATION),
    )
    batch_milestone = _milestone_record(batch, planning_state)
    batch_corpus = planning_state.load_corpus(batch)
    batch_scope = planning_retention.purge_scope(
        batch, batch_milestone, corpus=batch_corpus
    )
    assert "objective-amendment" not in {
        artifact.kind for artifact in batch_scope.retained
    }
    assert (
        planning_retention.cleanup_preflight(
            batch, batch_milestone, batch_scope, corpus=batch_corpus
        )
        == ()
    )
