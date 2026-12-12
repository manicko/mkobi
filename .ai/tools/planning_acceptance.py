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

Every criterion row is judged on its **effective text** - the admitted
``statement`` when no approved replacement exists, otherwise the last approved
replacement - which is derived once by ``planning_state`` and never re-derived
here. When the admitted and the effective text differ, the row prints both in a
sub-line under the six published cells, with the amendment's classification and
the authority it records. The approval itself is checked against
:func:`authority_policy`, the one matrix the ``amend`` CLI of task ``420``
consumes instead of restating it.

The evidence table is the objective-side precondition shared with ``387``: one
pinned ``{path, revision, observed}`` entry per mandatory criterion, read from
the ledger's ``result.evidence`` and never from a task status. A task that is
``done`` proves nothing here. The same table carries one row per ``accepts_when``
item, so ``396`` records a verdict per claim rather than one bundled row.

The eight refusals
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
``unauthorised-amendment``
    A criterion whose effective text comes from an approved replacement that the
    authority policy does not allow: a ``weakens`` approved by anyone but the
    maintainer, a ``clarifies``/``strengthens`` approved by a role that may not
    approve it, or a replacement that records no authority at all. The record's
    ``authority`` names the instrument - a decision register row such as ``EB-1``
    is one - and its ``approved_by`` names the approving role the matrix decides
    on. The refusal names the criterion and the role the record carries, and never
    credits a change nobody was entitled to approve. The typed loader of task
    ``416`` refuses the same shape at admission; this is the gate's own answer at
    the layer that decides whether the milestone may close.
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
``claim-reference``
    An ``accepts_when`` claim that is not a well-formed reference to one objective
    criterion of an objective bound to the same milestone: a legacy free text, a
    YAML mapping, a mislabelled claim, or a reference to an unknown objective or
    criterion. The row keeps the claim's id and prints the referenced criterion's
    effective text; the refusal names the milestone, the position and the broken
    target. A claim the gate cannot resolve is never printed as a mapping repr,
    degraded to a positional ``item-N`` id, or passed because nobody tried.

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
from types import MappingProxyType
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
#: The proof exists but no longer binds the effective text, because the criterion
#: was amended after it was recorded. A gate refusal and a ``check`` warning.
STALE_EVIDENCE = "stale-evidence"
#: The effective text comes from a replacement the authority policy does not let
#: its recorded approver make. A gate refusal, distinct from the loader's finding.
UNAUTHORISED_AMENDMENT = "unauthorised-amendment"
DOCUMENTATION_DRIFT = "documentation-drift"
DOCS_CHECKER_UNAVAILABLE = "docs-checker-unavailable"
DOCUMENTATION_REVIEW = "documentation-review"
UNAUTHORISED_OBJECTIVE = "unauthorised-objective"
UNCLASSIFIED_MAINTENANCE = "unclassified-maintenance"
UNKNOWN_MILESTONE = "unknown-milestone"
BATCH_ACCEPTANCE = "batch-acceptance"
#: An ``accepts_when`` claim that is not a well-formed reference to one objective
#: criterion bound to the same milestone. A gate refusal and a ``check`` warning.
CLAIM_REFERENCE = "claim-reference"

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
    STALE_EVIDENCE: (
        "append a revalidated evidence row carrying the current effective "
        "criterion fingerprint; a prior proof never satisfies an amended "
        "criterion"
    ),
    UNAUTHORISED_AMENDMENT: (
        "obtain the approval the authority policy allows and record it, or "
        "record the truthful classification; an authority nobody recorded never "
        "approved a criterion"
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
    CLAIM_REFERENCE: (
        "rewrite the claim as 'Cn · OBJ-NNN/Cn - <handle>' naming a criterion of "
        "an objective bound to this milestone; a claim nobody resolved is never "
        "passed"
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

#: What may approve an amendment, by classification and change class (``AM-1``).
#: A planner proposes; a validator may approve a clarification or a strengthening
#: inside the approved scope; only a maintainer may approve a weakening, a change
#: of product intent, an expansion of mandatory scope or the removal of an
#: obligation. The matrix lives here once: the gate reads it and the ``amend``
#: CLI of task ``420`` consumes the same export instead of restating it.
INSIDE_SCOPE = "inside-approved-scope"
PRODUCT_INTENT = "product-intent"
MANDATORY_SCOPE = "mandatory-scope-expansion"
OBLIGATION_REMOVAL = "obligation-removal"
#: The row that applies to a change class the classification does not narrow.
ANY_CLASSIFICATION = "*"
CLARIFIES = "clarifies"
STRENGTHENS = "strengthens"
WEAKENS = "weakens"

#: The role that writes a proposal. Approval is a different act, checked by
#: :func:`may_approve`; a proposal is never an acceptance.
PROPOSER_ROLES = frozenset({"planner"})

#: The product authority above the validator and the maintainer. A ruling it
#: issues is the approval (``EB-1`` is one), so it may approve a clarification or
#: a strengthening inside the approved scope. Every class ``AM-1`` reserves to
#: the maintainer - a weakening, a change of product intent, an expansion of
#: mandatory scope and the removal of an obligation - stays reserved to the
#: maintainer, so listing the role cannot lower the bar for those.
PRODUCT_OWNER = "product-owner"

_AUTHORITY_POLICY: Mapping[tuple[str, str], frozenset[str]] = MappingProxyType(
    {
        (CLARIFIES, INSIDE_SCOPE): frozenset(
            {"validator", "maintainer", PRODUCT_OWNER}
        ),
        (STRENGTHENS, INSIDE_SCOPE): frozenset(
            {"validator", "maintainer", PRODUCT_OWNER}
        ),
        (WEAKENS, INSIDE_SCOPE): frozenset({"maintainer"}),
        (ANY_CLASSIFICATION, PRODUCT_INTENT): frozenset({"maintainer"}),
        (ANY_CLASSIFICATION, MANDATORY_SCOPE): frozenset({"maintainer"}),
        (ANY_CLASSIFICATION, OBLIGATION_REMOVAL): frozenset({"maintainer"}),
    }
)


def authority_policy() -> Mapping[tuple[str, str], frozenset[str]]:
    """Return the one authority matrix: what each role may approve.

    The key is ``(classification, change_class)``; :data:`ANY_CLASSIFICATION`
    stands for every classification a change class does not distinguish. The
    value is the set of roles that may approve that pair, and
    :data:`PROPOSER_ROLES` names the role that writes the proposal. A caller asks
    :func:`may_approve` rather than reading the mapping, so an unrecorded
    combination is a refusal rather than a silent pass.

    Task ``420``'s ``amend`` CLI consumes this export. It is the seam that keeps
    one matrix: a second copy anywhere else is the defect this function forbids.
    """
    return _AUTHORITY_POLICY


def may_approve(classification: str, change_class: str, role: str) -> str | None:
    """Return why ``role`` may not approve the change, or ``None`` when it may.

    The exact ``(classification, change_class)`` row wins; otherwise the ``any``
    classification row applies. A change class the policy does not name is
    refused rather than assumed approvable, because an unclassified change is
    exactly the one nobody has decided who may make.
    """
    named = _text(classification).lower()
    change = _text(change_class).lower()
    approver = _text(role).lower()
    allowed = _AUTHORITY_POLICY.get((named, change))
    if allowed is None:
        allowed = _AUTHORITY_POLICY.get((ANY_CLASSIFICATION, change))
    if allowed is None:
        return (
            f"{change_class!r} is not a change class the authority policy names; "
            "only a classification and change class the policy records may be "
            "approved"
        )
    if approver in allowed:
        return None
    return (
        f"a {classification!r} {change_class} change is approved by "
        f"{' or '.join(sorted(allowed))}, not {role!r}"
    )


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

#: The one accepted claim shape: ``Cn · OBJ-NNN/Cn - <handle>``. The label names
#: the claim, the qualified identity names the criterion the claim represents, and
#: the handle is a short stable label that never reproduces the criterion's text.
_CLAIM_REFERENCE = re.compile(
    r"^(?P<label>C\d{1,3}) · (?P<objective>OBJ-\d{3})/(?P<criterion>C\d{1,3})"
    r" - (?P<handle>\S(?:.*\S)?)$"
)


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
    """One row of the acceptance table: a requirement, its evidence and a verdict.

    The six published cells never grow: a criterion whose admitted and effective
    text differ carries the pair in :attr:`amendment_line`, a sub-line under the
    row, so the header task ``396`` quotes stays the same six columns.
    """

    requirement: str
    subject: str
    kind: str
    criterion: str
    qualified: str = ""
    path: str = ""
    revision: str = ""
    observation: str = ""
    verdict: str = BLOCKED
    code: str = ""
    detail: str = ""
    admitted: str = ""
    effective: str = ""
    classification: str = ""
    authority: str = ""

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

    @property
    def amended(self) -> bool:
        """Return whether the effective text differs from the admitted text."""
        return bool(self.effective) and self.effective != self.admitted

    @property
    def amendment_line(self) -> str:
        """Return the admitted/effective sub-line, or ``""`` when they agree."""
        if not self.amended:
            return ""
        return (
            f"amended: {self.qualified or self.subject} admitted "
            f"\"{_cell(self.admitted)}\" -> effective \"{_cell(self.effective)}\" "
            f"({self.classification or 'unclassified'}, authority "
            f"{self.authority or '<none>'})"
        )


@dataclass(frozen=True)
class ScopeAmendment:
    """One attributable owner amendment that changes the required scope.

    Every fact is the one the record holds. A scope authorisation records the
    actor, the date and the field it authorises; a criterion replacement records
    the classification and the authority that approved it. An authority is never
    synthesised: when the kind has none, the quote says what was recorded and
    nothing else.
    """

    requirement: str
    actor: str
    authority: str
    rationale: str
    date: str = ""
    field: str = ""
    classification: str = ""

    @property
    def quote(self) -> str:
        """Return the verbatim line the report carries for this amendment."""
        if self.classification:
            return (
                f"{self.requirement} amended by {self.actor!r} on "
                f"{self.date or '<undated>'} ({self.classification}, authority "
                f"{self.authority or '<none>'}): \"{self.rationale}\""
            )
        if self.field:
            return (
                f"{self.requirement} scope amended by {self.actor!r} on "
                f"{self.date or '<undated>'} (field {self.field}): "
                f"\"{self.rationale}\""
            )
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
        for row in self.evidence:
            lines.append(row.line)
            if row.amended:
                lines.append(row.amendment_line)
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


def _is_replacement(entry: Any) -> bool:
    """Return whether one amendment entry replaces a criterion's text."""
    if bool(getattr(entry, "is_replacement", False)):
        return True
    return _text(getattr(entry, "kind", "")).lower() == "replacement"


def _criterion_mention(criterion: str) -> re.Pattern[str]:
    """Return the pattern that matches one criterion id as a whole token.

    The id is matched with non-alphanumeric boundaries so ``C1`` never matches
    inside ``C10`` and ``OBJ-001/C1`` does match: a scope authorisation names the
    specific criterion, and a near miss is not a naming.
    """
    return re.compile(rf"(?<![A-Za-z0-9]){re.escape(criterion)}(?![A-Za-z0-9])")


def scope_amendment(
    amendments: Sequence[Any],
    criterion: str | None = None,
) -> ScopeAmendment | None:
    """Return the owner amendment that authorises a reduction of ``criterion``.

    A scope authorisation is a non-replacement entry whose ``field`` the contract
    protects and whose rationale names the exact criterion it covers: the ruling
    requires the authorisation to name the specific criterion, so a generic
    "scope" rationale clears nothing and an amendment that names no criterion
    authorises no requirement. The quote carries only what the record holds - the
    recorded actor, date and field - never a synthesised "<date> amendment to
    <field>" authority.
    """
    wanted = _text(criterion)
    if not wanted:
        return None
    pattern = _criterion_mention(wanted)
    for entry in amendments:
        kind = _text(getattr(entry, "kind", "")).lower()
        if _is_replacement(entry) or (kind and kind not in ("scope", "waiver")):
            continue
        field = _text(getattr(entry, "field", "")).lower()
        if field not in AMENDMENT_SCOPE_FIELDS:
            continue
        rationale = _text(getattr(entry, "rationale", ""))
        if pattern.search(rationale) is None:
            continue
        return ScopeAmendment(
            requirement=wanted,
            actor=_text(getattr(entry, "actor", "")) or "<unattributed>",
            authority="",
            rationale=rationale,
            date=_text(getattr(entry, "date", "")),
            field=field,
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


def _qualified(objective_id: str, criterion_id: str) -> str:
    """Return the objective-qualified identity of one criterion (``OBJ-NNN/Cn``)."""
    return f"{objective_id}/{criterion_id}"


@dataclass(frozen=True)
class _BoundCriterion:
    """One criterion of one bound objective, identified by its qualified id."""

    qualified: str
    objective: planning_state.ObjectiveRecord
    criterion: planning_state.CriterionRecord


@dataclass(frozen=True)
class _Resolution:
    """What a requirement label resolves to: a criterion, an ambiguity, or nothing.

    ``target`` is set only when the label names exactly one bound criterion.
    ``ambiguous`` lists the objectives that declare a bare id which cannot be
    disambiguated, so the row can be refused with the objectives named rather
    than a guess.
    """

    subject: str
    target: _BoundCriterion | None = None
    ambiguous: tuple[str, ...] = ()


def _evidence_index(
    objectives: Sequence[planning_state.ObjectiveRecord],
) -> dict[str, tuple[planning_state.EvidenceRecord, ...]]:
    """Return every evidence row per qualified criterion, in ledger order.

    The key is ``OBJ-NNN/Cn``, never the bare ``Cn``: ``TRR-01`` binds four
    objectives that each declare ``C1`` and ``TRR-02`` three, so a bare key
    would let one objective's proof satisfy another's criterion. Every row is
    kept rather than the first, so a revalidation appended beside a stale row is
    never shadowed by it.
    """
    index: dict[str, list[planning_state.EvidenceRecord]] = {}
    for objective in objectives:
        if objective.result is None:
            continue
        for entry in objective.result.evidence:
            index.setdefault(
                _qualified(objective.id, entry.criterion), []
            ).append(entry)
    return {key: tuple(rows) for key, rows in index.items()}


def _criterion_ids(
    objectives: Sequence[planning_state.ObjectiveRecord],
) -> dict[str, _BoundCriterion]:
    """Return every criterion the bound objectives declare, keyed by its qualified id.

    The qualified identity is the only key a proof may be matched on, because a
    criterion id is unique only inside its objective.
    """
    return {
        _qualified(objective.id, criterion.id): _BoundCriterion(
            qualified=_qualified(objective.id, criterion.id),
            objective=objective,
            criterion=criterion,
        )
        for objective in objectives
        for criterion in objective.criteria
    }


def _resolve_label(
    label: str,
    criteria: Mapping[str, _BoundCriterion],
) -> _Resolution:
    """Resolve one requirement label without guessing across objectives.

    A qualified id (``OBJ-006/C1``) names exactly one criterion. A bare id
    (``C1``) resolves only when exactly one bound objective declares it; when two
    or more do, it is ambiguous and the caller refuses it with the objectives
    named, because a bare id cannot say which objective's proof it means.
    """
    if "/" in label:
        return _Resolution(subject=label, target=criteria.get(label))
    matches = [item for item in criteria.values() if item.criterion.id == label]
    if not matches:
        return _Resolution(subject=label)
    if len(matches) > 1:
        return _Resolution(
            subject=label,
            ambiguous=tuple(sorted({item.objective.id for item in matches})),
        )
    return _Resolution(subject=label, target=matches[0])


@dataclass(frozen=True)
class ClaimReference:
    """One acceptance claim resolved as a reference to an objective criterion.

    A well-formed reference keeps its label as the claim's requirement name and
    names exactly one bound criterion in ``target``; the criterion's effective
    text is then what the row prints. A claim that is not a reference, or one
    whose target is unknown, unbound or mislabelled, carries the refusal in
    ``problem`` and no target, so the caller blocks it instead of printing a
    mapping repr, degrading it to ``item-N`` or passing it by omission.
    """

    label: str = ""
    handle: str = ""
    qualified: str = ""
    target: _BoundCriterion | None = None
    problem: str = ""


def _is_stringified_collection(text: str) -> bool:
    """Return whether ``text`` is a mapping or a list the loader turned into a repr."""
    stripped = text.strip()
    return stripped.startswith(("{", "[")) and stripped.endswith(("}", "]"))


def resolve_claim_reference(
    claim: object,
    milestone: str,
    position: int,
    criteria: Mapping[str, _BoundCriterion],
) -> ClaimReference:
    """Resolve one ``accepts_when`` claim to the criterion it references.

    The registry's only accepted shape is ``Cn · OBJ-NNN/Cn - <handle>``: the
    claim's own id, the qualified identity of the objective criterion it
    represents, and a short stable handle that never reproduces that criterion's
    text. The label must agree with the criterion it names, because a claim whose
    id disagrees with its reference is ambiguous about what it obliges.

    Anything else is refused with the milestone, the position and the broken
    target named: a claim is never ``str()``-ed into a mapping repr, never
    collapsed to a positional id, and never passed because nothing resolved it.
    """
    if not isinstance(claim, str):
        return ClaimReference(
            problem=(
                f"the claim at position {position} of {milestone} is a "
                f"{type(claim).__name__}, not a 'Cn · OBJ-NNN/Cn - <handle>' "
                "reference, so it is unreadable rather than proven"
            )
        )
    collapsed = _text(claim)
    if _is_stringified_collection(collapsed):
        return ClaimReference(
            problem=(
                f"the claim at position {position} of {milestone} is a "
                "stringified collection rather than text: its content survives no "
                "reader, because the loader converted a mapping or a list to its "
                "own repr"
            )
        )
    match = _CLAIM_REFERENCE.match(collapsed)
    if match is None:
        return ClaimReference(
            problem=(
                f"the claim at position {position} of {milestone} reads "
                f"{collapsed!r}, which is not a 'Cn · OBJ-NNN/Cn - <handle>' "
                "reference"
            )
        )
    label = match.group("label")
    qualified = f"{match.group('objective')}/{match.group('criterion')}"
    handle = match.group("handle")
    if label != match.group("criterion"):
        return ClaimReference(
            label=label,
            handle=handle,
            qualified=qualified,
            problem=(
                f"the claim at position {position} of {milestone} is labelled "
                f"{label} but references {qualified}, so it does not say what "
                "it obliges"
            ),
        )
    resolution = _resolve_label(qualified, criteria)
    if resolution.target is None:
        return ClaimReference(
            label=label,
            handle=handle,
            qualified=qualified,
            problem=(
                f"the claim at position {position} of {milestone} references "
                f"{qualified}, which no objective bound to {milestone} declares"
            ),
        )
    return ClaimReference(
        label=label,
        handle=handle,
        qualified=qualified,
        target=resolution.target,
    )


def _evidence_is_stale(
    entry: planning_state.EvidenceRecord,
    effective: planning_state.CriterionText,
) -> bool:
    """Return whether one recorded proof no longer binds the effective text."""
    if entry.criterion_fingerprint is None:
        return effective.amended
    return entry.criterion_fingerprint != effective.fingerprint


def _unpinned_detail(
    root: Path,
    entry: planning_state.EvidenceRecord,
    qualified: str,
) -> str | None:
    """Return why a proof is unpinned or missing, or ``None`` when it is sound."""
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
        return (
            f"the evidence for {qualified!r} names no {', '.join(missing)}; an "
            "unpinned proof is never assumed"
        )
    if not (root / entry.path).is_file():
        return f"the evidence path {entry.path!r} does not exist"
    return None


def _stale_detail(
    target: _BoundCriterion,
    effective: planning_state.CriterionText,
    entry: planning_state.EvidenceRecord,
) -> str:
    """Return the stale-evidence reason, naming the amendment that invalidated it."""
    carried = entry.criterion_fingerprint or "no fingerprint"
    invalidated = ""
    if effective.replacements:
        last = effective.replacements[-1]
        invalidated = (
            " The effective text was set by the amendment by "
            f"{_text(last.actor)!r} on {_text(last.date) or '<undated>'} "
            f"({_text(last.classification) or 'unclassified'}, authority "
            f"{_text(last.authority) or '<none>'}), which invalidated the row."
        )
    return (
        f"the evidence for {target.qualified!r} does not prove the current "
        f"effective text of {target.criterion.id!r}: admitted "
        f"{effective.admitted!r}, effective {effective.effective!r} (fingerprint "
        f"{effective.fingerprint}), the row carries {carried}; prior evidence "
        f"never satisfies an amended criterion.{invalidated} - next: append a "
        "revalidated evidence row carrying the current fingerprint"
    )


def _amendment_trail(effective: planning_state.CriterionText) -> dict[str, str]:
    """Return the admitted/effective pair and the approval that produced it.

    The four values are the ``EvidenceRow`` fields that make the sub-line, kept
    empty when no approved replacement is in force so a row on an unchanged
    criterion renders exactly as it does today.
    """
    if not effective.amended:
        return {}
    last = effective.replacements[-1]
    return {
        "admitted": effective.admitted,
        "effective": effective.effective,
        "classification": _text(last.classification),
        "authority": _text(last.authority),
    }


def _evidence_row(
    root: Path,
    resolution: _Resolution,
    reading: str,
    requirement: str,
    kind: str,
    evidence: Mapping[str, tuple[planning_state.EvidenceRecord, ...]],
    states: str,
    *,
    criterion_text: planning_state.CriterionText | None = None,
) -> EvidenceRow:
    """Return the table row for one requirement, or its refused row.

    The lookup is on the qualified identity and the verdict prefers a row whose
    fingerprint matches the effective text; a stale row never shadows a matching
    one and never proves anything by itself. ``criterion_text`` is the effective
    text the caller already derived for a criterion row, so the derivation runs
    once per requirement and the row and its verdict cannot disagree.
    """
    if resolution.ambiguous:
        listed = ", ".join(resolution.ambiguous)
        return EvidenceRow(
            requirement=requirement,
            subject=resolution.subject,
            kind=kind,
            criterion=reading,
            verdict=BLOCKED,
            code=UNPROVEN_CRITERION,
            detail=(
                f"the bare criterion id {resolution.subject!r} is declared by "
                f"{listed}, so it cannot prove one objective's criterion - next: "
                f"name the objective as OBJ-NNN/{resolution.subject}"
            ),
        )
    target = resolution.target
    if target is None:
        return EvidenceRow(
            requirement=requirement,
            subject=resolution.subject,
            kind=kind,
            criterion=reading,
            verdict=NOT_RUN,
            code=UNPROVEN_CRITERION,
            detail=(
                f"no objective criterion carries {resolution.subject!r}, so "
                "nothing could be run"
            ),
        )
    effective = (
        criterion_text
        if criterion_text is not None
        else target.objective.effective_criterion(target.criterion.id)
    )
    trail = _amendment_trail(effective)
    rows = evidence.get(target.qualified, ())
    if not rows:
        return EvidenceRow(
            requirement=requirement,
            subject=resolution.subject,
            qualified=target.qualified,
            kind=kind,
            criterion=reading,
            verdict=BLOCKED,
            code=UNPROVEN_CRITERION,
            detail=f"no pinned evidence exists for {target.qualified!r}; {states}",
            **trail,
        )
    fresh = [row for row in rows if not _evidence_is_stale(row, effective)]
    stale = [row for row in rows if _evidence_is_stale(row, effective)]
    for row in fresh:
        if _unpinned_detail(root, row, target.qualified) is None:
            return EvidenceRow(
                requirement=requirement,
                subject=resolution.subject,
                qualified=target.qualified,
                kind=kind,
                criterion=reading,
                path=row.path,
                revision=row.revision,
                observation=row.observed,
                verdict=PROVEN,
                **trail,
            )
    if fresh:
        row = fresh[0]
        return EvidenceRow(
            requirement=requirement,
            subject=resolution.subject,
            qualified=target.qualified,
            kind=kind,
            criterion=reading,
            path=row.path,
            revision=row.revision,
            observation=row.observed,
            verdict=BLOCKED,
            code=UNPINNED_EVIDENCE,
            detail=_unpinned_detail(root, row, target.qualified) or "",
            **trail,
        )
    row = stale[0]
    return EvidenceRow(
        requirement=requirement,
        subject=resolution.subject,
        qualified=target.qualified,
        kind=kind,
        criterion=reading,
        path=row.path,
        revision=row.revision,
        observation=row.observed,
        verdict=BLOCKED,
        code=STALE_EVIDENCE,
        detail=_stale_detail(target, effective, row),
        **trail,
    )


def criterion_evidence_table(
    root: Path,
    milestone: planning_state.MilestoneRecord,
    objectives: Sequence[planning_state.ObjectiveRecord],
) -> tuple[EvidenceRow, ...]:
    """Return one row per ``accepts_when`` item and per mandatory criterion.

    The objective-side half is the precondition ``387`` enforces at achievement:
    one pinned ``{path, revision, observed}`` entry per mandatory criterion,
    read from the ledger and never from a task status. Each row is matched on
    the objective-qualified identity and its fingerprint, so a criterion row and
    the ``accepts_when`` row that resolve to it cannot disagree.

    The claim-side half resolves each claim through
    :func:`resolve_claim_reference` and prints the referenced criterion's
    effective text under the claim's own id. A claim that does not resolve to
    exactly one bound criterion is a ``BLOCKED`` ``claim-reference`` row naming
    the milestone, the position and the broken target.
    """
    evidence = _evidence_index(objectives)
    criteria = _criterion_ids(objectives)
    states = (
        "; ".join(f"{objective.id} is {objective.state}" for objective in objectives)
        or "no objective is bound to this milestone"
    )
    rows: list[EvidenceRow] = []
    for order, claim in enumerate(milestone.accepts_when, start=1):
        reference = resolve_claim_reference(claim, milestone.id, order, criteria)
        if reference.target is None:
            rows.append(
                EvidenceRow(
                    requirement=milestone.id,
                    subject=reference.label or f"item-{order}",
                    kind=ACCEPTS_WHEN_KIND,
                    criterion=reference.handle or "-",
                    verdict=BLOCKED,
                    code=CLAIM_REFERENCE,
                    detail=(
                        f"{reference.problem}; next: {BLOCKER_CODES[CLAIM_REFERENCE]}"
                    ),
                )
            )
            continue
        effective = reference.target.objective.effective_criterion(
            reference.target.criterion.id
        )
        rows.append(
            _evidence_row(
                root,
                _Resolution(subject=reference.label, target=reference.target),
                f"{reference.label} - {_text(effective.effective)}",
                milestone.id,
                ACCEPTS_WHEN_KIND,
                evidence,
                states,
                criterion_text=effective,
            )
        )
    for objective in objectives:
        for criterion in objective.criteria:
            if not criterion.mandatory:
                continue
            text = objective.effective_criterion(criterion.id)
            target = _BoundCriterion(
                qualified=_qualified(objective.id, criterion.id),
                objective=objective,
                criterion=criterion,
            )
            rows.append(
                _evidence_row(
                    root,
                    _Resolution(subject=criterion.id, target=target),
                    f"{criterion.id} - {_text(text.effective)}",
                    objective.id,
                    CRITERION_KIND,
                    evidence,
                    states,
                    criterion_text=text,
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
        mandatory = [
            criterion.id for criterion in objective.criteria if criterion.mandatory
        ]
        uncovered = [
            criterion_id
            for criterion_id in mandatory
            if scope_amendment(objective.amendments, criterion_id) is None
        ]
        if not uncovered:
            continue
        blockers.append(
            AcceptanceBlocker(
                code=MANDATORY_OBJECTIVE,
                requirement=milestone.id,
                subject=objective.id,
                reason=(
                    f"the objective is {objective.state} with mandatory "
                    f"criterion/criteria {', '.join(mandatory)} and no owner "
                    f"scope amendment naming {', '.join(uncovered)}"
                ),
                owner=_text(objective.owner) or _milestone_owner(milestone),
            )
        )
    return tuple(blockers)


def amendment_authority_refusals(objective: Any) -> tuple[str, ...]:
    """Return each replacement in force whose recorded approval the policy refuses.

    The typed loader of task ``416`` already refuses a record that mixes the two
    amendment meanings or claims a weakening without the maintainer. This is the
    gate's own answer, at the layer that decides whether a milestone may close: an
    acceptance may not rest on a change nobody was entitled to approve, even if
    the record reached the ledger by a path the loader does not own. It is a
    distinct refusal code, not a copy of a schema finding.

    ``authority`` names the instrument that approved the change - a decision
    register row such as ``EB-1`` is one - and ``approved_by`` names the role that
    approved it, exactly as ``AM-1`` separates the facts. The role is what the
    matrix decides on; a record that names no authority at all is refused before
    the role is asked, because an approval nobody recorded never approved a
    criterion.
    """
    refusals: list[str] = []
    for criterion in objective.criteria:
        effective = objective.effective_criterion(criterion.id)
        qualified = _qualified(objective.id, criterion.id)
        for amendment in effective.replacements:
            recorded = _text(amendment.authority)
            classification = _text(amendment.classification)
            if not recorded:
                refusals.append(
                    f"{qualified}: the {classification or 'unclassified'} "
                    "replacement in force records no authority; an approval "
                    "nobody recorded never approved a criterion"
                )
                continue
            approver = _text(amendment.approved_by) or recorded
            refusal = may_approve(classification, INSIDE_SCOPE, approver)
            if refusal is not None:
                refusals.append(f"{qualified}: {refusal}")
    return tuple(refusals)


def _authority_blockers(
    milestone: planning_state.MilestoneRecord,
    objectives: Sequence[planning_state.ObjectiveRecord],
) -> tuple[AcceptanceBlocker, ...]:
    """Return one refusal per amendment in force that the authority policy refuses."""
    blockers: list[AcceptanceBlocker] = []
    for objective in objectives:
        for reason in amendment_authority_refusals(objective):
            blockers.append(
                AcceptanceBlocker(
                    code=UNAUTHORISED_AMENDMENT,
                    requirement=milestone.id,
                    subject=objective.id,
                    reason=reason,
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
                subject=f"{row.qualified or row.subject} ({row.kind})",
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
        *_authority_blockers(milestone, objectives),
        *_documentation_blockers(milestone, drift, review, review_missing),
        *_admission_blockers(milestone, graph),
        *_batch_blockers(milestone, graph, batch_refusals),
    ]
    amendments = [
        amendment
        for objective in objectives
        if objective.state in ("deferred", "rejected")
        for criterion in objective.criteria
        if criterion.mandatory
        for amendment in (scope_amendment(objective.amendments, criterion.id),)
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
