"""The read-only acceptance cascade for a milestone and its objective criteria.

This module answers one question - **may this milestone be accepted, and with
exactly which evidence?** - and it never accepts. It acquires no lock, writes no
journal and mutates no file: the transition itself remains the maintainer's or an
independent validator's, exactly as ``docs/00-overview/development-process.md``
states. Task ``396`` embeds the table it prints; task ``397`` performs the apply.

What it reads, and where each fact lives
========================================
Nothing here is derived a second time. The corpus, the typed records and the
strict loader come from :mod:`planning_state`; the milestone join, the task set,
the objective records and readiness come from :mod:`planning_graph`; the roles
that may decide a transition come from :mod:`planning_lifecycle`; and every
documentation fact - drift, the review record and the read-only ``docs-audit``
gate - comes from :mod:`planning_docs` over an explicit import edge. The import
direction stays one-way: ``roadmap.py -> planning_acceptance -> planning_docs /
planning_graph / planning_lifecycle / planning_state``, and this module never
imports ``roadmap``.

The evidence table is the objective-side precondition shared with ``387``: one
pinned ``{path, revision, observed}`` entry per mandatory criterion, read from
the ledger's ``result.evidence`` and never from a task status. A task that is
``done`` proves nothing here. The same table carries one row per ``accepts_when``
item, so ``396`` records a verdict per claim rather than one bundled row.

The seven refusals
==================
Each refusal names the offending item, its owner and the action the owner must
take, and prints one evidence row per requirement:

``mandatory-objective``
    An associated mandatory objective is still ``active``, or it is ``deferred``
    / ``rejected`` with a mandatory criterion and no owner scope amendment. An
    amendment passes only when it is explicit, auditable and quoted in the
    report; every remaining requirement must still be proven.
``undisposed-finding``
    A material finding of a research or audit record the milestone owns, or of an
    objective source, carries no disposition from the documented vocabulary. A
    record that closed without a recorded ``research_verdict`` is the legacy form
    of the same defect: its findings were never disposed, so it is reported, not
    assumed clean.
``unproven-criterion`` / ``unpinned-evidence``
    A requirement has no pinned evidence, or its evidence names no revision, or
    the path it names does not exist. A missing revision is ``BLOCKED`` and is
    never assumed; ``NOT RUN`` and ``BLOCKED`` are explicit verdicts that never
    read as passed.
``documentation-drift``
    A ``FAIL`` from ``393``'s checker: a broken link or anchor outside the
    declared baseline, a frontmatter or id defect, a malformed inventory or
    review record, a structurally invalid Mermaid block, a stale generated
    region or a record-schema defect. A missing or degraded checker is
    ``docs-checker-unavailable`` (``BLOCKED``), never "clean".
``documentation-review``
    An overdue mandatory documentation sweep or an absent review record, read
    through ``393``'s ``docs_audit_result``. The same two facts stay ``WARN`` in
    ``roadmap.py check``; the hard failure is ``roadmap.py docs-audit --due`` and
    this gate.
``unauthorised-objective`` / ``unclassified-maintenance``
    A ``milestone: null`` objective without a recorded authorisation, or a task
    that omits objective membership without a routine-maintenance classification
    and its justification.
``batch-acceptance``
    A ``type: batch`` parent in ``done/`` whose ``closure.state: done`` the one
    closure helper refuses: an open member, an unmapped acceptance criterion, an
    acceptor that is not the independent Validator, a missing durable validation
    report, an undisposed research member, a verifier of the same executor, or a
    cancelled member with no owner amendment. The helper is loaded and called,
    never re-implemented, so the gate has one acceptance path rather than two.

Advisory versus required
========================
A disposition is classified from the vocabulary ``388`` wrote and ``385``
documented - never from its author's convenience. ``accepted_as_bound`` and
``verified_no_change`` are advisory: reported, never blocking, and never
reported as a scope reduction. ``rejected`` and ``bounded_deferred`` change the
required scope, so they pass only with an owner-attributed amendment that the
report quotes verbatim. ``pending_decision`` and an unrecognised disposition
block. ``reopen``, ``new task`` and ``mapped_to_objective`` carry the work
forward and block nothing by themselves.
"""

from __future__ import annotations

import importlib.util
import logging
import re
import sys
import types
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

import planning_docs
import planning_graph
import planning_lifecycle
import planning_state

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Vocabulary
# ---------------------------------------------------------------------------

MANDATORY_OBJECTIVE = "mandatory-objective"
UNDISPOSED_FINDING = "undisposed-finding"
UNPROVEN_CRITERION = "unproven-criterion"
UNPINNED_EVIDENCE = "unpinned-evidence"
DOCUMENTATION_DRIFT = "documentation-drift"
DOCS_CHECKER_UNAVAILABLE = "docs-checker-unavailable"
DOCUMENTATION_REVIEW = "documentation-review"
UNAUTHORISED_OBJECTIVE = "unauthorised-objective"
UNCLASSIFIED_MAINTENANCE = "unclassified-maintenance"
UNKNOWN_MILESTONE = "unknown-milestone"
BATCH_ACCEPTANCE = "batch-acceptance"

#: The one closure helper every task move already runs.  The batch cross-check
#: loads and calls it; it never re-implements a closure rule.
_CLOSURE_HELPER_PATH = (
    Path(__file__).resolve().parents[2]
    / ".agents"
    / "skills"
    / "implement-multiple-tasks"
    / "scripts"
    / "check_task_move.py"
)
_CLOSURE_HELPER_MODULE = "_batch_closure_helper"

#: The roles ``387`` allows to decide an objective transition, named so a
#: refusal tells the owner who can clear it rather than restating the rule.
_DECIDER_ROLES = ", ".join(sorted(planning_lifecycle.DECIDER_ROLES))

#: Every refusal this gate reports, with the input that clears it. The code is
#: stable; the CLI prints it and a caller may branch on it.
BLOCKER_CODES: Mapping[str, str] = {
    MANDATORY_OBJECTIVE: (
        f"achieve it ({_DECIDER_ROLES}) or dispose it at a gate; task "
        "completion is not evidence"
    ),
    UNDISPOSED_FINDING: (
        "record one disposition from the documented vocabulary, or classify it "
        "as advisory with its owner authorisation"
    ),
    UNPROVEN_CRITERION: (
        "record one pinned evidence entry - path, revision and observation - "
        "per mandatory requirement"
    ),
    UNPINNED_EVIDENCE: (
        "pin the evidence to a revision that contains the artifact; an absent "
        "revision is never assumed"
    ),
    DOCUMENTATION_DRIFT: (
        "correct the drifted documentation or remove the obligation; the gate "
        "never repairs its own finding"
    ),
    DOCS_CHECKER_UNAVAILABLE: (
        "restore the documentation checker of task 393; an unavailable checker "
        "is never clean"
    ),
    DOCUMENTATION_REVIEW: (
        "run the mandatory documentation sweep and record it with its report"
    ),
    UNAUTHORISED_OBJECTIVE: (
        "record milestone_authorisation naming the authorising actor and its "
        "scope, or bind the objective to a milestone"
    ),
    UNCLASSIFIED_MAINTENANCE: (
        "record the routine-maintenance classification and its justification"
    ),
    UNKNOWN_MILESTONE: (
        "register the milestone in .ai/roadmap.yaml before asking for acceptance"
    ),
    BATCH_ACCEPTANCE: (
        "record the independent Validator's integrated acceptance at a pinned "
        "revision; a batch parent's done is refused until the closure helper "
        "accepts it"
    ),
}

#: Requirement classification. ``REQUIRED`` work is disposed and carried
#: forward; ``ADVISORY`` is reported and never blocks; ``PENDING`` and
#: ``UNDISPOSED`` block; ``GATED`` changes the required scope and blocks without
#: an owner amendment.
REQUIRED = "required"
ADVISORY = "advisory"
PENDING = "pending"
GATED = "gated"
UNDISPOSED = "undisposed"

#: The disposition vocabulary of ``388`` / ``385`` mapped onto its effect.
#: ``reopen <task id>`` is matched by prefix because it names its target.
DISPOSITION_CLASSES: Mapping[str, str] = {
    "new task": REQUIRED,
    "new-task": REQUIRED,
    "mapped_to_objective": REQUIRED,
    "pending_decision": PENDING,
    "verified_no_change": ADVISORY,
    "accepted_as_bound": ADVISORY,
    "rejected": GATED,
    "bounded_deferred": GATED,
}

#: The objective fields an amendment may scope-reduce. ``criteria`` is where a
#: deferred or rejected requirement is attributed; ``accepts_when`` names the
#: registry's obligation when the owner amends the milestone's reading of it.
AMENDMENT_SCOPE_FIELDS = frozenset({"criteria", "scope", "accepts_when"})

RESEARCH_TASK_TYPES = frozenset({"research", "audit"})
ROUTINE_MAINTENANCE_CLASSES = frozenset({"routine-maintenance", "maintenance"})
MAINTENANCE_CLASSIFICATION_FIELD = "classification"
MAINTENANCE_JUSTIFICATION_FIELD = "maintenance_justification"

PROVEN = "PROVEN"
BLOCKED = "BLOCKED"
NOT_RUN = "NOT RUN"
ACCEPTS_WHEN_KIND = "accepts_when"
CRITERION_KIND = "criterion"

#: The published table header. Task ``396`` embeds the same six columns, so the
#: order is fixed here once and quoted rather than re-invented there.
EVIDENCE_HEADER = (
    "requirement",
    "criterion",
    "evidence path",
    "revision",
    "observation",
    "verdict",
)

#: The documentation classes of ``393`` this gate consumes. ``check_records``
#: reads the corpus the gate already loaded; the other four read ``docs/**``.
DOCS_CHECKS = (
    "check_docs_links",
    "check_frontmatter",
    "check_inventory",
    "check_generated_freshness",
    "check_records",
)
REVIEW_CHECK = "docs_audit_result"

#: The roadmap documents another lane already owns under ``roadmap.py``. The
#: exclusion keeps one defect reported once; it is not a second check.
ROADMAP_DOC = Path("docs/ROADMAP.md")
ROADMAP_DIR = Path("docs/roadmap")
#: The module that declares the documentation baselines. A checkout holding it
#: is the product repository, where the declared exclusions apply.
DECLARING_MODULE = Path(".ai/tools/planning_docs.py")

_REQUIREMENT_LABEL = re.compile(r"^([A-Z]\d{1,3})\b")
_LEADING_SEPARATOR = re.compile(r"^[^A-Za-z0-9]+")


# ---------------------------------------------------------------------------
# Records
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class AcceptanceBlocker:
    """One reason acceptance is refused, naming the item, its owner and the next input."""

    code: str
    requirement: str
    subject: str
    reason: str
    owner: str

    @property
    def action(self) -> str:
        """Return what clears this blocker."""
        return BLOCKER_CODES.get(self.code, "supply the missing input and re-run the gate")

    @property
    def line(self) -> str:
        """Return the one stable line the CLI prints for this blocker."""
        return (
            f"[{self.code}] {self.requirement} blocked by {self.subject}: "
            f"{self.reason}; owner {self.owner or '<unowned>'!r} must {self.action}"
        )


@dataclass(frozen=True)
class EvidenceRow:
    """One row of the acceptance table: a requirement, its evidence and a verdict."""

    requirement: str
    subject: str
    kind: str
    criterion: str
    path: str = ""
    revision: str = ""
    observation: str = ""
    verdict: str = BLOCKED
    code: str = ""
    detail: str = ""

    @property
    def cells(self) -> tuple[str, ...]:
        """Return the six published cells, in the fixed column order."""
        return (
            f"{self.requirement} {self.subject}",
            self.criterion,
            _text(self.path) or "-",
            _text(self.revision) or "-",
            _text(self.observation) or "-",
            self.verdict,
        )

    @property
    def line(self) -> str:
        """Return the row as one copyable pipe-delimited line."""
        return "| " + " | ".join(_cell(value) for value in self.cells) + " |"


@dataclass(frozen=True)
class ScopeAmendment:
    """One attributable owner amendment that changes the required scope."""

    requirement: str
    actor: str
    authority: str
    rationale: str

    @property
    def quote(self) -> str:
        """Return the verbatim line the report carries for this amendment."""
        return (
            f"{self.requirement} scope amended by {self.actor!r} "
            f"({self.authority}): \"{self.rationale}\""
        )


@dataclass(frozen=True)
class FindingDisposition:
    """One material finding and the disposition the vocabulary assigns it."""

    finding: str
    origin: str
    owner: str
    disposition: str
    classification: str
    amendment: ScopeAmendment | None = None
    detail: str = ""

    @property
    def blocks(self) -> bool:
        """Return whether this finding refuses acceptance."""
        if self.classification in (UNDISPOSED, PENDING):
            return True
        if self.classification == GATED:
            return self.amendment is None
        return False

    @property
    def advisory(self) -> bool:
        """Return whether this finding is advisory rather than required."""
        return self.classification == ADVISORY

    @property
    def line(self) -> str:
        """Return the one line the report prints for this finding."""
        if not self.disposition:
            return f"{self.finding} ({self.origin}) has no disposition"
        return (
            f"{self.finding} ({self.origin}) records {self.disposition!r} "
            f"as {self.classification}"
        )


@dataclass(frozen=True)
class DocumentationDrift:
    """The ``393`` checker's answer: available, and the ``FAIL`` findings it raised."""

    available: bool
    missing: tuple[str, ...]
    findings: tuple[planning_state.Finding, ...]

    @property
    def blocked(self) -> bool:
        """Return whether the checker is unavailable or reports a mandatory drift."""
        return not self.available or bool(self.findings)


@dataclass(frozen=True)
class MilestoneAcceptance:
    """The gate's answer: the blockers, the evidence table and the amendments."""

    milestone: str
    blockers: tuple[AcceptanceBlocker, ...]
    evidence: tuple[EvidenceRow, ...]
    amendments: tuple[ScopeAmendment, ...] = ()
    findings: tuple[FindingDisposition, ...] = ()

    @property
    def permitted(self) -> bool:
        """Return whether every mandatory condition holds. It never accepts."""
        return not self.blockers

    def report(self) -> tuple[str, ...]:
        """Return the report lines in a stable, copyable order."""
        lines: list[str] = [f"amendment: {item.quote}" for item in self.amendments]
        lines.extend(
            f"advisory: {item.line} (does not block, is not a scope reduction)"
            for item in self.findings
            if item.advisory
        )
        lines.extend(blocker.line for blocker in self.blockers)
        lines.append("| " + " | ".join(EVIDENCE_HEADER) + " |")
        lines.extend(row.line for row in self.evidence)
        return tuple(lines)


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------


def _cell(value: str) -> str:
    """Return one table cell with its whitespace collapsed and pipes escaped."""
    return " ".join(str(value).split()).replace("|", "\\|")


def _text(value: object) -> str:
    """Return one record value as stripped text."""
    return "" if value is None else " ".join(str(value).split())


def _today() -> date:
    """Return today's date through one seam a test can monkeypatch."""
    return date.today()


def _requirement_label(claim: str, order: int) -> tuple[str, str]:
    """Return the claim's stable id and its reading text.

    The registry labels a claim with its id - ``C1 \u2014 \u2026`` - and that id is
    the join to the objective criterion. A claim without one takes
    ``item-<order>``, which maps to no criterion and is therefore ``NOT RUN``
    rather than silently passed.
    """
    collapsed = _text(claim)
    match = _REQUIREMENT_LABEL.match(collapsed)
    if match is None:
        return f"item-{order}", collapsed
    label = match.group(1)
    remainder = _LEADING_SEPARATOR.sub("", collapsed[match.end() :])
    return label, remainder or collapsed


def _milestone_owner(milestone: planning_state.MilestoneRecord) -> str:
    """Return the accountable owner of a milestone."""
    return _text(milestone.owner) or "<unowned>"


# ---------------------------------------------------------------------------
# Dispositions, amendments and the admission rules
# ---------------------------------------------------------------------------


def classify_disposition(text: str) -> str:
    """Return the classification one disposition sentence carries.

    The vocabulary is the one ``388`` wrote and ``385`` documented. An empty or
    unrecognised sentence is ``undisposed``: an author cannot invent a
    disposition by writing prose the contract does not name.
    """
    value = _text(text).lower()
    if not value:
        return UNDISPOSED
    if value.startswith("reopen"):
        return REQUIRED
    return DISPOSITION_CLASSES.get(value, UNDISPOSED)


def scope_amendment(
    amendments: Sequence[Any],
    requirement: str | None = None,
) -> ScopeAmendment | None:
    """Return the owner amendment that covers ``requirement``, when one exists.

    An amendment is auditable only when it is attributed (``actor``), dated,
    reasoned and scoped to a field the contract protects. ``requirement`` narrows
    the search to an amendment whose rationale names the requirement id, so a
    deferral of one criterion never silently covers another.
    """
    for entry in amendments:
        field = _text(getattr(entry, "field", "")).lower()
        if field not in AMENDMENT_SCOPE_FIELDS:
            continue
        rationale = _text(getattr(entry, "rationale", ""))
        if requirement and requirement.casefold() not in rationale.casefold():
            continue
        return ScopeAmendment(
            requirement=requirement or field,
            actor=_text(getattr(entry, "actor", "")) or "<unattributed>",
            authority=f"{_text(getattr(entry, 'date', '')) or '<undated>'} amendment to {field}",
            rationale=rationale,
        )
    return None


def admit_non_milestone_objective(record: Any) -> str | None:
    """Return why a non-milestone objective is unauthorised, or ``None``.

    A null ``milestone`` is admissible only when ``milestone_authorisation``
    records who authorised it and its scope. The typed loader refuses the shape
    at admission; this rule is the same precondition restated for the gate, so an
    objective that reached the ledger by another path cannot slip through.
    """
    milestone = _text(getattr(record, "milestone", None))
    authorisation = _text(getattr(record, "milestone_authorisation", None))
    if milestone or authorisation:
        return None
    identifier = _text(getattr(record, "id", "")) or "<objective>"
    return (
        f"{identifier} names no milestone and records no milestone_authorisation; "
        "a non-milestone objective is admissible only when an authority records "
        "that it is"
    )


def classify_routine_maintenance(record: Any) -> str | None:
    """Return why a task's objective-less maintenance claim is unclassified, or ``None``.

    A legacy field set is preserved verbatim on :class:`planning_state.TaskRecord`,
    so the classification is read from the record rather than invented as a new
    schema field: ``classification: routine-maintenance`` (or a ``maintenance``
    type) with its ``maintenance_justification``. A task that carries an
    objective is not an escape hatch and is never asked.
    """
    if getattr(record, "objective", ()):
        return None
    legacy = getattr(record, "legacy", {}) or {}
    classification = _text(legacy.get(MAINTENANCE_CLASSIFICATION_FIELD))
    justification = _text(legacy.get(MAINTENANCE_JUSTIFICATION_FIELD))
    normalised = classification.lower().replace("_", "-")
    kind = _text(getattr(record, "type", "")).lower()
    identifier = _text(getattr(record, "id", "")) or "<task>"
    claims = normalised in ROUTINE_MAINTENANCE_CLASSES or kind == "maintenance"
    if claims and justification:
        return None
    if claims:
        return (
            f"{identifier} claims routine maintenance ({classification or kind!r}) "
            "and records no maintenance_justification"
        )
    if classification:
        return (
            f"{identifier} declares no objective and its classification "
            f"{classification!r} is not routine maintenance"
        )
    return (
        f"{identifier} declares no objective and no routine-maintenance "
        "classification with its justification"
    )


def undisposed_findings(
    milestone: planning_state.MilestoneRecord,
    tasks: Sequence[planning_state.TaskRecord],
    objectives: Sequence[planning_state.ObjectiveRecord],
) -> tuple[FindingDisposition, ...]:
    """Return every material finding the milestone owns and its disposition.

    A research or audit record that closed without a recorded verdict is reported
    for each source finding it named: the legacy closure moved the file without
    disposing its material findings, and the A09 rule says a verdict is what
    releases a dependent and disposes those findings.
    """
    recorded: dict[str, FindingDisposition] = {}
    owner = _milestone_owner(milestone)
    for task in tasks:
        kind = _text(task.type).lower()
        if kind not in RESEARCH_TASK_TYPES:
            continue
        task_owner = _text(task.verification_owner) or owner
        origin = f"task {task.id} ({kind})"
        if task.research_verdict is None:
            findings = task.source_findings or (task.id,)
            for finding in findings:
                recorded.setdefault(
                    finding,
                    FindingDisposition(
                        finding=finding,
                        origin=f"{origin} without a recorded research_verdict",
                        owner=task_owner,
                        disposition="",
                        classification=UNDISPOSED,
                        detail=(
                            "a research outcome insists on a question-specific "
                            "verdict before its material findings are disposed"
                        ),
                    ),
                )
            continue
        disposed: set[str] = set()
        for item in task.residual_items:
            classification, amendment = _classify_residual(item)
            disposed.add(item.id)
            recorded[item.id] = FindingDisposition(
                finding=item.id,
                origin=f"{origin} residual item",
                owner=_text(item.owner) or task_owner,
                disposition=_text(item.disposition),
                classification=classification,
                amendment=amendment,
                detail=_text(item.detail),
            )
        for finding in task.source_findings:
            if finding in disposed:
                continue
            recorded.setdefault(
                finding,
                FindingDisposition(
                    finding=finding,
                    origin=f"{origin} records no residual item for this source finding",
                    owner=task_owner,
                    disposition="",
                    classification=UNDISPOSED,
                ),
            )
    for objective in objectives:
        for source in objective.sources:
            for finding in source.findings:
                recorded.setdefault(
                    finding,
                    FindingDisposition(
                        finding=finding,
                        origin=f"{objective.id} source {source.source!r}",
                        owner=_text(objective.owner) or owner,
                        disposition="",
                        classification=UNDISPOSED,
                    ),
                )
    return tuple(recorded[key] for key in sorted(recorded))


def _classify_residual(
    item: planning_state.ResidualItemRecord,
) -> tuple[str, ScopeAmendment | None]:
    """Return the classification of one residual item and its amendment.

    ``rejected`` and ``bounded_deferred`` remove required scope, so they are
    valid only with an owner and a reasoned detail; ``accepted_as_bound`` and
    ``verified_no_change`` are advisory and do not change scope. Either way the
    owner must be recorded, because an unattributed bound is nobody's decision.
    """
    disposition = _text(item.disposition)
    classification = classify_disposition(disposition)
    owner = _text(item.owner)
    detail = _text(item.detail)
    if classification in (UNDISPOSED, PENDING, REQUIRED):
        return classification, None
    amendment = None
    if owner and detail:
        amendment = ScopeAmendment(
            requirement=item.id,
            actor=owner,
            authority=f"residual disposition {disposition!r}",
            rationale=detail,
        )
    if classification == ADVISORY:
        return (ADVISORY, amendment) if amendment is not None else (GATED, None)
    return GATED, amendment


# ---------------------------------------------------------------------------
# Documentation drift and the review gate
# ---------------------------------------------------------------------------


def _checker_status(
    checker: Any,
    names: Sequence[str],
) -> tuple[bool, tuple[str, ...]]:
    """Return whether ``checker`` exposes every callable in ``names``."""
    missing = tuple(name for name in names if not callable(getattr(checker, name, None)))
    return not missing, missing


def _declared(rows: Sequence[Any], root: Path) -> tuple[Any, ...]:
    """Return the declared baseline rows that apply to this checkout.

    The baseline is this repository's own declaration of the defects task ``394``
    owns. It applies to a checkout that holds the module declaring it - the
    product repository - and to no other tree, so a fixture is judged without
    exemptions and a defect it introduces is always visible. Where it applies,
    the gate uses exactly the set ``check`` uses, so the two lanes cannot
    disagree.
    """
    if not (root / DECLARING_MODULE).is_file():
        return ()
    return tuple(rows)


def _owned_roadmap_documents(root: Path) -> list[Path]:
    """Return the documents ``roadmap.py`` already checks under their own lane."""
    owned: list[Path] = []
    document = root / ROADMAP_DOC
    if document.is_file():
        owned.append(document)
    directory = root / ROADMAP_DIR
    if directory.is_dir():
        owned.extend(sorted(path for path in directory.rglob("*.md") if path.is_file()))
    return owned


def documentation_drift(
    root: Path,
    corpus: planning_state.Corpus,
    *,
    checker: Any | None = None,
) -> DocumentationDrift:
    """Return the mandatory documentation drift ``393``'s checker reports.

    The checker is the imported :mod:`planning_docs`, never a copy of its rules.
    Only ``FAIL`` findings are drift: a declared, owner-attributed baseline is
    ``WARN`` by design and is not a material finding the gate may punish. A
    missing function or a checker that raises is ``BLOCKED``; it is never read as
    "no drift".
    """
    module = planning_docs if checker is None else checker
    available, missing = _checker_status(module, DOCS_CHECKS)
    if not available:
        return DocumentationDrift(available=False, missing=missing, findings=())
    findings: list[planning_state.Finding] = []
    try:
        module.check_docs_links(
            root,
            findings,
            exclude=_owned_roadmap_documents(root),
            baseline=_declared(
                getattr(module, "KNOWN_BROKEN_ANCHORS", ()),
                root,
            ),
        )
        module.check_frontmatter(
            root,
            findings,
            baseline=_declared(
                getattr(module, "KNOWN_FRONTMATTER_GAPS", ()),
                root,
            ),
        )
        module.check_inventory(
            root,
            findings,
            baseline=_declared(
                getattr(module, "KNOWN_INVENTORY_GAPS", ()),
                root,
            ),
        )
        module.check_generated_freshness(root, findings)
        module.check_records(corpus, findings)
    except Exception as exc:  # noqa: BLE001 - a degraded checker is BLOCKED, never clean
        detail = f"{type(exc).__name__}: {exc}"
        logger.warning("documentation checker failed: %s", detail)
        return DocumentationDrift(available=False, missing=(detail,), findings=())
    return DocumentationDrift(
        available=True,
        missing=(),
        findings=tuple(
            finding
            for finding in findings
            if finding.level == planning_state.LEVEL_FAIL
        ),
    )


def _review_gate(
    root: Path,
    today: date | None,
    checker: Any | None,
) -> tuple[planning_docs.DocsAuditResult | None, tuple[str, ...]]:
    """Return ``393``'s review answer, or the checker functions that are absent."""
    module = planning_docs if checker is None else checker
    available, missing = _checker_status(module, (REVIEW_CHECK,))
    if not available:
        return None, missing
    try:
        return module.docs_audit_result(root, today), ()
    except Exception as exc:  # noqa: BLE001 - a degraded checker is BLOCKED, never clean
        detail = f"{type(exc).__name__}: {exc}"
        logger.warning("documentation review checker failed: %s", detail)
        return None, (detail,)


# ---------------------------------------------------------------------------
# The evidence table
# ---------------------------------------------------------------------------


def _evidence_index(
    objectives: Sequence[planning_state.ObjectiveRecord],
) -> dict[str, planning_state.EvidenceRecord]:
    """Return the first pinned evidence entry per criterion, from the ledger."""
    index: dict[str, planning_state.EvidenceRecord] = {}
    for objective in objectives:
        if objective.result is None:
            continue
        for entry in objective.result.evidence:
            index.setdefault(entry.criterion, entry)
    return index


def _criterion_ids(
    objectives: Sequence[planning_state.ObjectiveRecord],
) -> frozenset[str]:
    """Return every criterion id the associated objectives declare."""
    return frozenset(
        criterion.id for objective in objectives for criterion in objective.criteria
    )


def _evidence_row(
    root: Path,
    label: str,
    claim: str,
    objective_label: str,
    kind: str,
    criteria: frozenset[str],
    evidence: Mapping[str, planning_state.EvidenceRecord],
    states: str,
) -> EvidenceRow:
    """Return the table row for one requirement, or its ``BLOCKED``/``NOT RUN`` row."""
    if label not in criteria:
        return EvidenceRow(
            requirement=objective_label,
            subject=label,
            kind=kind,
            criterion=claim,
            verdict=NOT_RUN,
            code=UNPROVEN_CRITERION,
            detail=f"no objective criterion carries {label!r}, so nothing could be run",
        )
    entry = evidence.get(label)
    if entry is None:
        return EvidenceRow(
            requirement=objective_label,
            subject=label,
            kind=kind,
            criterion=claim,
            verdict=BLOCKED,
            code=UNPROVEN_CRITERION,
            detail=f"no pinned evidence exists for {label!r}; {states}",
        )
    missing = [
        name
        for name, value in (
            ("path", entry.path),
            ("revision", entry.revision),
            ("observation", entry.observed),
        )
        if not _text(value)
    ]
    if missing:
        return EvidenceRow(
            requirement=objective_label,
            subject=label,
            kind=kind,
            criterion=claim,
            path=entry.path,
            revision=entry.revision,
            observation=entry.observed,
            verdict=BLOCKED,
            code=UNPINNED_EVIDENCE,
            detail=(
                f"the evidence for {label!r} names no {', '.join(missing)}; an "
                "unpinned proof is never assumed"
            ),
        )
    if not (root / entry.path).is_file():
        return EvidenceRow(
            requirement=objective_label,
            subject=label,
            kind=kind,
            criterion=claim,
            path=entry.path,
            revision=entry.revision,
            observation=entry.observed,
            verdict=BLOCKED,
            code=UNPINNED_EVIDENCE,
            detail=f"the evidence path {entry.path!r} does not exist",
        )
    return EvidenceRow(
        requirement=objective_label,
        subject=label,
        kind=kind,
        criterion=claim,
        path=entry.path,
        revision=entry.revision,
        observation=entry.observed,
        verdict=PROVEN,
    )


def criterion_evidence_table(
    root: Path,
    milestone: planning_state.MilestoneRecord,
    objectives: Sequence[planning_state.ObjectiveRecord],
) -> tuple[EvidenceRow, ...]:
    """Return one row per ``accepts_when`` item and per mandatory criterion.

    The objective-side half is the precondition ``387`` enforces at achievement:
    one pinned ``{path, revision, observed}`` entry per mandatory criterion, read
    from the ledger and never from a task status. A criterion row and the
    ``accepts_when`` row that shares its id therefore cannot disagree.
    """
    evidence = _evidence_index(objectives)
    criteria = _criterion_ids(objectives)
    states = (
        "; ".join(f"{objective.id} is {objective.state}" for objective in objectives)
        or "no objective is bound to this milestone"
    )
    rows: list[EvidenceRow] = []
    for order, claim in enumerate(milestone.accepts_when, start=1):
        label, reading = _requirement_label(claim, order)
        rows.append(
            _evidence_row(
                root,
                label,
                reading,
                milestone.id,
                ACCEPTS_WHEN_KIND,
                criteria,
                evidence,
                states,
            )
        )
    for objective in objectives:
        for criterion in objective.criteria:
            if not criterion.mandatory:
                continue
            rows.append(
                _evidence_row(
                    root,
                    criterion.id,
                    f"{criterion.id} - {_text(criterion.statement)}",
                    objective.id,
                    CRITERION_KIND,
                    criteria,
                    evidence,
                    states,
                )
            )
    return tuple(rows)


# ---------------------------------------------------------------------------
# The gate
# ---------------------------------------------------------------------------


def _objective_blockers(
    milestone: planning_state.MilestoneRecord,
    objectives: Sequence[planning_state.ObjectiveRecord],
) -> tuple[AcceptanceBlocker, ...]:
    """Return the refusal for an active or unauthorised-deferral objective."""
    blockers: list[AcceptanceBlocker] = []
    for objective in objectives:
        if objective.state == "active":
            blockers.append(
                AcceptanceBlocker(
                    code=MANDATORY_OBJECTIVE,
                    requirement=milestone.id,
                    subject=objective.id,
                    reason="the associated mandatory objective is still active",
                    owner=_text(objective.owner) or _milestone_owner(milestone),
                )
            )
            continue
        if objective.state not in ("deferred", "rejected"):
            continue
        amendment = scope_amendment(objective.amendments)
        if amendment is not None:
            continue
        mandatory = [criterion.id for criterion in objective.criteria if criterion.mandatory]
        blockers.append(
            AcceptanceBlocker(
                code=MANDATORY_OBJECTIVE,
                requirement=milestone.id,
                subject=objective.id,
                reason=(
                    f"the objective is {objective.state} with mandatory "
                    f"criterion/criteria {', '.join(mandatory)} and no owner "
                    "scope amendment"
                ),
                owner=_text(objective.owner) or _milestone_owner(milestone),
            )
        )
    return tuple(blockers)


def _finding_blockers(
    milestone: planning_state.MilestoneRecord,
    findings: Sequence[FindingDisposition],
) -> tuple[AcceptanceBlocker, ...]:
    """Return one refusal per material finding that still blocks."""
    blockers: list[AcceptanceBlocker] = []
    for finding in findings:
        if not finding.blocks:
            continue
        if finding.classification == UNDISPOSED:
            reason = (
                f"{finding.origin} records disposition {finding.disposition!r}, "
                "which is not in the documented vocabulary"
                if finding.disposition
                else f"{finding.origin} records no disposition"
            )
        elif finding.classification == PENDING:
            reason = (
                f"{finding.origin} records {finding.disposition!r}, which leaves "
                "the owner decision open"
            )
        else:
            reason = (
                f"{finding.origin} records {finding.disposition!r} without an "
                "owner-attributed scope amendment"
            )
        blockers.append(
            AcceptanceBlocker(
                code=UNDISPOSED_FINDING,
                requirement=milestone.id,
                subject=finding.finding,
                reason=reason,
                owner=finding.owner or _milestone_owner(milestone),
            )
        )
    return tuple(blockers)


def _evidence_blockers(
    milestone: planning_state.MilestoneRecord,
    rows: Sequence[EvidenceRow],
) -> tuple[AcceptanceBlocker, ...]:
    """Return one refusal per requirement the table cannot prove."""
    blockers: list[AcceptanceBlocker] = []
    for row in rows:
        if row.verdict == PROVEN:
            continue
        code = row.code or UNPROVEN_CRITERION
        blockers.append(
            AcceptanceBlocker(
                code=code,
                requirement=milestone.id,
                subject=f"{row.subject} ({row.kind})",
                reason=row.detail,
                owner=_milestone_owner(milestone),
            )
        )
    return tuple(blockers)


def _documentation_blockers(
    milestone: planning_state.MilestoneRecord,
    drift: DocumentationDrift,
    review: planning_docs.DocsAuditResult | None,
    review_missing: tuple[str, ...],
) -> tuple[AcceptanceBlocker, ...]:
    """Return the drift and review refusals, or one ``BLOCKED`` checker refusal."""
    blockers: list[AcceptanceBlocker] = []
    missing = (*drift.missing, *review_missing)
    if missing:
        blockers.append(
            AcceptanceBlocker(
                code=DOCS_CHECKER_UNAVAILABLE,
                requirement=milestone.id,
                subject="documentation checker",
                reason=(
                    "the checker of task 393 is incomplete or degraded; absent: "
                    + ", ".join(missing)
                ),
                owner=planning_docs.PROMOTION_OWNER,
            )
        )
    for finding in drift.findings:
        blockers.append(
            AcceptanceBlocker(
                code=DOCUMENTATION_DRIFT,
                requirement=milestone.id,
                subject=finding.check,
                reason=finding.detail,
                owner=planning_docs.PROMOTION_OWNER,
            )
        )
    if review is not None:
        owner = (
            _text(review.review.owner)
            if review.review is not None and review.review.owner
            else planning_docs.REVIEW_POLICY_OWNER
        )
        for finding in review.findings:
            blockers.append(
                AcceptanceBlocker(
                    code=DOCUMENTATION_REVIEW,
                    requirement=milestone.id,
                    subject="documentation review record",
                    reason=finding.detail,
                    owner=owner,
                )
            )
    return tuple(blockers)


def _admission_blockers(
    milestone: planning_state.MilestoneRecord,
    graph: planning_graph.TaskGraph,
) -> tuple[AcceptanceBlocker, ...]:
    """Return the admission-rule refusals the objective ledger and the queue need."""
    blockers: list[AcceptanceBlocker] = []
    for objective in graph.objectives:
        refusal = admit_non_milestone_objective(objective)
        if refusal is None:
            continue
        blockers.append(
            AcceptanceBlocker(
                code=UNAUTHORISED_OBJECTIVE,
                requirement=milestone.id,
                subject=objective.id,
                reason=refusal,
                owner=_text(objective.owner) or _milestone_owner(milestone),
            )
        )
    for task in graph.milestone_tasks(milestone.id):
        refusal = classify_routine_maintenance(task)
        if refusal is None:
            continue
        blockers.append(
            AcceptanceBlocker(
                code=UNCLASSIFIED_MAINTENANCE,
                requirement=milestone.id,
                subject=task.id,
                reason=refusal,
                owner=_milestone_owner(milestone),
            )
        )
    return tuple(blockers)


def _closure_helper() -> types.ModuleType | None:
    """Return the one closure helper every task move runs, or ``None`` if absent.

    The helper ships beside the planning modules in this repository; it is loaded
    by path and cached so the gate calls the same code a task move calls rather
    than keeping a second copy of the closure rules.
    """
    if not _CLOSURE_HELPER_PATH.is_file():
        return None
    cached = sys.modules.get(_CLOSURE_HELPER_MODULE)
    if cached is not None:
        return cached
    spec = importlib.util.spec_from_file_location(
        _CLOSURE_HELPER_MODULE, _CLOSURE_HELPER_PATH
    )
    if spec is None or spec.loader is None:
        return None
    module = importlib.util.module_from_spec(spec)
    sys.modules[_CLOSURE_HELPER_MODULE] = module
    spec.loader.exec_module(module)
    return module


def _is_done_batch_parent(record: planning_state.TaskRecord) -> bool:
    """Return whether ``record`` is a batch parent that already claimed ``done``."""
    if (record.type or "").strip().lower() != planning_state.BATCH_TYPE:
        return False
    if record.closure is None or record.closure.state != "done":
        return False
    return record.source_path.startswith(".ai/tasks/done/")


def _batch_documents(
    root: Path,
    graph: planning_graph.TaskGraph,
) -> dict[str, tuple[Path, Mapping[str, object]]]:
    """Return the graph's records in the closure helper's raw document shape."""
    documents: dict[str, tuple[Path, Mapping[str, object]]] = {}
    for record in graph.tasks.values():
        path = root / record.source_path if record.source_path else root
        documents[record.id] = (path, record.model_dump(mode="python"))
    return documents


def batch_closure_findings(
    root: Path,
    graph: planning_graph.TaskGraph,
) -> Mapping[str, tuple[str, ...]]:
    """Return each ``done`` batch parent the closure helper refuses, by parent id.

    This is the one read-only cross-check the acceptance cascade gains: it loads
    the same ``closure_findings`` every task move runs and never re-implements a
    rule.  It answers only for a parent that records ``closure.state: done`` in
    ``done/``; an independent task, an open batch and a corpus with no batch
    produce nothing, so a batch-free milestone is unaffected.
    """
    parents = [
        record for record in graph.tasks.values() if _is_done_batch_parent(record)
    ]
    if not parents:
        return {}
    helper = _closure_helper()
    if helper is None:
        return {
            record.id: (
                "BATCH-VALIDATION-ARTEFACT-MISSING: the closure helper is absent at "
                f"{_CLOSURE_HELPER_PATH.as_posix()}; integrated acceptance cannot "
                "be proven",
            )
            for record in parents
        }
    documents = _batch_documents(root, graph)
    return {
        record.id: tuple(
            helper.closure_findings(documents[record.id][1], documents, root=root)
        )
        for record in parents
    }


def _batch_blockers(
    milestone: planning_state.MilestoneRecord,
    graph: planning_graph.TaskGraph,
    refusals: Mapping[str, tuple[str, ...]],
) -> tuple[AcceptanceBlocker, ...]:
    """Return one refusal per done batch parent of the milestone that fails."""
    owned = {task.id for task in graph.milestone_tasks(milestone.id)}
    blockers: list[AcceptanceBlocker] = []
    for parent_id in sorted(refusals):
        if parent_id not in owned:
            continue
        problems = refusals[parent_id]
        if not problems:
            continue
        blockers.append(
            AcceptanceBlocker(
                code=BATCH_ACCEPTANCE,
                requirement=milestone.id,
                subject=parent_id,
                reason=(
                    "the done batch parent does not satisfy integrated acceptance: "
                    + "; ".join(problems)
                ),
                owner="validator",
            )
        )
    return tuple(blockers)


def milestone_accept_check(
    root: Path,
    milestone_id: str,
    *,
    today: date | None = None,
    docs_checker: Any | None = None,
) -> MilestoneAcceptance:
    """Answer whether ``milestone_id`` may be accepted, and with exactly which evidence.

    The function is read-only by construction: it loads the corpus, derives the
    graph, reads the ledger's pinned evidence and delegates every documentation
    fact to ``393``. It acquires no lock, writes no journal and mutates no file.
    The blocker list is the answer; an empty list is a permission, never an
    acceptance.
    """
    identifier = _text(milestone_id)
    corpus = planning_state.load_corpus(root)
    graph = planning_graph.build_graph(corpus)
    milestone = graph.milestones.get(identifier)
    if milestone is None:
        blocker = AcceptanceBlocker(
            code=UNKNOWN_MILESTONE,
            requirement=identifier or "<none>",
            subject="the registry",
            reason="no milestone row carries this id",
            owner="maintainer",
        )
        return MilestoneAcceptance(identifier, (blocker,), ())

    objectives = tuple(
        objective
        for objective in graph.objectives
        if _text(objective.milestone) == milestone.id
    )
    evidence = criterion_evidence_table(root, milestone, objectives)
    findings = undisposed_findings(
        milestone,
        graph.milestone_tasks(milestone.id),
        objectives,
    )
    drift = documentation_drift(root, corpus, checker=docs_checker)
    review, review_missing = _review_gate(root, today or _today(), docs_checker)
    batch_refusals = batch_closure_findings(root, graph)

    blockers = [
        *_objective_blockers(milestone, objectives),
        *_finding_blockers(milestone, findings),
        *_evidence_blockers(milestone, evidence),
        *_documentation_blockers(milestone, drift, review, review_missing),
        *_admission_blockers(milestone, graph),
        *_batch_blockers(milestone, graph, batch_refusals),
    ]
    amendments = [
        amendment
        for objective in objectives
        if objective.state in ("deferred", "rejected")
        for amendment in (scope_amendment(objective.amendments),)
        if amendment is not None
    ]
    amendments.extend(
        finding.amendment
        for finding in findings
        if finding.classification == GATED and finding.amendment is not None
    )
    return MilestoneAcceptance(
        milestone=milestone.id,
        blockers=tuple(blockers),
        evidence=evidence,
        amendments=tuple(amendments),
        findings=findings,
    )
