"""The guarded acceptance apply and the safe retention purge.

Task ``391`` answers *whether* a milestone may close; this module performs the
consequences of a decision an authorised human or validator has already taken:
it appends the archive row and the dependency receipts, preflights the proposed
deletion set, deletes exactly the disposable classes the process document names,
and recovers when the process dies between the archive write and the deletions.
It never decides that a milestone may close and it never writes a milestone
``status``; the transition stays outside this module.

The gate is consumed, not re-implemented
----------------------------------------
:func:`accept_apply` calls :func:`planning_acceptance.milestone_accept_check`
before it does anything else. A milestone the gate refuses is not applied, and
the machine never overrides or recomputes that verdict.

The disposable and retained classes
-----------------------------------
:data:`DISPOSABLE_CLASSES` is the closed set of milestone-private artifacts the
process document deletes at acceptance: the plan, the research the milestone
owns, the ``done/`` records, the validation and lane reports, the audit findings
written only for the milestone, and its scratch. A research record is owned,
never merely cited: one of the milestone's own tasks names it as its evidence
source or as a delivered file - under ``files`` or the legacy ``deliverables`` -
or the milestone's plan cites it and no other owner claims it. A record another
milestone's plan or task, a decision-register row or an ADR names belongs to
that owner, and the plan's citation of it is provenance rather than disposal.
A validation, lane or audit report is owned the same way, by name first: a
report whose own path names the milestone - a file name or a directory segment
carrying the id as a whole token, any case - is the milestone's, and one whose
path names no milestone is owned only when exactly one milestone claims it as
its plan's citation, a task's evidence source or produced deliverable, or the
verification evidence a task closed on. A path that names another milestone is
that milestone's artifact whatever a record says, and a report whose text merely
names the milestone is not a claim: the mention is retained, and an artifact no
live record claims is removed by the orphan rule, not by acceptance.
:data:`RETAINED_CLASSES` is the set the
process document never deletes: the objective ledger, the dependency receipts,
the archive row, decision records and product documentation. An objective's
amendment history is retained by the same exemption: it is appended to the
objective record, so the ledger and the history are one retained outcome and
never a milestone artifact. :func:`purge_scope` asserts the second set is absent
from the first by construction, before any file is touched, and asserts the
ledger that carries an amendment is listed as retained.

Citation is not disposal
------------------------
A citation puts an artifact in the deletion set only while no live record still
reads it. An artifact cited by an active or deferred objective, by a task that is
not terminal, or by the plan of a milestone still inside the retention window is
retained: it is filtered out of the automatic scope and the purge proceeds
without it, while :func:`cleanup_preflight` keeps every refusal as the backstop
for a hand-built set. The citations are never moved to make an artifact
disposable. An owned directory is one artifact: a file below a directory segment
that carries the milestone's token as a whole token is disposable whatever its
suffix, so a render directory leaves with its sources, its renders, its scripts
and its cache rather than in part.

A batch is one deletion unit
----------------------------
An execution batch's parent, every member whose ``batch_parent`` names it and the
validation report the parent's closure cites enter the scope together, so a
member can never outlive its parent. The receipts record the parent and every
member id, so a dependent on a retired member still resolves through the archive.
The preflight refuses the set when that report has no durable home in the
objective record at a pinned revision: the integrated outcome is never deleted
with the batch that produced it.

One write protocol, not two
---------------------------
Every durable write - the archive append and the deletion manifest - goes
through :func:`planning_write.apply_transaction` under the writer lock, so a
crash before commit is replayed to completion. The manifest is the recorded
deletion plan: the archive row and the plan commit atomically, then the plan is
executed and the manifest removed. A rerun therefore sees either "row and plan
present, deletions owed" (resume), "row present, plan gone, nothing left"
(idempotent) or a third state that is refused with both digests named.

Evidence stays retrievable
--------------------------
The archive row and the receipts carry the pre-deletion revision the accepting
actor pinned, and the manifest records every deleted file's digest. The row is
not the deletion commit: deleting the artifacts moves them into git history at
the revision the row names, never out of reach.
"""

from __future__ import annotations

import difflib
import json
import logging
import re
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

import planning_acceptance
import planning_state
import planning_write
import yaml

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Vocabulary
# ---------------------------------------------------------------------------

#: The failure codes this module can report. Each names the input that clears it.
REFUSAL_CODES: Mapping[str, str] = {
    "shared-evidence": (
        "another milestone's plan or task references the artifact; delete that "
        "reference or retain the artifact"
    ),
    "sole-evidence": (
        "the artifact is the only proof of an objective criterion; a durable "
        "outcome is never discarded with the milestone that produced it"
    ),
    "live-task-reference": (
        "an open task names the artifact; close the task or move its reference"
    ),
    "open-objective": (
        "an active or deferred objective cites the artifact; dispose the objective "
        "at a gate first"
    ),
    "decision-reference": (
        "a decision record cites the artifact; the ruling must stand on text that "
        "survives acceptance"
    ),
    "cross-milestone-dependent": (
        "a dependent milestone still needs the prerequisite outcome and the receipt "
        "cannot satisfy it"
    ),
    "integrated-evidence-missing": (
        "the batch parent's integrated acceptance cites a validation report that "
        "the purge would delete, and no objective record already carries it at a "
        "pinned revision; record the evidence first or retain the report"
    ),
    "amendment-history": (
        "the objective ledger is the only carrier of the amendment history the "
        "accepted criterion depends on; the history is retained outcome evidence, "
        "never a milestone artifact, so delete the artifact and keep the ledger"
    ),
    "amendment-evidence-unpinned": (
        "an approved replacement's rationale cites the artifact as its evidence "
        "source and the objective records no such evidence at a pinned revision; "
        "record the evidence at a revision or retain the artifact"
    ),
    "open-task": (
        "the milestone still owns an open task; a milestone is not accepted with "
        "unfinished work"
    ),
    "only-copy": (
        "the artifact is the only copy of a durable fact; git history is the archive "
        "only when the revision is pinned first"
    ),
    "retained-in-scope": (
        "a retained class reached the deletion set; the scope was refused before any "
        "file was touched"
    ),
    "unknown-milestone": "the registry holds no milestone with that id",
    "missing-actor": "an explicit accepting actor is required",
    "missing-revision": "the pinned pre-deletion revision is required",
    "inconsistent-state": (
        "the archive and the deletion plan disagree; resolve the named digests by hand"
    ),
    "cleanup-conflict": (
        "a file changed after the deletion plan was recorded; nothing further is deleted"
    ),
    "cleanup-interrupted": (
        "the deletions stopped part way; the next mutating command resumes them from "
        "the recorded plan"
    ),
}

#: Classes a milestone may dispose of at acceptance, in the process document's order.
DISPOSABLE_CLASSES = (
    "plan",
    "research",
    "done-record",
    "validation-report",
    "lane-report",
    "audit-finding",
    "scratch",
)

#: The one retained exemption the objective row and its amendment history share.
#: The history is appended to the record and has no file of its own, so the two
#: kinds are declared together and consumed by both :data:`RETAINED_CLASSES` and
#: :func:`_retained_inventory`: a reader cannot drop the amendment history from
#: the retained set without also dropping the objective that carries it.
OBJECTIVE_RETAINED_CLASS = "objective-record"
AMENDMENT_RETAINED_CLASS = "objective-amendment"
RETAINED_OUTCOME_CLASSES = (OBJECTIVE_RETAINED_CLASS, AMENDMENT_RETAINED_CLASS)

#: An artifact the automatic scope retains because a live record still cites it.
#: This is not a durable-outcome exemption: the artifact stays only while its
#: consumer lives, and the preflight still refuses it in a hand-built set.
LIVE_CONSUMER_RETAINED_CLASS = "live-consumer"

#: Classes acceptance never deletes, asserted absent from every purge scope.
RETAINED_CLASSES = (
    *RETAINED_OUTCOME_CLASSES,
    "objective-evidence",
    "dependency-receipt",
    "archive-row",
    "decision-record",
    "product-documentation",
    LIVE_CONSUMER_RETAINED_CLASS,
)

#: Where the deletion plan is recorded while it is owed.
MANIFEST_DIR = Path(".ai/tmp/planning-retention")
MANIFEST_VERSION = 1

ARCHIVE_DIR = planning_state.ARCHIVE_DIR
OBJECTIVES_PATH = planning_state.OBJECTIVES_PATH
REGISTRY_PATH = planning_state.REGISTRY_PATH
DECISION_REGISTER = Path("docs/00-overview/decision-register.md")
ADR_DIR = Path("docs/90-adr")
VALIDATION_DIR = Path(".ai/tasks/validation")
LANE_DIR = Path(".ai/tmp/validate-impl")
AUDIT_DIR = Path(".ai/audit")
SCRATCH_DIR = Path(".ai/tmp")

#: The writer's own directories are never scratch, whatever their name says.
_WRITER_DIRS = frozenset({"planning-writes", "planning-journal", "planning-retention"})
#: The homes a disposable artifact may live in. Anything else is a durable fact.
_DISPOSABLE_ROOTS = (
    ".ai/plans/",
    ".ai/research/",
    ".ai/tasks/done/",
    ".ai/tasks/validation/",
    ".ai/tmp/",
    ".ai/audit/",
)

_ACCEPTED_HEADING = "## Accepted"
_ACCEPTED_HEADER = "| ID | Milestone | Accepted | Evidence |"
_ACCEPTED_RULE = "| --- | --- | --- | --- |"
_RECEIPTS_HEADING = "## Dependency receipts"
_YAML_FENCE = re.compile(r"^```ya?ml[ \t]*$")
_FENCE = re.compile(r"^```")
_RESEARCH_REFERENCE = re.compile(r"\.ai/research/[A-Za-z0-9_./-]+\.md")
_VALIDATION_REFERENCE = re.compile(r"\.ai/tasks/validation/[A-Za-z0-9_./-]+")
#: A repository-relative path named in an amendment rationale. The last character
#: is never a dot, so a sentence-ending period stays outside the path.
_PATH_REFERENCE = re.compile(
    r"(?<![A-Za-z0-9_])((?:\.ai|docs|evidence|src|tests)/[A-Za-z0-9_./-]*[A-Za-z0-9_/-])"
)
_TABLE_ID = re.compile(r"^\|\s*`([^`]+)`\s*\|")
_OPEN_STATES = frozenset({"active", "deferred"})
#: Milestone states still inside the retention window: a plan here can still cite
#: an artifact the accepted milestone has stopped needing.
_LIVE_MILESTONE_STATES = frozenset({"planned", "in-progress", "blocked"})
_SATISFYING = planning_state.SATISFYING_OUTCOMES


# ---------------------------------------------------------------------------
# Results
# ---------------------------------------------------------------------------


class ApplyUsageError(Exception):
    """The request is unusable: a required actor or revision is missing."""


@dataclass(frozen=True)
class PreflightRefusal:
    """One artifact the cleanup may not delete, with who needs it and why."""

    code: str
    artifact: str
    entity: str
    owner: str
    detail: str

    @property
    def action(self) -> str:
        """Return what clears this refusal."""
        return REFUSAL_CODES.get(self.code, "remove the reference and reapply")

    @property
    def line(self) -> str:
        """Return the one-line report form, naming artifact, entity and owner."""
        return (
            f"refuse [{self.code}] {self.artifact}: referenced by {self.entity} "
            f"(owner {self.owner}); {self.detail}; next: {self.action}"
        )


@dataclass(frozen=True)
class DisposableArtifact:
    """One file the acceptance pass proposes to delete, with its class."""

    path: str
    kind: str


@dataclass(frozen=True)
class RetainedArtifact:
    """One durable fact the pass keeps, with the class it belongs to."""

    path: str
    kind: str


@dataclass(frozen=True)
class PurgeScope:
    """Exactly what the retention rule authorises deleting, and what it retains."""

    milestone: str
    artifacts: tuple[DisposableArtifact, ...] = ()
    retained: tuple[RetainedArtifact, ...] = ()

    @property
    def paths(self) -> tuple[str, ...]:
        """Return the deletion paths in deterministic order."""
        return tuple(artifact.path for artifact in self.artifacts)


@dataclass(frozen=True)
class ApplyReport:
    """What one acceptance apply did, or would do, and every refusal it found."""

    milestone: str
    title: str
    archive: str
    revision: str
    satisfied_at: str
    accepted_by: str
    dry_run: bool
    applied: bool
    idempotent: bool
    row_status: str
    receipts_status: str
    receipts: tuple[str, ...] = ()
    planned: tuple[str, ...] = ()
    deleted: tuple[str, ...] = ()
    kept: tuple[RetainedArtifact, ...] = ()
    refusals: tuple[PreflightRefusal, ...] = ()
    blockers: tuple[str, ...] = ()
    recovered: tuple[str, ...] = ()
    diff: str = ""
    transaction: str = ""

    @property
    def permitted(self) -> bool:
        """Return whether nothing blocks the apply."""
        return not self.blockers and not self.refusals

    def lines(self) -> list[str]:
        """Return the report as copyable lines, including the inventory."""
        lines = [
            f"milestone: {self.milestone} - {self.title}",
            f"accepted by: {self.accepted_by} at {self.revision}",
            f"archive: {self.archive}",
            f"archive row: {self.row_status}",
            f"receipts: {self.receipts_status}"
            + (f" ({', '.join(self.receipts)})" if self.receipts else ""),
            f"satisfied_at: {self.satisfied_at}",
        ]
        if self.recovered:
            lines.append(f"recovered: {', '.join(self.recovered)}")
        for line in self.blockers:
            lines.append(f"blocker: {line}")
        for refusal in self.refusals:
            lines.append(refusal.line)
        if self.planned:
            lines.append(f"delete ({len(self.planned)}):")
            lines.extend(f"  - {path}" for path in self.planned)
        if self.deleted:
            lines.append(f"deleted ({len(self.deleted)}):")
            lines.extend(f"  - {path}" for path in self.deleted)
        if self.kept:
            lines.append(f"keep ({len(self.kept)}):")
            lines.extend(
                f"  - {artifact.path} [{artifact.kind}]" for artifact in self.kept
            )
        return lines


# ---------------------------------------------------------------------------
# The archive append
# ---------------------------------------------------------------------------


def append_archive_row(
    text: str,
    *,
    milestone_id: str,
    title: str,
    accepted_at: date,
    revision: str,
) -> tuple[str, bool]:
    """Append one acceptance row, returning the text and whether it was added.

    The row is idempotent by milestone id: a row already present is left byte for
    byte untouched and ``False`` is returned. The revision is the pre-deletion
    one the accepting actor pinned, never the deletion commit.
    """
    pattern = re.compile(rf"^\|\s*`{re.escape(milestone_id)}`\s*\|", re.MULTILINE)
    if pattern.search(text):
        return text, False
    row = f"| `{milestone_id}` | {title} | accepted {accepted_at.isoformat()} | `{revision}` |"
    lines = text.splitlines()
    start = _heading_index(lines, _ACCEPTED_HEADING)
    if start is None:
        prefix = text if text.endswith("\n") or not text else f"{text}\n"
        block = f"\n{_ACCEPTED_HEADING}\n\n{_ACCEPTED_HEADER}\n{_ACCEPTED_RULE}\n{row}\n"
        return f"{prefix}{block}", True
    last = start
    for index in range(start + 1, len(lines)):
        if lines[index].startswith("|"):
            last = index
    insert_at = last + 1
    if last == start:
        lines[start + 1:start + 1] = ["", _ACCEPTED_HEADER, _ACCEPTED_RULE]
        insert_at = start + 4
    lines.insert(insert_at, row)
    return "\n".join(lines) + "\n", True


def append_receipts(
    text: str,
    *,
    milestone_id: str,
    satisfied_at: str,
    tasks: Sequence[planning_state.ReceiptTask],
) -> tuple[str, bool]:
    """Append one dependency receipts block, returning the text and whether added.

    The block is validated against :class:`planning_state.ReceiptBlock` before it
    is returned, so what this writer records is exactly what task ``395``'s
    reader can parse. A block for the milestone already present is not repeated.
    """
    if _has_receipt_block(text, milestone_id):
        return text, False
    block = _receipts_block(milestone_id, satisfied_at, tasks)
    if _heading_index(text.splitlines(), _RECEIPTS_HEADING) is None:
        prefix = text if text.endswith("\n") or not text else f"{text}\n"
        chunk = f"\n{_RECEIPTS_HEADING}\n\n{block}"
        return f"{prefix}{chunk}", True
    prefix = text if text.endswith("\n") or not text else f"{text}\n"
    return f"{prefix}\n{block}", True


def _receipts_block(
    milestone_id: str,
    satisfied_at: str,
    tasks: Sequence[planning_state.ReceiptTask],
) -> str:
    """Return one fenced YAML receipts block, validated before it is returned."""
    document: dict[str, Any] = {
        "milestone": milestone_id,
        "satisfied_at": satisfied_at,
        "tasks": [
            {
                "id": task.id,
                "outcome": task.outcome,
                "replaced_by": task.replaced_by,
            }
            for task in tasks
        ],
    }
    body = yaml.safe_dump(document, sort_keys=False, default_flow_style=False)
    block = f"```yaml\n{body}```\n"
    planning_state.ReceiptBlock.model_validate(yaml.safe_load(body))
    return block


def _has_receipt_block(text: str, milestone_id: str) -> bool:
    """Return whether ``text`` already holds a receipts block for the milestone."""
    for content in _fenced_yaml(text):
        try:
            document = yaml.safe_load(content)
        except yaml.YAMLError:
            continue
        if isinstance(document, Mapping) and str(document.get("milestone")) == milestone_id:
            return True
    return False


def _fenced_yaml(text: str) -> Iterator[str]:
    """Yield the content of every YAML fence in ``text``."""
    lines = text.splitlines()
    index = 0
    while index < len(lines):
        if not _YAML_FENCE.match(lines[index].strip()):
            index += 1
            continue
        start = index + 1
        stop = start
        while stop < len(lines) and not _FENCE.match(lines[stop].strip()):
            stop += 1
        yield "\n".join(lines[start:stop])
        index = stop + 1


def _heading_index(lines: Sequence[str], heading: str) -> int | None:
    """Return the index of a heading line, or ``None`` when it is absent."""
    for index, line in enumerate(lines):
        if line.strip() == heading:
            return index
    return None


# ---------------------------------------------------------------------------
# The purge scope
# ---------------------------------------------------------------------------


def purge_scope(
    root: Path,
    milestone: planning_state.MilestoneRecord,
    *,
    corpus: planning_state.Corpus | None = None,
) -> PurgeScope:
    """Return the disposable artifacts of ``milestone`` and the retained inventory.

    Only :data:`DISPOSABLE_CLASSES` enter the scope, and the retained roots are
    asserted absent from it before the result is returned. A milestone whose
    declared plan is itself a retained record is refused, which is the
    construction-time proof that the purge can never select one.

    An execution batch is one deletion unit: the parent, every member whose
    ``batch_parent`` names it, and the reports they cite enter the scope
    together, so a member can never outlive its parent. Membership is read from
    the records, never from a stored list.

    A path a live record still cites is filtered out once, after every artifact
    class is collected, and listed as kept. The preflight is unchanged: it still
    refuses such a path in a hand-built set.
    """
    loaded = corpus or planning_state.load_corpus(root)
    artifacts: dict[str, str] = {}
    _add_plan(root, milestone, artifacts)
    _add_research(root, milestone, loaded, artifacts)
    _add_done_records(loaded, milestone, artifacts)
    _add_mentioned(root, VALIDATION_DIR, milestone, "validation-report", loaded, artifacts)
    _add_mentioned(root, LANE_DIR, milestone, "lane-report", loaded, artifacts)
    _add_mentioned(root, AUDIT_DIR, milestone, "audit-finding", loaded, artifacts)
    _add_scratch(root, milestone.id, artifacts)
    live = {
        path for path in artifacts if _live_citation(root, path, loaded, milestone)
    }
    retained = list(_retained_inventory(root, milestone, loaded))
    retained.extend(
        RetainedArtifact(path=path, kind=LIVE_CONSUMER_RETAINED_CLASS)
        for path in sorted(live)
    )
    scope = PurgeScope(
        milestone=milestone.id,
        artifacts=tuple(
            DisposableArtifact(path=path, kind=kind)
            for path, kind in sorted(artifacts.items())
            if path not in live
        ),
        retained=tuple(sorted(retained, key=lambda item: (item.path, item.kind))),
    )
    _assert_retained_absent(scope)
    _assert_classified(scope)
    _assert_amendments_retained(scope, loaded, milestone.id)
    return scope


def _live_citation(
    root: Path,
    path: str,
    corpus: planning_state.Corpus,
    milestone: planning_state.MilestoneRecord,
) -> tuple[str, ...]:
    """Return every live record that still cites ``path``, or nothing.

    A citation is not a disposal. Three readers keep an artifact alive: an
    objective that is active or deferred and names the path through a source, a
    section or a criterion; a task that is not terminal and names it through
    ``source_reference``, ``files`` or ``deliverables``; and the plan of another
    milestone that is still inside the retention window. The milestone being
    accepted is never a consumer of its own plan citation, and its own objectives
    must already be achieved for the gate to permit the pass. The reading reuses
    :func:`_objective_cites` and :func:`_file_targets`, the predicates the
    preflight already applies, so construction and backstop cannot disagree.
    """
    consumers: list[str] = []
    if corpus.objectives is not None:
        for objective in corpus.objectives.objectives:
            if objective.state in _OPEN_STATES and _objective_cites(objective, path):
                consumers.append(f"{objective.id} ({objective.state})")
    for task in corpus.tasks:
        if task.is_terminal:
            continue
        if task.source_reference == path or _file_targets(task, path):
            consumers.append(f"task {task.id}")
    registry = corpus.registry
    if registry is not None:
        for other in registry.milestones:
            if other.id == milestone.id or other.status not in _LIVE_MILESTONE_STATES:
                continue
            plan = other.plan
            if not plan or not (root / plan).is_file():
                continue
            if path in (root / plan).read_text(encoding="utf-8"):
                consumers.append(f"the plan of {other.id}")
    return tuple(consumers)


def _assert_classified(scope: PurgeScope) -> None:
    """Assert every artifact and retained fact carries a declared class."""
    for artifact in scope.artifacts:
        if artifact.kind not in DISPOSABLE_CLASSES:
            raise planning_write.WriteConflict(
                "retained-in-scope",
                f"{artifact.path} claims undisposable class {artifact.kind!r}",
            )
    for fact in scope.retained:
        if fact.kind not in RETAINED_CLASSES:
            raise planning_write.WriteConflict(
                "retained-in-scope",
                f"{fact.path} claims undeclared retained class {fact.kind!r}",
            )


def _assert_amendments_retained(
    scope: PurgeScope,
    corpus: planning_state.Corpus,
    milestone_id: str,
) -> None:
    """Assert the ledger that carries an amendment is listed as retained.

    The amendment history is not a file of its own: it is appended to the
    objective row in ``.ai/objectives.yaml``. The class pair exists so the
    history and the record cannot be separated, and this assertion makes the
    coupling executable: a milestone whose objective carries an amendment and
    whose scope does not list the ledger under :data:`AMENDMENT_RETAINED_CLASS`
    is refused before anything is deleted.
    """
    amended = [
        objective
        for objective in _milestone_objectives(corpus, milestone_id)
        if objective.amendments
    ]
    if not amended:
        return
    ledger = OBJECTIVES_PATH.as_posix()
    kinds = {
        artifact.kind for artifact in scope.retained if artifact.path == ledger
    }
    if AMENDMENT_RETAINED_CLASS in kinds:
        return
    raise planning_write.WriteConflict(
        "retained-in-scope",
        f"{ledger} carries the amendments of "
        f"{', '.join(objective.id for objective in amended)} but is not retained "
        f"as {AMENDMENT_RETAINED_CLASS!r}; an objective's amendment history is "
        "retained outcome evidence, never a milestone artifact",
    )


def _add_plan(
    root: Path,
    milestone: planning_state.MilestoneRecord,
    artifacts: dict[str, str],
) -> None:
    """Add the milestone's declared plan, when it exists."""
    if milestone.plan and (root / milestone.plan).is_file():
        artifacts[milestone.plan] = "plan"


def _add_research(
    root: Path,
    milestone: planning_state.MilestoneRecord,
    corpus: planning_state.Corpus,
    artifacts: dict[str, str],
) -> None:
    """Add the research records the milestone owns, not every one it cites.

    A record is disposable when one of the milestone's own task records names it
    as its source or as a delivered file - the mapping form under ``files`` or
    the legacy string form under ``deliverables`` - or when the milestone's plan
    cites it. Either way, another owner's claim keeps it out of the deletion set:
    a second milestone's plan or task, a decision-register row or an ADR names
    it, and the milestone's own citation is then provenance, never a disposal.
    The claim test is :func:`_foreign_claims`, the same one the preflight applies
    as the backstop, so the construction and the guard cannot disagree.
    """
    members = _batch_members(corpus, milestone.id)
    others = _foreign_tasks(corpus, milestone.id)
    owners = _milestone_owners(corpus)
    cited: set[str] = set()
    for task in corpus.tasks:
        if task.roadmap_milestone != milestone.id and task.id not in members:
            continue
        reference = (task.source_reference or "").strip()
        if reference.startswith(".ai/research/"):
            cited.add(reference)
        cited.update(
            path for path in _named_paths(task) if path.startswith(".ai/research/")
        )
    if milestone.plan and (root / milestone.plan).is_file():
        cited.update(
            _RESEARCH_REFERENCE.findall(
                (root / milestone.plan).read_text(encoding="utf-8")
            )
        )
    for relative in sorted(cited):
        if not (root / relative).is_file():
            continue
        if _foreign_claims(root, relative, corpus, milestone.id, others, owners):
            continue
        artifacts[relative] = "research"


def _batch_members(
    corpus: planning_state.Corpus,
    milestone_id: str,
) -> dict[str, planning_state.TaskRecord]:
    """Return the members of every batch parent ``milestone_id`` owns, by id.

    Membership is the one join into a parent and is derived from ``batch_parent``
    alone. A member belongs to the parent's milestone for retention purposes even
    when its own ``roadmap_milestone`` is absent or wrong, because the parent and
    its members are one deletion unit: the schema reports the mismatch, and the
    purge must not delete the parent while leaving the member behind.
    """
    parents = {
        task.id
        for task in corpus.tasks
        if task.roadmap_milestone == milestone_id
        and (task.type or "").strip().lower() == planning_state.BATCH_TYPE
    }
    if not parents:
        return {}
    return {
        task.id: task
        for task in corpus.tasks
        if task.batch_parent in parents and task.id not in parents
    }


def _foreign_tasks(
    corpus: planning_state.Corpus,
    milestone_id: str,
) -> tuple[planning_state.TaskRecord, ...]:
    """Return every task outside one milestone's deletion unit.

    A member of the milestone's own batch is part of the unit, whatever its own
    ``roadmap_milestone`` says, so it is never an "other" record its own parent's
    artifacts are judged against.
    """
    members = _batch_members(corpus, milestone_id)
    return tuple(
        task
        for task in corpus.tasks
        if task.roadmap_milestone != milestone_id and task.id not in members
    )


def _add_done_records(
    corpus: planning_state.Corpus,
    milestone: planning_state.MilestoneRecord,
    artifacts: dict[str, str],
) -> None:
    """Add the milestone's task records from the finished queue, members included."""
    members = _batch_members(corpus, milestone.id)
    for task in corpus.tasks:
        if task.roadmap_milestone != milestone.id and task.id not in members:
            continue
        if task.source_path.startswith(".ai/tasks/done/"):
            artifacts[task.source_path] = "done-record"


def _add_mentioned(
    root: Path,
    directory: Path,
    milestone: planning_state.MilestoneRecord,
    kind: str,
    corpus: planning_state.Corpus,
    artifacts: dict[str, str],
) -> None:
    """Add the report documents the milestone owns, not every one that names it.

    A report under ``directory`` enters the deletion set only when the milestone
    can claim it without taking it from someone else. A report whose own path
    names the milestone - a file name or a directory segment carrying the id as a
    whole token, any case - is the milestone's. A report whose path names no
    milestone is owned only when exactly one milestone claims it through its
    plan's citation, a task's evidence source, a produced deliverable or the
    verification evidence a task closed on, and another owner never claims it. A
    report whose text merely names the milestone is retained: a mention is not a
    claim, and the orphan rule, not the acceptance pass, removes an artifact no
    live record claims. The claim test is :func:`_foreign_claims`, the same one
    the preflight applies as the backstop, so construction and guard cannot
    disagree.

    A file below a directory segment that names the milestone is admitted
    whatever its suffix, because an owned directory is one artifact: its sources,
    renders, scripts and cache leave together instead of leaving a residue. The
    ownership test still requires that no other milestone's token names the path,
    so another owner's directory is never taken.
    """
    base = root / directory
    if not base.is_dir():
        return
    others = _foreign_tasks(corpus, milestone.id)
    owners = _milestone_owners(corpus)
    for path in sorted(base.rglob("*")):
        if not path.is_file():
            continue
        relative = path.relative_to(root).as_posix()
        if (
            not _under_owned_directory(relative, milestone.id)
            and path.suffix.lower() not in {".md", ".txt", ".yaml"}
        ):
            continue
        if not _report_claimed_by_own(root, relative, milestone, corpus):
            continue
        if _foreign_claims(root, relative, corpus, milestone.id, others, owners):
            continue
        artifacts[relative] = kind


def _under_owned_directory(relative: str, milestone_id: str) -> bool:
    """Return whether a directory segment of ``relative`` names the milestone."""
    return any(
        _names_milestone(segment, milestone_id)
        for segment in relative.split("/")[:-1]
    )


def _report_claimed_by_own(
    root: Path,
    path: str,
    milestone: planning_state.MilestoneRecord,
    corpus: planning_state.Corpus,
) -> bool:
    """Return whether the milestone owns a report by its path name or by a record.

    A path that names another milestone is that milestone's artifact and no
    citation transfers it, so own-name ownership requires the path to name this
    milestone and no other. A path that names no milestone stands or falls on the
    milestone's own records: a plan citation, a task's evidence source, a
    produced deliverable or the verification evidence a task closed on.
    """
    named = _path_named_milestones(path, corpus)
    if named:
        return named == frozenset({milestone.id})
    return _claimed_by_own_records(root, path, milestone, corpus)


def _claimed_by_own_records(
    root: Path,
    path: str,
    milestone: planning_state.MilestoneRecord,
    corpus: planning_state.Corpus,
) -> bool:
    """Return whether one of the milestone's own records claims ``path``."""
    members = _batch_members(corpus, milestone.id)
    for task in corpus.tasks:
        if task.roadmap_milestone != milestone.id and task.id not in members:
            continue
        if task.source_reference == path or _file_targets(task, path):
            return True
        if _closure_cites(task, path):
            return True
    if milestone.plan and (root / milestone.plan).is_file():
        return path in (root / milestone.plan).read_text(encoding="utf-8")
    return False


def _closure_cites(task: planning_state.TaskRecord, path: str) -> bool:
    """Return whether a task's closure evidence names ``path``."""
    if task.closure is None:
        return False
    return any(path in str(entry) for entry in task.closure.evidence)


def _names_milestone(path: str, milestone_id: str) -> bool:
    """Return whether ``path`` carries ``milestone_id`` as a whole token, any case."""
    return (
        re.search(
            rf"(?<![A-Za-z0-9]){re.escape(milestone_id)}(?![A-Za-z0-9])",
            path,
            re.IGNORECASE,
        )
        is not None
    )


def _path_named_milestones(
    path: str,
    corpus: planning_state.Corpus,
) -> frozenset[str]:
    """Return every registry milestone whose id ``path`` names as a whole token."""
    registry = corpus.registry
    if registry is None:
        return frozenset()
    return frozenset(
        milestone.id
        for milestone in registry.milestones
        if _names_milestone(path, milestone.id)
    )


def _is_report_path(path: str) -> bool:
    """Return whether ``path`` lives in one of the three scanned report trees."""
    roots = (VALIDATION_DIR, LANE_DIR, AUDIT_DIR)
    return path.startswith(tuple(f"{root.as_posix()}/" for root in roots))


def _add_scratch(
    root: Path,
    milestone_id: str,
    artifacts: dict[str, str],
) -> None:
    """Add the milestone's scratch: top-level ``.ai/tmp`` entries that name it."""
    base = root / SCRATCH_DIR
    if not base.is_dir():
        return
    token = milestone_id.lower()
    for entry in sorted(base.iterdir()):
        if entry.name in _WRITER_DIRS:
            continue
        if token not in entry.name.lower():
            continue
        if entry.is_file():
            artifacts[entry.relative_to(root).as_posix()] = "scratch"
            continue
        for path in sorted(entry.rglob("*")):
            if path.is_file():
                artifacts[path.relative_to(root).as_posix()] = "scratch"


def _retained_inventory(
    root: Path,
    milestone: planning_state.MilestoneRecord,
    corpus: planning_state.Corpus,
) -> tuple[RetainedArtifact, ...]:
    """Return the durable facts the pass keeps, for the printed inventory.

    A batch validation report the ledger proves at a pinned revision is not kept
    as a file: the objective record keeps its path and revision, so it is not
    listed as a retained artifact of the filesystem.
    """
    kept: list[RetainedArtifact] = []
    durable = _pinned_integrated_evidence(corpus, milestone)
    if (root / OBJECTIVES_PATH).is_file():
        kept.append(
            RetainedArtifact(OBJECTIVES_PATH.as_posix(), OBJECTIVE_RETAINED_CLASS)
        )
        if any(
            objective.amendments
            for objective in _milestone_objectives(corpus, milestone.id)
        ):
            kept.append(
                RetainedArtifact(
                    OBJECTIVES_PATH.as_posix(), AMENDMENT_RETAINED_CLASS
                )
            )
    archive = root / ARCHIVE_DIR
    if archive.is_dir():
        for path in sorted(archive.glob("*.md")):
            kept.append(
                RetainedArtifact(path.relative_to(root).as_posix(), "archive-row")
            )
    if (root / DECISION_REGISTER).is_file():
        kept.append(RetainedArtifact(DECISION_REGISTER.as_posix(), "decision-record"))
    adr = root / ADR_DIR
    if adr.is_dir():
        for path in sorted(adr.glob("*.md")):
            kept.append(
                RetainedArtifact(path.relative_to(root).as_posix(), "decision-record")
            )
    for objective in _milestone_objectives(corpus, milestone.id):
        if objective.result is None:
            continue
        for entry in objective.result.evidence:
            if not entry.path or entry.path in durable:
                continue
            if (root / entry.path).is_file():
                kept.append(RetainedArtifact(entry.path, "objective-evidence"))
    unique = {(artifact.path, artifact.kind): artifact for artifact in kept}
    return tuple(unique[key] for key in sorted(unique))


def _assert_retained_absent(scope: PurgeScope) -> None:
    """Refuse a scope that selected a retained class, before anything is deleted."""
    exact = {
        OBJECTIVES_PATH.as_posix(),
        REGISTRY_PATH.as_posix(),
        DECISION_REGISTER.as_posix(),
    }
    prefixes = (
        f"{ARCHIVE_DIR.as_posix()}/",
        f"{ADR_DIR.as_posix()}/",
        "docs/",
        ".ai/tasks/todo/",
    )
    for artifact in scope.artifacts:
        if artifact.path in exact or artifact.path.startswith(prefixes):
            raise planning_write.WriteConflict(
                "retained-in-scope",
                f"{artifact.path} belongs to a retained class ({artifact.kind}) and "
                "never enters the acceptance deletion set",
            )


# ---------------------------------------------------------------------------
# The cleanup preflight
# ---------------------------------------------------------------------------


def cleanup_preflight(
    root: Path,
    milestone: planning_state.MilestoneRecord,
    scope: PurgeScope,
    *,
    corpus: planning_state.Corpus | None = None,
) -> tuple[PreflightRefusal, ...]:
    """Return one refusal per artifact that must not be deleted, or nothing.

    Every refusal names the artifact, the referencing entity and that entity's
    owner; a bare "unsafe" is never returned. A path not in the scope is never
    inspected: the preflight judges exactly the deletion set it is given. A batch
    member is part of its parent's milestone, so it is never an "other" record
    that its own parent's artifacts are judged against.
    """
    loaded = corpus or planning_state.load_corpus(root)
    refusals: list[PreflightRefusal] = []
    others = _foreign_tasks(loaded, milestone.id)
    owners = _milestone_owners(loaded)
    scope_paths = frozenset(scope.paths)
    durable = _pinned_integrated_evidence(loaded, milestone)
    for artifact in scope.artifacts:
        claims = _foreign_claims(
            root, artifact.path, loaded, milestone.id, others, owners
        )
        refusals.extend(_claim_refusals(artifact, claims, "shared-evidence"))
        refusals.extend(_live_refusals(artifact, others, owners))
        refusals.extend(_claim_refusals(artifact, claims, "decision-reference"))
        refusals.extend(
            _objective_refusals(
                artifact,
                loaded,
                durable,
                accepted_milestone=milestone.id,
            )
        )
        refusals.extend(_dependent_refusals(root, artifact, loaded, milestone))
        refusals.extend(
            _integrated_evidence_refusals(artifact, loaded, milestone, scope_paths)
        )
        refusals.extend(_only_copy_refusals(artifact))
    return tuple(refusals)


def _only_copy_refusals(artifact: DisposableArtifact) -> list[PreflightRefusal]:
    """Refuse a file that does not live in one of the disposable homes."""
    if artifact.path.startswith(_DISPOSABLE_ROOTS):
        return []
    return [
        PreflightRefusal(
            "only-copy",
            artifact.path,
            "the deletion set",
            "maintainer",
            "the artifact is not a milestone working record and may hold the only "
            "copy of a durable fact",
        )
    ]


@dataclass(frozen=True)
class _Claim:
    """One owner other than the accepted milestone that names a path."""

    code: str
    entity: str
    owner: str
    detail: str


def _foreign_claims(
    root: Path,
    path: str,
    corpus: planning_state.Corpus,
    accepted_milestone: str,
    others: Sequence[planning_state.TaskRecord],
    owners: Mapping[str, str],
) -> tuple[_Claim, ...]:
    """Return every other owner that names ``path``, in citation order.

    One reading answers the two questions this module asks of an artifact: the
    construction asks whether a report or a research record may enter the
    deletion set, and the preflight asks whether a path already in it must be
    refused. A report's own path naming a milestone is the strongest claim: it
    outranks any citation, so a path named for another milestone is that
    milestone's artifact whatever a record says. A citation-based claim - another
    milestone's plan, a task's evidence source, a produced deliverable or the
    verification evidence a task closed on - retains a path only while its own
    path names no milestone, because a citation never transfers a named
    artifact. A record both this reading and the accepted milestone's own records
    name is shared evidence: the milestone's citation is provenance, never a
    disposal claim.
    """
    claims: list[_Claim] = []
    registry = corpus.registry
    milestones = registry.milestones if registry is not None else ()
    # A path names an artifact only for the report trees: a validation, lane or
    # audit report named for a milestone is that milestone's, while a done record
    # or plan whose file name happens to carry an id is still the milestone's own
    # record and no other milestone's name on it transfers anything.
    named = (
        _path_named_milestones(path, corpus) if _is_report_path(path) else frozenset()
    )
    for other in milestones:
        if other.id == accepted_milestone or other.id not in named:
            continue
        claims.append(
            _Claim(
                "shared-evidence",
                f"milestone {other.id}",
                owners.get(other.id, other.owner),
                f"the artifact's path names {other.id}, which owns it",
            )
        )
    if not named:
        for other in milestones:
            if other.id == accepted_milestone:
                continue
            plan = other.plan
            if not plan or not (root / plan).is_file():
                continue
            if path in (root / plan).read_text(encoding="utf-8"):
                claims.append(
                    _Claim(
                        "shared-evidence",
                        f"the plan of {other.id}",
                        owners.get(other.id, other.owner),
                        f"deleting it would break {plan}, which cites the same artifact",
                    )
                )
        for task in others:
            if task.source_reference == path or _file_targets(task, path):
                claims.append(
                    _Claim(
                        "shared-evidence",
                        f"task {task.id} of {task.roadmap_milestone}",
                        owners.get(task.roadmap_milestone or "", "tech-lead"),
                        "another milestone still names the artifact",
                    )
                )
            elif _closure_cites(task, path):
                claims.append(
                    _Claim(
                        "shared-evidence",
                        f"task {task.id} of {task.roadmap_milestone}",
                        owners.get(task.roadmap_milestone or "", "tech-lead"),
                        "another milestone closed on the artifact",
                    )
                )
    claims.extend(_decision_claims(root, path))
    return tuple(claims)


def _decision_claims(root: Path, path: str) -> list[_Claim]:
    """Return the decision rows and ADRs that name ``path``."""
    claims: list[_Claim] = []
    register = root / DECISION_REGISTER
    if register.is_file():
        for line in register.read_text(encoding="utf-8").splitlines():
            if path not in line:
                continue
            match = _TABLE_ID.match(line.strip())
            row = match.group(1) if match else DECISION_REGISTER.name
            claims.append(
                _Claim(
                    "decision-reference",
                    f"decision row {row}",
                    "maintainer",
                    f"{DECISION_REGISTER.as_posix()} cites the artifact",
                )
            )
            break
    adr = root / ADR_DIR
    if adr.is_dir():
        for record in sorted(adr.glob("*.md")):
            if path in record.read_text(encoding="utf-8"):
                claims.append(
                    _Claim(
                        "decision-reference",
                        f"decision record {record.stem}",
                        "maintainer",
                        "an ADR cites the artifact",
                    )
                )
                break
    return claims


def _claim_refusals(
    artifact: DisposableArtifact,
    claims: Sequence[_Claim],
    code: str,
) -> list[PreflightRefusal]:
    """Return one refusal per claim of ``code``, naming artifact, entity, owner."""
    return [
        PreflightRefusal(
            claim.code,
            artifact.path,
            claim.entity,
            claim.owner,
            claim.detail,
        )
        for claim in claims
        if claim.code == code
    ]


def _live_refusals(
    artifact: DisposableArtifact,
    others: Sequence[planning_state.TaskRecord],
    owners: Mapping[str, str],
) -> list[PreflightRefusal]:
    """Refuse a path an open task names."""
    refusals: list[PreflightRefusal] = []
    for task in others:
        if task.is_terminal:
            continue
        if task.source_reference == artifact.path or _file_targets(task, artifact.path):
            refusals.append(
                PreflightRefusal(
                    "live-task-reference",
                    artifact.path,
                    f"open task {task.id}",
                    owners.get(task.roadmap_milestone or "", "tech-lead"),
                    "an open task still reads the artifact",
                )
            )
    return refusals


def _objective_refusals(
    artifact: DisposableArtifact,
    corpus: planning_state.Corpus,
    durable: frozenset[str] = frozenset(),
    *,
    accepted_milestone: str | None = None,
) -> list[PreflightRefusal]:
    """Refuse an artifact an objective proves through or an amendment needs.

    ``durable`` names the batch validation reports the ledger already proves at a
    pinned revision. Such a report is not sole evidence: the objective record
    keeps its path and revision, so the report stays retrievable in git history
    after the batch is purged. Every other objective proof is still refused.

    An amendment needs two carriers the milestone may not delete. The first is the
    ledger itself: it is the only home of the amendment history an accepted
    criterion depends on, so a deletion set that reaches it is refused while the
    history is retained. The second is any path an approved replacement's
    rationale names as its evidence source while the objective records no such
    path at a pinned revision. Both refusals name the artifact and the objective,
    and both are limited to the objectives bound to ``accepted_milestone``: the
    standalone ``sole-evidence`` and ``open-objective`` rules above stay exactly
    as they were for every objective in the ledger.
    """
    refusals: list[PreflightRefusal] = []
    if corpus.objectives is None:
        return refusals
    homed = artifact.path in durable
    ledger = OBJECTIVES_PATH.as_posix()
    for objective in corpus.objectives.objectives:
        if objective.result is not None and not homed:
            for entry in objective.result.evidence:
                if entry.path == artifact.path:
                    refusals.append(
                        PreflightRefusal(
                            "sole-evidence",
                            artifact.path,
                            f"criterion {entry.criterion} of {objective.id}",
                            objective.owner,
                            "the artifact is the pinned proof of an achieved "
                            "objective criterion",
                        )
                    )
                    break
        if objective.state in _OPEN_STATES and _objective_cites(
            objective, artifact.path
        ):
            refusals.append(
                PreflightRefusal(
                    "open-objective",
                    artifact.path,
                    f"{objective.id} ({objective.state})",
                    objective.owner,
                    "an objective that is not disposed still cites the artifact",
                )
            )
        if accepted_milestone is None or objective.milestone != accepted_milestone:
            continue
        if objective.amendments and artifact.path == ledger:
            refusals.append(
                PreflightRefusal(
                    "amendment-history",
                    artifact.path,
                    f"the amendment history of {objective.id}",
                    objective.owner,
                    f"{ledger} is the only carrier of the amendments the accepted "
                    f"criterion of {objective.id} depends on, and the history is "
                    "retained outcome evidence rather than a milestone artifact",
                )
            )
            continue
        pinned = _pinned_evidence_paths(objective)
        for amendment in objective.amendments:
            if not _is_approved_replacement(amendment):
                continue
            if artifact.path not in _cited_paths(amendment.rationale):
                continue
            if artifact.path in pinned:
                continue
            refusals.append(
                PreflightRefusal(
                    "amendment-evidence-unpinned",
                    artifact.path,
                    f"criterion {amendment.criterion} of {objective.id}",
                    objective.owner,
                    "the approved replacement's rationale names the artifact as its "
                    "evidence source and the objective records no evidence at a "
                    "pinned revision",
                )
            )
            break
    return refusals


def _is_approved_replacement(amendment: planning_state.AmendmentRecord) -> bool:
    """Return whether an amendment replaces a criterion and is in force."""
    return amendment.is_replacement and amendment.state == "approved"


def _pinned_evidence_paths(
    objective: planning_state.ObjectiveRecord,
) -> frozenset[str]:
    """Return the paths the objective records as evidence at a pinned revision."""
    if objective.result is None:
        return frozenset()
    return frozenset(
        entry.path for entry in objective.result.evidence if entry.revision.strip()
    )


def _cited_paths(text: str) -> frozenset[str]:
    """Return every repository-relative path an amendment rationale names."""
    return frozenset(
        match.group(1) for match in _PATH_REFERENCE.finditer(text)
    )


def _pinned_integrated_evidence(
    corpus: planning_state.Corpus,
    milestone: planning_state.MilestoneRecord,
) -> frozenset[str]:
    """Return the batch validation reports their objectives prove at a revision.

    A report qualifies only when a batch parent of this milestone cites it *and*
    an objective bound to the milestone records the same path as evidence at a
    pinned revision. That pair is the durable home the purge requires; either
    half alone leaves the outcome with nowhere to live.
    """
    cited: set[str] = set()
    for task in corpus.tasks:
        if task.roadmap_milestone != milestone.id:
            continue
        if (task.type or "").strip().lower() != planning_state.BATCH_TYPE:
            continue
        closure = task.closure
        for entry in closure.evidence if closure is not None else ():
            cited.update(_VALIDATION_REFERENCE.findall(str(entry)))
    if not cited:
        return frozenset()
    pinned = {
        entry.path
        for objective in _milestone_objectives(corpus, milestone.id)
        if objective.result is not None
        for entry in objective.result.evidence
        if entry.revision.strip()
    }
    return frozenset(cited & pinned)


def _dependent_refusals(
    root: Path,
    artifact: DisposableArtifact,
    corpus: planning_state.Corpus,
    milestone: planning_state.MilestoneRecord,
) -> list[PreflightRefusal]:
    """Refuse a prerequisite a dependent milestone cannot replace with a receipt."""
    owners = _milestone_owners(corpus)
    members = _batch_members(corpus, milestone.id)
    owned = {
        task.id: task
        for task in corpus.tasks
        if task.roadmap_milestone == milestone.id or task.id in members
    }
    refusals: list[PreflightRefusal] = []
    for task in corpus.tasks:
        if (
            task.roadmap_milestone == milestone.id
            or task.id in members
            or task.is_terminal
        ):
            continue
        for dependency in task.depends_on:
            prerequisite = owned.get(dependency)
            if prerequisite is None or prerequisite.source_path != artifact.path:
                continue
            outcome = _receipt_outcome(prerequisite)
            if outcome is not None and outcome in _SATISFYING:
                continue
            refusals.append(
                PreflightRefusal(
                    "cross-milestone-dependent",
                    artifact.path,
                    f"dependent task {task.id} of {task.roadmap_milestone}",
                    owners.get(task.roadmap_milestone or "", "tech-lead"),
                    f"prerequisite {dependency} has no satisfying outcome to record "
                    "in the receipt",
                )
            )
    return refusals


def _integrated_evidence_refusals(
    artifact: DisposableArtifact,
    corpus: planning_state.Corpus,
    milestone: planning_state.MilestoneRecord,
    scope_paths: frozenset[str],
) -> list[PreflightRefusal]:
    """Refuse a batch purge that would delete its integrated evidence for good.

    A ``type: batch`` parent claims integrated acceptance through its closure
    evidence, which names a durable report under ``.ai/tasks/validation/``. When
    that parent and report are in the deletion set, the report's only surviving
    home is the objective record: an evidence entry at a pinned revision naming
    the same path. Without it the outcome would be deleted with the batch, so the
    whole set is refused - the batch-specific reading of the ``sole-evidence``
    rule.
    """
    parent = next(
        (
            task
            for task in corpus.tasks
            if task.source_path == artifact.path
            and (task.type or "").strip().lower() == planning_state.BATCH_TYPE
        ),
        None,
    )
    if parent is None:
        return []
    closure = parent.closure
    cited: set[str] = set()
    for entry in closure.evidence if closure is not None else ():
        cited.update(_VALIDATION_REFERENCE.findall(str(entry)))
    doomed = sorted(cited & scope_paths)
    if not doomed:
        return []
    pinned = _pinned_integrated_evidence(corpus, milestone)
    missing = [path for path in doomed if path not in pinned]
    if not missing:
        return []
    objectives = _milestone_objectives(corpus, milestone.id)
    owner = objectives[0].owner if objectives else milestone.owner
    ledger = OBJECTIVES_PATH.as_posix()
    return [
        PreflightRefusal(
            "integrated-evidence-missing",
            artifact.path,
            f"the integrated acceptance of {parent.id}",
            owner,
            f"{missing[0]} is the batch's durable validation report and is in the "
            f"deletion set, but no objective in {ledger} records it as evidence at "
            "a pinned revision",
        )
    ]


def _objective_cites(objective: planning_state.ObjectiveRecord, path: str) -> bool:
    """Return whether an objective's sources or criteria name ``path``."""
    for source in objective.sources:
        if path in source.source or path in (source.section or ""):
            return True
    return any(path in criterion.statement for criterion in objective.criteria)


def _file_targets(task: planning_state.TaskRecord, path: str) -> bool:
    """Return whether a task names ``path`` as a file it touches or delivers."""
    return any(named == path for named in _named_paths(task))


def _named_paths(task: planning_state.TaskRecord) -> Iterator[str]:
    """Yield every path a task names under ``files`` or legacy ``deliverables``.

    The corpus states a task's files in two forms: the canonical mapping under
    ``files`` and the legacy string list under ``deliverables``. A reader that
    honours one form and not the other would miss half the ownership a record
    states, so both are read here and by :func:`_file_targets`.
    """
    for entry in task.files:
        if not isinstance(entry, Mapping):
            continue
        path = str(entry.get("path", "")).strip()
        if path:
            yield path
    for entry in _as_entries(task.legacy.get("deliverables")):
        if isinstance(entry, Mapping):
            path = str(entry.get("path", "")).strip()
        else:
            path = str(entry).strip()
        if path:
            yield path


def _as_entries(value: Any) -> tuple[Any, ...]:
    """Return ``value`` as entries, reading one scalar as one entry."""
    if value is None:
        return ()
    if isinstance(value, str | bytes):
        return (value,)
    if isinstance(value, Sequence):
        return tuple(value)
    return (value,)


def _milestone_owners(corpus: planning_state.Corpus) -> dict[str, str]:
    """Return every milestone id's declared owner."""
    registry = corpus.registry
    if registry is None:
        return {}
    return {milestone.id: milestone.owner for milestone in registry.milestones}


def _milestone_objectives(
    corpus: planning_state.Corpus,
    milestone_id: str,
) -> tuple[planning_state.ObjectiveRecord, ...]:
    """Return the objectives bound to one milestone."""
    if corpus.objectives is None:
        return ()
    return tuple(
        objective
        for objective in corpus.objectives.objectives
        if objective.milestone == milestone_id
    )


# ---------------------------------------------------------------------------
# Receipts
# ---------------------------------------------------------------------------


def _receipt_outcome(task: planning_state.TaskRecord) -> str | None:
    """Return the receipt outcome a terminal task records, else ``None``."""
    status = task.status.strip().lower().replace("_", "-")
    if status in ("done", "accepted", "superseded", "archived", "cancelled"):
        return status
    return None


def _receipt_tasks(
    corpus: planning_state.Corpus,
    milestone: planning_state.MilestoneRecord,
) -> tuple[planning_state.ReceiptTask, ...]:
    """Return one receipt entry per terminal task of the milestone.

    A batch's members are terminal tasks of the parent's milestone, so the block
    records the parent and every member id; a dependent on a member therefore
    resolves through the receipt after the ``done/`` file is gone. Each outcome
    is the record's own terminal state and ``replaced_by`` names a superseded
    member's successor.
    """
    members = _batch_members(corpus, milestone.id)
    rows: list[planning_state.ReceiptTask] = []
    for task in corpus.tasks:
        if task.roadmap_milestone != milestone.id and task.id not in members:
            continue
        outcome = _receipt_outcome(task)
        if outcome is None:
            continue
        replaced_by = task.legacy.get("replaced_by")
        rows.append(
            planning_state.ReceiptTask(
                id=task.id,
                outcome=outcome,
                replaced_by=str(replaced_by) if replaced_by else None,
            )
        )
    rows.sort(key=lambda task: (_number(task.id), task.id))
    return tuple(rows)


def _number(identifier: str) -> int:
    """Return the numeric prefix of an id, sorting non-numeric ids last."""
    match = re.match(r"^(\d+)", identifier)
    return int(match.group(1)) if match else 10**9


# ---------------------------------------------------------------------------
# The deletion plan and its recovery
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class _Manifest:
    """The recorded deletion plan: what the archive commit owes the filesystem."""

    milestone: str
    accepted_by: str
    revision: str
    satisfied_at: str
    archive: str
    archive_digest: str
    deletions: tuple[tuple[str, str], ...] = field(default_factory=tuple)

    def document(self) -> dict[str, Any]:
        """Return the JSON-serialisable document this manifest holds."""
        return {
            "version": MANIFEST_VERSION,
            "milestone": self.milestone,
            "accepted_by": self.accepted_by,
            "revision": self.revision,
            "satisfied_at": self.satisfied_at,
            "archive": self.archive,
            "archive_digest": self.archive_digest,
            "deletions": [
                {"path": path, "digest": digest} for path, digest in self.deletions
            ],
        }

    @classmethod
    def load(cls, path: Path) -> _Manifest:
        """Read one manifest, refusing a document this writer does not know."""
        try:
            document = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise planning_write.WriteConflict(
                "inconsistent-state", f"{path.as_posix()} cannot be read: {exc}"
            ) from exc
        if not isinstance(document, Mapping) or document.get("version") != MANIFEST_VERSION:
            raise planning_write.WriteConflict(
                "inconsistent-state",
                f"{path.as_posix()} is not a version {MANIFEST_VERSION} deletion plan",
            )
        deletions = document.get("deletions")
        if not isinstance(deletions, list):
            raise planning_write.WriteConflict(
                "inconsistent-state", f"{path.as_posix()} carries no deletion list"
            )
        entries: list[tuple[str, str]] = []
        for entry in deletions:
            if not isinstance(entry, Mapping):
                raise planning_write.WriteConflict(
                    "inconsistent-state", f"{path.as_posix()} has a malformed deletion"
                )
            entries.append((str(entry.get("path")), str(entry.get("digest"))))
        return cls(
            milestone=str(document.get("milestone")),
            accepted_by=str(document.get("accepted_by")),
            revision=str(document.get("revision")),
            satisfied_at=str(document.get("satisfied_at")),
            archive=str(document.get("archive")),
            archive_digest=str(document.get("archive_digest")),
            deletions=tuple(entries),
        )


def recover_cleanup(
    root: Path,
    *,
    lock: planning_write.WriterLock | None = None,
    timeout: float = planning_write.DEFAULT_LOCK_TIMEOUT,
) -> tuple[str, ...]:
    """Complete every owed deletion and return the milestones it recovered.

    Only a mutating command calls this. It first replays :mod:`planning_write`'s
    pending journal, so the archive row and its manifest are both durable, then
    completes each recorded deletion plan. A file that changed after the plan was
    recorded refuses the replay with both digests named and the manifest left in
    place; nothing partial is ever reported as accepted.
    """
    if lock is not None:
        return _recover_locked(root, lock)
    with planning_write.acquire_writer_lock(root, timeout=timeout) as held:
        return _recover_locked(root, held)


def _recover_locked(
    root: Path,
    lock: planning_write.WriterLock,
) -> tuple[str, ...]:
    """Replay the write journal and every deletion plan while the lock is held."""
    planning_write.recover_pending(root, lock=lock)
    directory = root / MANIFEST_DIR
    if not directory.is_dir():
        return ()
    recovered: list[str] = []
    for path in sorted(directory.glob("*.json")):
        manifest = _Manifest.load(path)
        _execute_deletions(root, manifest)
        path.unlink(missing_ok=True)
        recovered.append(manifest.milestone)
        logger.info("recovered the deletion plan of %s", manifest.milestone)
    return tuple(recovered)


def _execute_deletions(root: Path, manifest: _Manifest) -> None:
    """Delete every recorded file, refusing a file that changed since the plan."""
    for relative, digest in manifest.deletions:
        target = root / relative
        found = planning_write.digest_file(target)
        if found is None:
            continue
        if found != digest:
            raise planning_write.WriteConflict(
                "cleanup-conflict",
                f"{relative} holds {found}, but the deletion plan recorded {digest}; "
                "resolve the difference by hand, then rerun",
            )
        try:
            _delete(target)
        except OSError as exc:
            raise planning_write.WriteConflict(
                "cleanup-interrupted",
                f"{relative} cannot be removed ({exc}); the recorded plan stays in "
                "place for the next mutating command",
            ) from exc
    for relative, _digest in manifest.deletions:
        if (root / relative).exists():
            raise planning_write.WriteConflict(
                "cleanup-interrupted",
                f"{relative} survived the deletion pass; the plan stays recorded",
            )


def _delete(path: Path) -> None:
    """Delete one planned artifact; the one seam a test interrupts."""
    try:
        path.unlink()
    except OSError as exc:
        raise planning_write.WriteConflict(
            "cleanup-interrupted",
            f"{path.as_posix()} cannot be removed ({exc}); the recorded plan stays "
            "in place for the next mutating command",
        ) from exc


def _manifest_path(root: Path, milestone_id: str) -> Path:
    """Return the manifest path one milestone owns."""
    return root / MANIFEST_DIR / f"{milestone_id}.json"


# ---------------------------------------------------------------------------
# Planning the apply
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class _Plan:
    """One evaluated acceptance apply, before any write."""

    milestone: planning_state.MilestoneRecord
    archive: str
    before: str
    after: str
    row_status: str
    receipts_status: str
    receipts: tuple[str, ...]
    scope: PurgeScope
    refusals: tuple[PreflightRefusal, ...]
    blockers: tuple[str, ...]
    satisfied_at: str
    archive_digest: str

    @property
    def gate_permitted(self) -> bool:
        """Return whether the acceptance gate permitted the closing decision."""
        return not self.blockers


def _plan(
    root: Path,
    milestone_id: str,
    *,
    accepted_by: str,
    revision: str,
    accepted_at: date,
    today: date | None,
    checker: Any | None,
) -> _Plan:
    """Evaluate one apply: the append, the gate, the scope and the preflight.

    The acceptance gate is consulted only while the archive row is still owed. A
    milestone the archive already records was accepted by a decision taken at that
    revision; re-asking the gate would judge the deleted evidence rather than the
    recorded acceptance, so a rerun is answered by the recorded row alone.
    """
    corpus = planning_state.load_corpus(root)
    milestone = _milestone(corpus, milestone_id)
    if milestone is None:
        raise planning_write.WriteConflict(
            "unknown-milestone",
            f"the registry holds no milestone named {milestone_id!r}",
        )
    archive = _archive_path(root, accepted_at)
    before = (
        (root / archive).read_text(encoding="utf-8")
        if (root / archive).is_file()
        else ""
    )
    after, row_status = append_archive_row(
        before,
        milestone_id=milestone.id,
        title=milestone.title,
        accepted_at=accepted_at,
        revision=revision,
    )
    if row_status:
        gate = planning_acceptance.milestone_accept_check(
            root,
            milestone_id,
            today=today,
            docs_checker=checker,
        )
        blockers = tuple(blocker.line for blocker in gate.blockers)
    else:
        blockers = ()
    scope = purge_scope(root, milestone, corpus=corpus)
    refusals = (
        *cleanup_preflight(root, milestone, scope, corpus=corpus),
        *_open_task_refusals(milestone, corpus),
    )
    receipts = _receipt_tasks(corpus, milestone)
    after, receipts_status = append_receipts(
        after,
        milestone_id=milestone.id,
        satisfied_at=revision,
        tasks=receipts,
    )
    return _Plan(
        milestone=milestone,
        archive=archive,
        before=before,
        after=after,
        row_status="appended" if row_status else "already present",
        receipts_status="appended" if receipts_status else "already present",
        receipts=tuple(f"{task.id} {task.outcome}" for task in receipts),
        scope=scope,
        refusals=refusals,
        blockers=blockers,
        satisfied_at=revision,
        archive_digest=planning_write.digest_bytes(after.encode("utf-8")),
    )


def _milestone(
    corpus: planning_state.Corpus,
    milestone_id: str,
) -> planning_state.MilestoneRecord | None:
    """Return the milestone record with ``milestone_id``, if the registry holds it."""
    registry = corpus.registry
    if registry is None:
        return None
    for milestone in registry.milestones:
        if milestone.id == milestone_id:
            return milestone
    return None


def _open_task_refusals(
    milestone: planning_state.MilestoneRecord,
    corpus: planning_state.Corpus,
) -> tuple[PreflightRefusal, ...]:
    """Refuse acceptance while the milestone owns an open task.

    A batch member belongs to its parent's deletion unit whatever its own
    ``roadmap_milestone`` says, so an open member refuses the acceptance as surely
    as an open task of the milestone does.
    """
    members = _batch_members(corpus, milestone.id)
    refusals: list[PreflightRefusal] = []
    for task in corpus.tasks:
        if task.roadmap_milestone != milestone.id and task.id not in members:
            continue
        if task.is_terminal:
            continue
        refusals.append(
            PreflightRefusal(
                "open-task",
                task.source_path,
                f"task {task.id} ({task.status})",
                milestone.owner,
                "the milestone cannot be accepted with unfinished work",
            )
        )
    return tuple(refusals)


def _archive_path(root: Path, accepted_at: date) -> str:
    """Return the archive document of the acceptance year."""
    return f"{ARCHIVE_DIR.as_posix()}/{accepted_at.year}.md"


def _diff(plan: _Plan) -> str:
    """Return the exact archive diff the apply would write."""
    return "".join(
        difflib.unified_diff(
            plan.before.splitlines(keepends=True),
            plan.after.splitlines(keepends=True),
            fromfile=f"a/{plan.archive}",
            tofile=f"b/{plan.archive}",
        )
    )


# ---------------------------------------------------------------------------
# The apply
# ---------------------------------------------------------------------------


def accept_apply(
    root: Path,
    milestone_id: str,
    *,
    accepted_by: str | None,
    revision: str | None,
    apply: bool = False,
    accepted_at: date | str | None = None,
    today: date | None = None,
    checker: Any | None = None,
    timeout: float = planning_write.DEFAULT_LOCK_TIMEOUT,
) -> ApplyReport:
    """Perform, or print, the consequences of an acceptance already decided.

    Without ``apply`` nothing is written: the exact diff, the deletion set and
    the retained inventory are returned and no lock or journal is created. With
    ``apply`` the whole request runs under :mod:`planning_write`'s lock - the
    recovery of any owed deletion first, then a fresh plan, then the archive
    transaction, then the deletions - and a rerun reports the milestone already
    applied without appending a row or deleting anything new.
    """
    actor = _required("missing-actor", accepted_by, "an explicit accepting actor")
    pinned = _required("missing-revision", revision, "the pinned pre-deletion revision")
    accepted = _as_date(accepted_at, today)
    if not apply:
        plan = _plan(
            root,
            milestone_id,
            accepted_by=actor,
            revision=pinned,
            accepted_at=accepted,
            today=today,
            checker=checker,
        )
        return _report(plan, actor, dry_run=True)
    with planning_write.acquire_writer_lock(root, timeout=timeout) as lock:
        recovered = recover_cleanup(root, lock=lock)
        plan = _plan(
            root,
            milestone_id,
            accepted_by=actor,
            revision=pinned,
            accepted_at=accepted,
            today=today,
            checker=checker,
        )
        return _apply_locked(root, plan, actor, recovered, lock)


def _apply_locked(
    root: Path,
    plan: _Plan,
    actor: str,
    recovered: tuple[str, ...],
    lock: planning_write.WriterLock,
) -> ApplyReport:
    """Execute one evaluated apply while the caller holds the writer lock."""
    if not plan.gate_permitted or plan.refusals:
        return _report(plan, actor, recovered=recovered)
    if plan.row_status == "already present" and plan.scope.artifacts:
        first = plan.scope.artifacts[0]
        found = planning_write.digest_file(root / first.path)
        raise planning_write.WriteConflict(
            "inconsistent-state",
            f"{plan.archive} already records {plan.milestone.id} at "
            f"{plan.archive_digest}, but {first.path} still exists with digest "
            f"{found or 'absent'}; the recorded acceptance and the filesystem "
            "disagree",
        )
    if plan.row_status != "already present" and plan.receipts_status == "already present":
        raise planning_write.WriteConflict(
            "inconsistent-state",
            f"{plan.archive} holds receipts for {plan.milestone.id} but no "
            "acceptance row; resolve the archive by hand",
        )
    if plan.row_status == "already present" and plan.receipts_status == "already present":
        return _report(plan, actor, idempotent=True, recovered=recovered)
    manifest = _manifest(root, plan, actor)
    operations = [
        planning_write.FileOperation(
            path=plan.archive,
            content=plan.after.encode("utf-8"),
            old_digest=planning_write.digest_file(root / plan.archive),
        )
    ]
    manifest_path = _manifest_path(root, plan.milestone.id)
    if manifest.deletions:
        operations.append(
            planning_write.FileOperation(
                path=manifest_path.relative_to(root).as_posix(),
                content=(json.dumps(manifest.document(), indent=2) + "\n").encode(
                    "utf-8"
                ),
                old_digest=planning_write.digest_file(manifest_path),
            )
        )
    result = planning_write.apply_transaction(root, operations, lock=lock)
    if manifest.deletions:
        _execute_deletions(root, manifest)
        manifest_path.unlink(missing_ok=True)
    return _report(
        plan,
        actor,
        applied=True,
        deleted=tuple(path for path, _ in manifest.deletions),
        recovered=recovered,
        transaction=result.transaction,
    )


def _manifest(root: Path, plan: _Plan, actor: str) -> _Manifest:
    """Return the deletion plan the archive transaction records."""
    deletions = tuple(
        (artifact.path, planning_write.digest_file(root / artifact.path) or "")
        for artifact in plan.scope.artifacts
    )
    return _Manifest(
        milestone=plan.milestone.id,
        accepted_by=actor,
        revision=plan.satisfied_at,
        satisfied_at=plan.satisfied_at,
        archive=plan.archive,
        archive_digest=plan.archive_digest,
        deletions=deletions,
    )


def _report(
    plan: _Plan,
    actor: str,
    *,
    dry_run: bool = False,
    applied: bool = False,
    idempotent: bool = False,
    deleted: tuple[str, ...] = (),
    recovered: tuple[str, ...] = (),
    transaction: str = "",
) -> ApplyReport:
    """Return the report one evaluated plan produces."""
    return ApplyReport(
        milestone=plan.milestone.id,
        title=plan.milestone.title,
        archive=plan.archive,
        revision=plan.satisfied_at,
        satisfied_at=plan.satisfied_at,
        accepted_by=actor,
        dry_run=dry_run,
        applied=applied,
        idempotent=idempotent,
        row_status=plan.row_status,
        receipts_status=plan.receipts_status,
        receipts=plan.receipts,
        planned=plan.scope.paths,
        deleted=deleted,
        kept=plan.scope.retained,
        refusals=plan.refusals,
        blockers=plan.blockers,
        recovered=recovered,
        diff=_diff(plan),
        transaction=transaction,
    )


# ---------------------------------------------------------------------------
# Small validators
# ---------------------------------------------------------------------------


def _required(code: str, value: str | None, label: str) -> str:
    """Return ``value`` stripped, or raise a usage error naming ``label``."""
    text = (value or "").strip()
    if not text:
        raise ApplyUsageError(f"[{code}] {label} is required")
    return text


def _as_date(value: date | str | None, today: date | None) -> date:
    """Return the acceptance date, defaulting to the supplied or real today."""
    if value is None:
        return today or date.today()
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value).strip())
    except ValueError as exc:
        raise ApplyUsageError(
            f"acceptance date must be ISO YYYY-MM-DD, got {value!r}"
        ) from exc
