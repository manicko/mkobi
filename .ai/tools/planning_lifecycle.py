"""Objective admission and the five lifecycle transitions.

``.ai/objectives.yaml`` is the only objective state, and :mod:`planning_state`
is the model that refuses a record off its canonical shape. This module is the
one *writer* of that ledger: ``admit``, ``achieve``, ``defer``, ``reject``,
``supersede``, ``reopen`` and ``amend`` each validate before they write, refuse
with a stable code and an actionable message, and hand the result to
:mod:`planning_write` as one recoverable transaction.

The transition table
--------------------
==========================  =================  ==============
verb                        from               to
==========================  =================  ==============
``admit``                   (absent)           ``active``
``achieve``                 ``active``         ``achieved``
``defer``                   ``active``         ``deferred``
``reject``                  ``active``         ``rejected``
``supersede``               ``active``         ``superseded``
``reopen``                  ``deferred`` /     ``active``
                            ``rejected`` /
                            ``achieved``
``amend``                   any                unchanged
==========================  =================  ==============

Two invariants the functions enforce rather than assume:

* **Achievement never follows task completion.** ``achieve_objective`` never
  reads the task queue. It requires one pinned evidence entry per *mandatory*
  criterion, so an objective whose every task is closed and whose criteria are
  unproven is refused by name. No task status is an input to the decision.
* **No self-acceptance.** A decider must be an independent ``validator`` or the
  ``maintainer``, and the objective's own ``owner`` is refused as the decider of
  its achievement.

Append-only fields
------------------
``statement``, ``owner``, ``milestone``, ``milestone_authorisation``, ``kind``,
``maintenance_justification``, ``scope``, ``criteria`` and ``sources`` are
written at admission and never rewritten. An amendment *appends* an attributed
``{actor, date, rationale, field}`` record; it never replaces a recorded value,
and it is the documented path for the one append the contract allows - attaching
a discovered finding to a source the objective already declares (scenario A01).
A request to replace any recorded value is refused as ``protected-field``.

A criterion replacement is a different kind of amendment (``AM-1``): the planner
*proposes* it with ``state: proposed`` and the criterion, the complete new text,
the classification and the authority instrument, and an authority the policy
names *approves* it with ``state: approved``, ``approved_by`` and ``approved_at``.
The admitted ``statement`` is never rewritten; :meth:`ObjectiveRecord
.effective_criterion` derives the text in force from the approved history. Who
may approve is asked of the one policy :mod:`planning_acceptance` re-exports from
the leaf :mod:`planning_authority`, the same matrix the loader and the acceptance
gate read, so the write path and the gate cannot disagree. A proposer never
approves its own proposal, an approval needs the proposal it approves, and an
``achieved`` objective is refused until it is reopened and the affected criterion
revalidated.

Planning and applying are separate
----------------------------------
Every function returns a :class:`Transition` and performs no write, so the CLI
can print the exact diff before ``--apply``. :func:`apply_transition` sends it
through :mod:`planning_write` under the writer lock, and a repeated identical
transition is a no-op because nothing is written when the rendered ledger is
byte-identical.
"""

from __future__ import annotations

import difflib
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

import planning_state
import planning_write
import yaml
from pydantic import ValidationError

# ---------------------------------------------------------------------------
# Vocabulary
# ---------------------------------------------------------------------------

#: The five objective states, re-exported from the canonical model.
OBJECTIVE_STATES = planning_state.OBJECTIVE_STATES

#: The roles that may decide a lifecycle transition. An implementor reports
#: evidence; it never writes an outcome.
DECIDER_ROLES = frozenset({"validator", "maintainer"})

#: The fields an amendment records but never rewrites.
PROTECTED_FIELDS = frozenset({
    "statement",
    "owner",
    "milestone",
    "milestone_authorisation",
    "kind",
    "maintenance_justification",
    "scope",
    "criteria",
    "sources",
})

#: Every refusal this module can raise, with the input that clears it. The code
#: is stable; a caller branches on it and prints the detail.
REFUSAL_CODES: Mapping[str, str] = {
    "unknown-objective": "the ledger holds no objective with that id; admit it first",
    "duplicate-id": "the id is already admitted; attach findings with 'amend'",
    "missing-field": "a required field is absent; supply it and reapply",
    "invalid-kind": "kind must be 'product' or 'maintenance'",
    "invalid-date": "a date must be ISO YYYY-MM-DD",
    "missing-criteria": "an objective needs at least one criterion",
    "criterion-statement": "a criterion needs a statement",
    "discovery-action": "a requires_discovery criterion needs a resolution_action",
    "maintenance-justification": (
        "kind 'maintenance' needs a justification naming the routine it preserves"
    ),
    "milestone-authorisation": (
        "an objective names a milestone or carries milestone_authorisation, "
        "never both and never neither"
    ),
    "wrong-state": "the operation is not valid from the objective's current state",
    "missing-evidence": (
        "a mandatory criterion has no pinned evidence; task completion is not "
        "evidence"
    ),
    "unpinned-evidence": "evidence needs a criterion, path, revision and observation",
    "unknown-criterion": "evidence names a criterion the objective does not declare",
    "self-acceptance": "the decider owns the objective; acceptance must be independent",
    "unauthorised-decider": "only an independent validator or the maintainer may decide",
    "missing-reentry": "a deferral needs the condition that reopens it",
    "missing-review-by": "a deferral needs the date a reader can hold it to",
    "missing-successor": "a supersession needs an existing successor objective",
    "successor-cycle": "the successor chain forms a cycle",
    "protected-field": "an amendment appends; it cannot rewrite a recorded value",
    "unknown-source": "the finding names a source the objective does not declare",
    "ambiguous-request": "one amendment is either proposed or approved, never both",
    "missing-proposal": (
        "an approval needs the proposal it approves; propose the replacement first"
    ),
    "already-approved": (
        "the proposal is already approved; a second approval of the same text "
        "changes nothing"
    ),
    "mismatched-change-class": (
        "an approval follows the change class the proposal records, never one the "
        "caller supplies"
    ),
    "self-approval": (
        "the proposer cannot approve its own proposal; an approval is a second, "
        "independent act"
    ),
    "unauthorised-approver": (
        "only the role the authority policy names may approve this classification"
    ),
    "achieved-objective-stale": (
        "reopen the achieved objective, revalidate the affected criterion, then "
        "approve the replacement"
    ),
    "invalid-fingerprint": (
        "the supplied fingerprint is not the effective criterion's; supply the "
        "one its current text hashes to, or omit the part"
    ),
    "invalid-amendment": (
        "the amendment breaks the replacement contract; correct the named field"
    ),
}

_OBJECTIVE_ID = re.compile(r"^OBJ-\d{3}$")


# ---------------------------------------------------------------------------
# Requests
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class CriterionDraft:
    """One criterion as a caller states it at admission."""

    id: str
    statement: str
    mandatory: bool = True
    requires_discovery: bool = False
    resolution_action: str | None = None


@dataclass(frozen=True)
class SourceDraft:
    """One source entry as a caller states it at admission."""

    source: str
    section: str
    findings: tuple[str, ...] = ()


@dataclass(frozen=True)
class EvidenceDraft:
    """One per-criterion proof, pinned to the revision it was observed at.

    ``criterion_fingerprint`` is optional: when supplied it must equal the
    effective criterion's content fingerprint, so the row proves the text it
    names. Omitting it writes the legacy four-part row, which proves an unchanged
    criterion and is stale once the text is amended.
    """

    criterion: str
    path: str
    revision: str
    observed: str
    criterion_fingerprint: str | None = None


@dataclass(frozen=True)
class ObjectiveDraft:
    """A complete admission request for one fresh objective."""

    statement: str
    owner: str
    kind: str
    scope: str
    criteria: tuple[CriterionDraft, ...]
    sources: tuple[SourceDraft, ...] = ()
    milestone: str | None = None
    milestone_authorisation: str | None = None
    maintenance_justification: str | None = None
    identifier: str | None = None


@dataclass(frozen=True)
class Transition:
    """One validated transition, ready to print and apply."""

    operation: str
    objective: str
    before: str
    after: str
    old_digest: str
    old_revision: str
    noop: bool

    def diff(self) -> str:
        """Return the exact unified diff between the two ledger states."""
        target = planning_state.OBJECTIVES_PATH.as_posix()
        return "".join(
            difflib.unified_diff(
                self.before.splitlines(keepends=True),
                self.after.splitlines(keepends=True),
                fromfile=f"a/{target}",
                tofile=f"b/{target}",
            )
        )


# ---------------------------------------------------------------------------
# Errors and small validators
# ---------------------------------------------------------------------------


class TransitionRefusal(Exception):
    """A transition request is invalid; ``code`` is stable and stable only."""

    def __init__(self, code: str, detail: str) -> None:
        super().__init__(f"[{code}] {detail}")
        self.code = code
        self.detail = detail

    @property
    def action(self) -> str:
        """Return what clears this refusal."""
        return REFUSAL_CODES.get(self.code, "supply the missing input and reapply")


def _require(code: str, value: str | None, label: str) -> str:
    """Return ``value`` stripped, or refuse naming ``label``."""
    text = (value or "").strip()
    if not text:
        raise TransitionRefusal(code, f"{label} is required")
    return text


def _today() -> date:
    """Return today's date through one seam a test can monkeypatch."""
    return date.today()


def _as_date(value: date | str | None, label: str) -> date:
    """Return ``value`` as a date, defaulting to today and refusing nonsense."""
    if value is None:
        return _today()
    if isinstance(value, date):
        return value
    text = str(value).strip()
    try:
        return date.fromisoformat(text)
    except ValueError as exc:
        raise TransitionRefusal(
            "invalid-date",
            f"{label} must be an ISO date (YYYY-MM-DD), got {value!r}",
        ) from exc


def _authorised_role(value: str | None, operation: str) -> str:
    """Return the deciding role, refusing an absent or unauthorised one."""
    role = _require("missing-field", value, "decided_by")
    if role not in DECIDER_ROLES:
        raise TransitionRefusal(
            "unauthorised-decider",
            f"{role!r} may not decide {operation}; the authorised roles are "
            f"{', '.join(sorted(DECIDER_ROLES))}",
        )
    return role


def _acceptor(value: str | None, record: planning_state.ObjectiveRecord) -> str:
    """Return the accepting role, refusing self-acceptance."""
    role = _authorised_role(value, "achieve")
    if role == record.owner:
        raise TransitionRefusal(
            "self-acceptance",
            f"{role} owns {record.id}; achievement must be decided by an "
            "independent validator or the maintainer",
        )
    return role


# ---------------------------------------------------------------------------
# Reading and rendering the ledger
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class _Snapshot:
    """The ledger text as it was read, with the digests that pin it."""

    text: str
    digest: str
    revision: str
    ledger: planning_state.ObjectiveLedger


def _read_ledger(root: Path) -> _Snapshot:
    """Return the ledger text and model.

    An unreadable ledger is an environment problem, not a refusal: the error
    reaches the CLI's environment branch (exit ``2``) instead of being dressed
    up as invalid input.
    """
    relative = planning_state.OBJECTIVES_PATH.as_posix()
    content = (root / planning_state.OBJECTIVES_PATH).read_bytes()
    return _Snapshot(
        text=content.decode("utf-8"),
        digest=planning_write.digest_bytes(content),
        revision=planning_write.state_revision(root, [relative]),
        ledger=planning_state.load_objectives(root, []),
    )


def _comment_header(text: str) -> str:
    """Return the ledger's leading comment block, byte for byte.

    ``.ai/objectives.yaml`` states its write authority in a comment header. A
    transition rewrites the records, never the contract above them, so the
    header is carried into every rendered document.
    """
    kept: list[str] = []
    for line in text.splitlines():
        if line.startswith("#") or not line.strip():
            kept.append(line)
            continue
        break
    while kept and not kept[-1].strip():
        kept.pop()
    return "\n".join(kept) + "\n\n" if kept else ""


def _objective_document(record: planning_state.ObjectiveRecord) -> dict[str, Any]:
    """Return one objective as it is written: no default, no absent value."""
    document = record.model_dump(exclude_none=True)
    if document.get("version") == planning_state.SCHEMA_VERSION:
        document.pop("version")
    return document


def _render(
    text: str,
    objectives: Sequence[planning_state.ObjectiveRecord],
) -> str:
    """Return the ledger document for ``objectives``, header preserved."""
    document = {
        "version": planning_state.SCHEMA_VERSION,
        "objectives": [_objective_document(record) for record in objectives],
    }
    body = yaml.safe_dump(
        document,
        sort_keys=False,
        allow_unicode=True,
        default_flow_style=False,
        width=100,
    )
    return _comment_header(text) + body


def _transition(
    operation: str,
    identifier: str,
    snapshot: _Snapshot,
    objectives: Sequence[planning_state.ObjectiveRecord],
) -> Transition:
    """Return the transition that writes ``objectives`` over the snapshot."""
    after = _render(snapshot.text, objectives)
    return Transition(
        operation=operation,
        objective=identifier,
        before=snapshot.text,
        after=after,
        old_digest=snapshot.digest,
        old_revision=snapshot.revision,
        noop=after == snapshot.text,
    )


def _locate(
    ledger: planning_state.ObjectiveLedger,
    identifier: str,
) -> tuple[int, planning_state.ObjectiveRecord]:
    """Return the index and record of ``identifier``, or refuse it."""
    text = (identifier or "").strip()
    if not text:
        raise TransitionRefusal("missing-field", "an objective id is required")
    for index, record in enumerate(ledger.objectives):
        if record.id == text:
            return index, record
    raise TransitionRefusal(
        "unknown-objective",
        f"the ledger holds no objective {text!r}; admit it first",
    )


def _rebuild(
    record: planning_state.ObjectiveRecord,
    **changes: Any,
) -> planning_state.ObjectiveRecord:
    """Return ``record`` with ``changes``, revalidated by the canonical model.

    ``model_copy`` would skip validation, so the whole record goes back through
    :class:`planning_state.ObjectiveRecord`: the transition cannot construct a
    state the loader would refuse.
    """
    payload = record.model_dump()
    payload.update(changes)
    return planning_state.ObjectiveRecord.model_validate(payload)


def _replaced(
    objectives: Sequence[planning_state.ObjectiveRecord],
    index: int,
    record: planning_state.ObjectiveRecord,
) -> list[planning_state.ObjectiveRecord]:
    """Return ``objectives`` with the record at ``index`` replaced."""
    updated = list(objectives)
    updated[index] = record
    return updated


# ---------------------------------------------------------------------------
# Admission
# ---------------------------------------------------------------------------


def admit_objective(root: Path, draft: ObjectiveDraft) -> Transition:
    """Admit one fresh objective and return the transition that writes it.

    The id comes from the global ``OBJ-NNN`` sequence, never reused and never a
    retired one. An admission with no findings is complete: a later discovery
    attaches its finding with :func:`amend_objective` without touching the id,
    the statement or the criteria.
    """
    snapshot = _read_ledger(root)
    objectives = list(snapshot.ledger.objectives)
    identifier = (draft.identifier or "").strip()
    if identifier:
        if not _OBJECTIVE_ID.match(identifier):
            raise TransitionRefusal(
                "missing-field",
                f"{identifier!r} is not an objective id; the form is OBJ-NNN",
            )
        if any(record.id == identifier for record in objectives):
            raise TransitionRefusal(
                "duplicate-id",
                f"{identifier} is already admitted; attach findings with "
                "'objective amend' instead of admitting it again",
            )
    else:
        identifier = _next_identifier(root, objectives)
    objectives.append(_admission_record(identifier, draft))
    return _transition("admit", identifier, snapshot, objectives)


def _next_identifier(
    root: Path,
    objectives: Sequence[planning_state.ObjectiveRecord],
) -> str:
    """Return the next free ``OBJ-NNN``, skipping every retired id."""
    used = {record.id for record in objectives}
    retired = planning_state.load_receipts(root, []).retired_ids
    numbers = [
        int(identifier[4:])
        for identifier in used | set(retired)
        if _OBJECTIVE_ID.match(identifier)
    ]
    return f"OBJ-{max(numbers, default=0) + 1:03d}"


def _admission_record(
    identifier: str,
    draft: ObjectiveDraft,
) -> planning_state.ObjectiveRecord:
    """Build and validate one admission, refusing an incomplete request."""
    statement = _require("missing-field", draft.statement, "statement")
    owner = _require("missing-field", draft.owner, "owner")
    scope = _require("missing-field", draft.scope, "scope")
    kind = (draft.kind or "").strip()
    if kind not in planning_state.OBJECTIVE_KINDS:
        raise TransitionRefusal(
            "invalid-kind",
            f"kind must be one of {', '.join(planning_state.OBJECTIVE_KINDS)}, "
            f"got {draft.kind!r}",
        )
    milestone = (draft.milestone or "").strip() or None
    authorisation = (draft.milestone_authorisation or "").strip() or None
    if (milestone is None) == (authorisation is None):
        raise TransitionRefusal(
            "milestone-authorisation",
            "an objective names a milestone or carries milestone_authorisation, "
            "never both and never neither",
        )
    justification = (draft.maintenance_justification or "").strip() or None
    if kind == "maintenance" and not justification:
        raise TransitionRefusal(
            "maintenance-justification",
            "kind 'maintenance' requires maintenance_justification naming the "
            "routine the objective preserves",
        )
    if kind == "product" and justification:
        raise TransitionRefusal(
            "maintenance-justification",
            "maintenance_justification belongs only to kind 'maintenance'",
        )
    if not draft.criteria:
        raise TransitionRefusal(
            "missing-criteria",
            "an objective needs at least one criterion",
        )
    criteria = [_criterion_document(item) for item in draft.criteria]
    sources = [_source_document(item) for item in draft.sources]
    try:
        return planning_state.ObjectiveRecord.model_validate({
            "id": identifier,
            "statement": statement,
            "owner": owner,
            "milestone": milestone,
            "milestone_authorisation": authorisation,
            "kind": kind,
            "maintenance_justification": justification,
            "scope": scope,
            "state": "active",
            "criteria": criteria,
            "sources": sources,
            "amendments": [],
        })
    except ValidationError as exc:
        raise TransitionRefusal(
            "missing-field",
            f"the objective does not match the canonical shape: "
            f"{_first_validation_error(exc)}",
        ) from exc


def _first_validation_error(exc: ValidationError) -> str:
    """Return one compact ``field: message`` line from a validation failure."""
    error = exc.errors(include_url=False)[0]
    location = ".".join(str(part) for part in error["loc"]) or "<record>"
    return f"{location}: {error['msg']}"


def _criterion_document(draft: CriterionDraft) -> dict[str, Any]:
    """Return one criterion document, refusing an incomplete one."""
    identifier = _require("missing-field", draft.id, "a criterion id")
    statement = _require(
        "criterion-statement",
        draft.statement,
        f"the statement of criterion {identifier}",
    )
    action = (draft.resolution_action or "").strip() or None
    if draft.requires_discovery and not action:
        raise TransitionRefusal(
            "discovery-action",
            f"criterion {identifier} requires discovery, so it needs a "
            "resolution_action naming how the unknown is resolved",
        )
    return {
        "id": identifier,
        "statement": statement,
        "mandatory": draft.mandatory,
        "requires_discovery": draft.requires_discovery,
        "resolution_action": action,
    }


def _source_document(draft: SourceDraft) -> dict[str, Any]:
    """Return one source document, refusing an incomplete one."""
    source = _require("missing-field", draft.source, "a source name")
    section = _require(
        "missing-field",
        draft.section,
        f"the section of source {source}",
    )
    findings = [text.strip() for text in draft.findings if text.strip()]
    return {"source": source, "section": section, "findings": findings}


# ---------------------------------------------------------------------------
# Achievement
# ---------------------------------------------------------------------------


def achieve_objective(
    root: Path,
    identifier: str,
    *,
    decided_by: str | None,
    summary: str | None,
    rationale: str | None,
    evidence: Sequence[EvidenceDraft],
    decided_at: date | str | None = None,
) -> Transition:
    """Record achievement with one pinned evidence entry per mandatory criterion.

    The decision reads the objective and its evidence, never the task queue: an
    objective whose every task is ``done`` and whose criteria are unproven is
    refused by name. Repeating the identical achievement writes nothing.
    """
    snapshot = _read_ledger(root)
    objectives = list(snapshot.ledger.objectives)
    index, record = _locate(snapshot.ledger, identifier)
    decider = _acceptor(decided_by, record)
    text = _require("missing-field", summary, "summary")
    why = _require("missing-field", rationale, "rationale")
    decided = _as_date(decided_at, "decided_at")
    entries = [_evidence_document(item, record) for item in evidence]
    proven = {entry["criterion"] for entry in entries}
    missing = [
        criterion.id
        for criterion in record.criteria
        if criterion.mandatory and criterion.id not in proven
    ]
    if missing:
        raise TransitionRefusal(
            "missing-evidence",
            f"{record.id} cannot be achieved: mandatory criteria "
            f"{', '.join(missing)} carry no pinned evidence; task completion is "
            "not evidence",
        )
    candidate = _rebuild(
        record,
        state="achieved",
        result={"summary": text, "evidence": entries},
        disposition={
            "decided_by": decider,
            "decided_at": decided,
            "rationale": why,
        },
    )
    if candidate == record:
        return _transition("achieve", record.id, snapshot, objectives)
    if record.state != "active":
        raise TransitionRefusal(
            "wrong-state",
            f"{record.id} is {record.state}; only an active objective can be "
            "achieved",
        )
    return _transition(
        "achieve",
        record.id,
        snapshot,
        _replaced(objectives, index, candidate),
    )


def _evidence_document(
    draft: EvidenceDraft,
    record: planning_state.ObjectiveRecord,
) -> dict[str, str]:
    """Return one evidence entry, refusing one that is unpinned or unnamed."""
    criterion = _require(
        "unpinned-evidence", draft.criterion, "the criterion of an evidence entry"
    )
    path = _require(
        "unpinned-evidence",
        draft.path,
        f"the path of the evidence for {criterion}",
    )
    revision = _require(
        "unpinned-evidence",
        draft.revision,
        f"the pinned revision of the evidence for {criterion}",
    )
    observed = _require(
        "unpinned-evidence",
        draft.observed,
        f"the observation of the evidence for {criterion}",
    )
    known = {item.id for item in record.criteria}
    if criterion not in known:
        raise TransitionRefusal(
            "unknown-criterion",
            f"{record.id} declares no criterion {criterion!r}",
        )
    entry = {
        "criterion": criterion,
        "path": path,
        "revision": revision,
        "observed": observed,
    }
    supplied = (draft.criterion_fingerprint or "").strip()
    if supplied:
        effective = record.effective_criterion(criterion).fingerprint
        if supplied != effective:
            raise TransitionRefusal(
                "invalid-fingerprint",
                f"the fingerprint {supplied!r} for {record.id}/{criterion} is not "
                f"the effective criterion's {effective!r}; a supplied fingerprint "
                "must be the one the effective text hashes to, or be omitted",
            )
        entry["criterion_fingerprint"] = supplied
    return entry


# ---------------------------------------------------------------------------
# Deferral, rejection, supersession and re-entry
# ---------------------------------------------------------------------------


def defer_objective(
    root: Path,
    identifier: str,
    *,
    decided_by: str | None,
    rationale: str | None,
    reentry_when: str | None,
    review_by: date | str | None,
    decided_at: date | str | None = None,
) -> Transition:
    """Defer an objective with the condition and date that bound the deferral."""
    snapshot = _read_ledger(root)
    objectives = list(snapshot.ledger.objectives)
    index, record = _locate(snapshot.ledger, identifier)
    decider = _authorised_role(decided_by, "defer")
    why = _require("missing-field", rationale, "rationale")
    condition = _require(
        "missing-reentry",
        reentry_when,
        f"the re-entry condition of {record.id}",
    )
    if review_by is None or (isinstance(review_by, str) and not review_by.strip()):
        raise TransitionRefusal(
            "missing-review-by",
            f"a deferral of {record.id} needs review_by, the date a reader can "
            "hold it to",
        )
    decided = _as_date(decided_at, "decided_at")
    review = _as_date(review_by, "review_by")
    candidate = _rebuild(
        record,
        state="deferred",
        result=None,
        disposition={
            "decided_by": decider,
            "decided_at": decided,
            "rationale": why,
            "reentry_when": condition,
            "review_by": review,
        },
    )
    if candidate == record:
        return _transition("defer", record.id, snapshot, objectives)
    if record.state != "active":
        raise TransitionRefusal(
            "wrong-state",
            f"{record.id} is {record.state}; only an active objective can be "
            "deferred",
        )
    return _transition(
        "defer",
        record.id,
        snapshot,
        _replaced(objectives, index, candidate),
    )


def reject_objective(
    root: Path,
    identifier: str,
    *,
    decided_by: str | None,
    rationale: str | None,
    decided_at: date | str | None = None,
) -> Transition:
    """Reject an objective with an authorised decider and a stated reason."""
    snapshot = _read_ledger(root)
    objectives = list(snapshot.ledger.objectives)
    index, record = _locate(snapshot.ledger, identifier)
    decider = _authorised_role(decided_by, "reject")
    why = _require("missing-field", rationale, "rationale")
    decided = _as_date(decided_at, "decided_at")
    candidate = _rebuild(
        record,
        state="rejected",
        result=None,
        disposition={
            "decided_by": decider,
            "decided_at": decided,
            "rationale": why,
        },
    )
    if candidate == record:
        return _transition("reject", record.id, snapshot, objectives)
    if record.state != "active":
        raise TransitionRefusal(
            "wrong-state",
            f"{record.id} is {record.state}; only an active objective can be "
            "rejected",
        )
    return _transition(
        "reject",
        record.id,
        snapshot,
        _replaced(objectives, index, candidate),
    )


def supersede_objective(
    root: Path,
    identifier: str,
    *,
    decided_by: str | None,
    successor: str | None,
    rationale: str | None,
    decided_at: date | str | None = None,
) -> Transition:
    """Supersede an objective with a successor the ledger holds, acyclically."""
    snapshot = _read_ledger(root)
    objectives = list(snapshot.ledger.objectives)
    index, record = _locate(snapshot.ledger, identifier)
    decider = _authorised_role(decided_by, "supersede")
    why = _require("missing-field", rationale, "rationale")
    decided = _as_date(decided_at, "decided_at")
    heir = _require(
        "missing-successor",
        successor,
        f"the successor of {record.id}",
    )
    if heir == record.id:
        raise TransitionRefusal(
            "successor-cycle",
            f"{record.id} cannot supersede itself",
        )
    known = {item.id for item in objectives}
    if heir not in known:
        raise TransitionRefusal(
            "unknown-objective",
            f"{record.id} cannot be superseded by {heir!r}: that objective is "
            "not in the ledger",
        )
    chain = _successor_chain(objectives, heir)
    if record.id in chain:
        raise TransitionRefusal(
            "successor-cycle",
            f"superseding {record.id} with {heir} closes the cycle "
            f"{' -> '.join([record.id, *chain])}",
        )
    candidate = _rebuild(
        record,
        state="superseded",
        result=None,
        disposition={
            "decided_by": decider,
            "decided_at": decided,
            "rationale": why,
            "successor": heir,
        },
    )
    if candidate == record:
        return _transition("supersede", record.id, snapshot, objectives)
    if record.state != "active":
        raise TransitionRefusal(
            "wrong-state",
            f"{record.id} is {record.state}; only an active objective can be "
            "superseded",
        )
    return _transition(
        "supersede",
        record.id,
        snapshot,
        _replaced(objectives, index, candidate),
    )


def _successor_chain(
    objectives: Sequence[planning_state.ObjectiveRecord],
    start: str,
) -> list[str]:
    """Return the successor chain from ``start``, stopping at a repeat."""
    successors = {
        record.id: record.disposition.successor
        for record in objectives
        if record.disposition is not None and record.disposition.successor
    }
    chain: list[str] = []
    current: str | None = start
    while current is not None and current not in chain:
        chain.append(current)
        current = successors.get(current)
    return chain


def reopen_objective(
    root: Path,
    identifier: str,
    *,
    actor: str | None,
    rationale: str | None,
    decided_at: date | str | None = None,
) -> Transition:
    """Return a deferred, rejected or achieved objective to ``active``.

    The identity, the criteria and the amendment history survive. The
    disposition is lifted - the canonical shape refuses a disposition on an
    active objective - and the re-entry is recorded as an attributed amendment,
    so the earlier outcome is never rewritten and the reopening is never silent.

    An achieved objective's prior result is retained on that amendment as
    ``prior_result`` history instead of being dropped: the canonical shape
    refuses a ``result`` on an active record, and the earlier outcome must stay
    readable. Reopening an active objective is refused ``wrong-state`` and
    writes nothing; a re-achievement is a separate, independent transition.
    """
    snapshot = _read_ledger(root)
    objectives = list(snapshot.ledger.objectives)
    index, record = _locate(snapshot.ledger, identifier)
    if record.state not in ("deferred", "rejected", "achieved"):
        raise TransitionRefusal(
            "wrong-state",
            f"{record.id} is {record.state}; only a deferred, rejected or "
            "achieved objective can be reopened",
        )
    who = _require("missing-field", actor, "actor")
    why = _require("missing-field", rationale, "rationale")
    decided = _as_date(decided_at, "decided_at")
    amendment: dict[str, Any] = {
        "actor": who,
        "date": decided,
        "rationale": why,
        "field": "state",
    }
    if record.result is not None:
        amendment["prior_result"] = record.result.model_dump(exclude_none=True)
    amendments = [*[item.model_dump() for item in record.amendments], amendment]
    candidate = _rebuild(
        record,
        state="active",
        result=None,
        disposition=None,
        amendments=amendments,
    )
    return _transition(
        "reopen",
        record.id,
        snapshot,
        _replaced(objectives, index, candidate),
    )


# ---------------------------------------------------------------------------
# Amendments
# ---------------------------------------------------------------------------


def amend_objective(
    root: Path,
    identifier: str,
    *,
    actor: str | None,
    rationale: str | None,
    field: str | None = None,
    findings: Sequence[tuple[str, str]] = (),
    replacement: str | None = None,
    criterion: str | None = None,
    classification: str | None = None,
    change_class: str | None = None,
    authority: str | None = None,
    approved_by: str | None = None,
    propose: bool = False,
    approve: bool = False,
    decided_at: date | str | None = None,
) -> Transition:
    """Append an attributed amendment, propose a replacement or approve one.

    ``findings`` are ``(source, finding)`` pairs attached to a source the
    objective already declares, which is how a finding discovered after
    admission attaches without replacing the id, the statement or the criteria
    (scenario A01). A bare ``field`` amendment is the authorisation to reduce or
    defer scope, and a ``replacement`` addressed through ``field`` is refused as
    ``protected-field``: no admitted field is editable in place, so an attempt to
    rewrite one fails instead of silently weakening the original.

    ``propose`` records a criterion replacement without approving it, and
    ``approve`` records the approval of an existing proposal. They are two acts
    by two authorities (``AM-1``), so one call performs one of them. Neither
    rewrites the admitted text: the replacement is appended beside it and moves
    the effective text only once approved.

    ``change_class`` is the class the proposal records, in the closed vocabulary
    the authority policy declares; omitting it records no class, which the loader
    resolves as the unchanged-scope class. An approval never takes a class from
    this argument: it asks the matrix with the class the proposal records, so a
    caller cannot lower the bar by supplying one, and a supplied class that
    disagrees with the record is refused.
    """
    snapshot = _read_ledger(root)
    objectives = list(snapshot.ledger.objectives)
    index, record = _locate(snapshot.ledger, identifier)
    who = _require("missing-field", actor, "actor")
    decided = _as_date(decided_at, "decided_at")
    if propose or approve:
        if propose == approve:
            raise TransitionRefusal(
                "ambiguous-request",
                "one amendment is either proposed or approved; name exactly one "
                "of --propose and --approve",
            )
        return _amend_replacement(
            snapshot,
            objectives,
            index,
            record,
            actor=who,
            rationale=(
                _require("missing-field", rationale, "rationale") if propose else ""
            ),
            criterion=criterion,
            replacement=replacement,
            classification=classification,
            change_class=change_class,
            authority=authority,
            approved_by=approved_by,
            propose=propose,
            decided_at=decided,
        )
    why = _require("missing-field", rationale, "rationale")
    name = _require("missing-field", field, "field")
    known = set(planning_state.ObjectiveRecord.model_fields)
    if name not in known:
        raise TransitionRefusal(
            "missing-field",
            f"{record.id} has no field {name!r}; name one of "
            f"{', '.join(sorted(known))}",
        )
    if replacement is not None:
        raise TransitionRefusal(
            "protected-field",
            f"an amendment appends to {record.id}; it cannot replace {name} in "
            "place"
            + (
                ", a field written once at admission and append-only afterwards"
                if name in PROTECTED_FIELDS
                else ""
            ),
        )
    sources = [
        {**item.model_dump(), "findings": list(item.findings)}
        for item in record.sources
    ]
    unchanged = [{**entry, "findings": list(entry["findings"])} for entry in sources]
    for source_name, finding in findings:
        _attach_finding(sources, record.id, source_name, finding)
    recorded = [
        item.model_dump(exclude_none=True) for item in record.amendments
    ]
    proposal = {"actor": who, "date": decided, "rationale": why, "field": name}
    if proposal in recorded and sources == unchanged:
        return _transition("amend", record.id, snapshot, objectives)
    candidate = _rebuild(record, sources=sources, amendments=[*recorded, proposal])
    if candidate == record:
        return _transition("amend", record.id, snapshot, objectives)
    return _transition(
        "amend",
        record.id,
        snapshot,
        _replaced(objectives, index, candidate),
    )


def _amend_replacement(
    snapshot: _Snapshot,
    objectives: Sequence[planning_state.ObjectiveRecord],
    index: int,
    record: planning_state.ObjectiveRecord,
    *,
    actor: str,
    rationale: str,
    criterion: str | None,
    replacement: str | None,
    classification: str | None,
    change_class: str | None,
    authority: str | None,
    approved_by: str | None,
    propose: bool,
    decided_at: date,
) -> Transition:
    """Propose or approve one criterion replacement, appending nothing twice.

    Both acts name the criterion, its complete new text, the classification and
    the authority instrument, because an approval identifies the proposal by
    those facts - there is no amendment id to cite. A proposal also records the
    ``change_class`` it belongs to when one is supplied, and an approval is
    decided on the class the proposal records: a class the act passes must agree
    with the record or the approval is refused, so the matrix is never asked a
    class the caller invented. A repeated proposal matches an existing entry and a
    repeated approval rebuilds the identical record, so either one is a no-op
    rather than a second appended entry.
    """
    named = _require("missing-field", criterion, "criterion")
    declared = frozenset(item.id for item in record.criteria)
    if named not in declared:
        raise TransitionRefusal(
            "unknown-criterion",
            f"{record.id} declares no criterion {named!r}; name one of "
            f"{', '.join(sorted(declared))}",
        )
    if record.state == "achieved":
        raise TransitionRefusal(
            "achieved-objective-stale",
            f"{record.id} is achieved and its recorded evidence proves the "
            f"admitted text of {named!r}, so a replacement cannot move that text "
            f"- next: reopen {record.id}, revalidate the affected criterion, then "
            "approve the replacement",
        )
    if record.state != "active":
        raise TransitionRefusal(
            "wrong-state",
            f"{record.id} is {record.state}; a replacement is proposed and "
            "approved while the objective is active",
        )
    text = _require("missing-field", replacement, "replacement")
    change = _require("missing-field", classification, "classification")
    instrument = _require("missing-field", authority, "authority")
    recorded = [item.model_dump(exclude_none=True) for item in record.amendments]
    if propose:
        proposal = {
            "actor": actor,
            "date": decided_at,
            "rationale": rationale,
            "kind": "replacement",
            "state": "proposed",
            "criterion": named,
            "replacement": text,
            "classification": change,
            "authority": instrument,
        }
        if change_class is not None:
            proposal["change_class"] = change_class
        if proposal in recorded:
            return _transition("amend", record.id, snapshot, objectives)
        candidate = _recandidate(record, [*recorded, proposal])
        return _transition(
            "amend",
            record.id,
            snapshot,
            _replaced(objectives, index, candidate),
        )
    approver = _require("missing-field", approved_by or actor, "approved_by")
    position, entry = _find_replacement(record, named, text, change, instrument)
    if entry is None:
        raise TransitionRefusal(
            "missing-proposal",
            f"{record.id} holds no replacement of {named!r} with that text, "
            "classification and authority to approve - next: propose it first, "
            "then approve it",
        )
    recorded_class = entry.resolved_change_class
    if change_class is not None and change_class != recorded_class:
        raise TransitionRefusal(
            "mismatched-change-class",
            f"{record.id} records the replacement of {named!r} as "
            f"{recorded_class!r}; an approval follows the recorded change class "
            "and never one the caller supplies - next: approve that class, or "
            "propose the change again with the class it really is",
        )
    if entry.state == "approved":
        if entry.approved_by == approver and entry.approved_at == decided_at:
            return _transition("amend", record.id, snapshot, objectives)
        raise TransitionRefusal(
            "already-approved",
            f"{record.id} records this replacement of {named!r} as approved by "
            f"{entry.approved_by!r} on {entry.approved_at}; a second approval of "
            "the same text changes nothing - next: propose a new replacement if "
            "the text changes",
        )
    refusal = _approval_refusal(change, recorded_class, approver)
    if refusal is not None:
        raise TransitionRefusal("unauthorised-approver", f"{record.id}: {refusal}")
    if entry.actor == approver:
        raise TransitionRefusal(
            "self-approval",
            f"{approver!r} proposed the replacement of {named!r} in {record.id}; "
            "an approval is a second, independent act - next: obtain another "
            "authority's approval",
        )
    amendments = list(recorded)
    amendments[position] = {
        **entry.model_dump(exclude_none=True),
        "state": "approved",
        "approved_by": approver,
        "approved_at": decided_at,
    }
    candidate = _recandidate(record, amendments)
    if candidate == record:
        return _transition("amend", record.id, snapshot, objectives)
    return _transition(
        "amend",
        record.id,
        snapshot,
        _replaced(objectives, index, candidate),
    )


def _find_replacement(
    record: planning_state.ObjectiveRecord,
    criterion: str,
    replacement: str,
    classification: str,
    authority: str,
) -> tuple[int | None, planning_state.AmendmentRecord | None]:
    """Return the last matching replacement and its ledger position.

    The acts name the proposal by its facts instead of an amendment id, so the
    match is exact on the criterion, the text, the classification and the
    authority instrument. The last match wins, mirroring the effective-text
    derivation, which also reads the history in ledger order.
    """
    found: tuple[int | None, planning_state.AmendmentRecord | None] = (None, None)
    for position, entry in enumerate(record.amendments):
        if not entry.is_replacement:
            continue
        if (
            entry.criterion == criterion
            and entry.replacement == replacement
            and entry.classification == classification
            and entry.authority == authority
        ):
            found = (position, entry)
    return found


def _recandidate(
    record: planning_state.ObjectiveRecord,
    amendments: Sequence[Mapping[str, Any]],
) -> planning_state.ObjectiveRecord:
    """Rebuild ``record`` with ``amendments``, refusing what the loader refuses.

    The whole record goes back through :class:`planning_state.ObjectiveRecord`
    (see :func:`_rebuild`), so a replacement that breaks the amendment contract -
    a ``weakens`` approved by anyone but the maintainer, a criterion the
    objective does not declare, two entries an ambiguous history cannot separate -
    is refused here with the model's own message rather than written.
    """
    try:
        return _rebuild(record, amendments=list(amendments))
    except ValidationError as exc:
        raise TransitionRefusal(
            "invalid-amendment",
            f"{record.id}: {_first_validation_error(exc)}",
        ) from exc


def _approval_refusal(
    classification: str,
    change_class: str,
    approver: str,
) -> str | None:
    """Return the authority policy's refusal, or ``None`` when the approval stands.

    The matrix lives once in the leaf :mod:`planning_authority`, which
    :mod:`planning_acceptance` re-exports; that module imports this one, so the
    import is deferred to the call and no second role matrix is defined here. This
    is the only place this module asks who may approve, and it asks the same
    function the loader and the acceptance gate ask, with the change class the
    proposal records, so the write path and the gate cannot disagree about an
    authority.
    """
    from planning_acceptance import may_approve

    return may_approve(classification, change_class, approver)


def _attach_finding(
    sources: list[dict[str, Any]],
    identifier: str,
    source: str,
    finding: str,
) -> None:
    """Append ``finding`` to ``source`` on ``identifier``, or refuse the pair."""
    wanted = (source or "").strip()
    value = (finding or "").strip()
    if not wanted or not value:
        raise TransitionRefusal(
            "missing-field",
            "a finding attachment needs a source name and a finding id",
        )
    for entry in sources:
        if entry.get("source") != wanted:
            continue
        findings = list(entry.get("findings") or ())
        if value not in findings:
            findings.append(value)
        entry["findings"] = findings
        return
    raise TransitionRefusal(
        "unknown-source",
        f"{wanted!r} is not a source of {identifier}; admit the source entry "
        "with the objective before attaching its findings",
    )


# ---------------------------------------------------------------------------
# Applying
# ---------------------------------------------------------------------------


def apply_transition(
    root: Path,
    transition: Transition,
    *,
    lock: planning_write.WriterLock | None = None,
    timeout: float = planning_write.DEFAULT_LOCK_TIMEOUT,
) -> planning_write.TransactionResult:
    """Write one planned transition through the recoverable write protocol."""
    if transition.noop:
        return planning_write.TransactionResult(
            transaction="",
            revision=transition.old_revision,
            applied=(),
            noop=True,
        )
    return planning_write.apply_transaction(
        root,
        [
            planning_write.FileOperation(
                path=planning_state.OBJECTIVES_PATH.as_posix(),
                content=transition.after.encode("utf-8"),
                old_digest=transition.old_digest,
            )
        ],
        expected_revision=transition.old_revision,
        lock=lock,
        timeout=timeout,
    )
