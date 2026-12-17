"""One readiness, dependency and continuity engine for the planning corpus.

This module is the only place that answers "what can run now", "why can it not
run" and "what continues this objective or milestone". Every consumer -
``roadmap.py check``, its renderer, dispatch selection and the future acceptance
gates - calls the functions here; a second readiness rule, a second ordering rule
or a second graph is a defect rather than a variation.

Import direction is one-way: ``roadmap.py -> planning_graph -> planning_state``.
This module reads records only through :mod:`planning_state` and never parses
YAML, never imports ``roadmap`` and never persists anything: the graph is
derived from the loaded corpus on every run and stored nowhere.

What the engine decides
-----------------------

* :func:`build_graph` builds one graph from the loaded records: a task node per
  record in either queue, the ``depends_on`` and ``verifies`` edges, the
  ``blocked_by`` gate at task level, the declared milestone join, and the archive
  receipts that resolve a retired id.
* :func:`normalise_reference` normalises a legacy reference deterministically: a
  bare number, a quoted number, a zero-padded number, a ``TASK_`` prefix and a
  filename stem resolve to the same identity, and an ambiguous form is refused
  rather than guessed.
* :func:`readiness` answers one of :data:`READINESS_STATES` per task from its
  prerequisites, their terminal outcomes, external blockers, pending rulings,
  required evidence and milestone eligibility. A delivered task releases a
  dependent only when its outcome is a proof: a research task releases nothing
  until its verdict is recorded, a cancelled prerequisite never satisfies, a
  superseded one follows its successor and a retired id is resolved by a durable
  receipt.
* :func:`ready_tasks` and :func:`ordering_key` order ready work by the closed
  priority table, then by dependency depth, then by numeric id, then by path -
  never by the numeric prefix alone.
* :func:`global_readiness` and :func:`internal_readiness` answer the two
  different questions an execution batch creates: what may be dispatched, and
  which member of one batch may start next.
* :func:`objective_continuation` and :func:`milestone_continuation` answer what
  continues an active objective or a current milestone, including a real
  blocker, decision or acceptance action when nothing is ready.
* :func:`integrity_findings` reports every invalid edge, unknown priority and
  missing continuation through the shape ``roadmap.Finding`` already prints.

The two readiness answers
-------------------------

A batch is an ordinary task record with ``type: batch``; its members are the
records whose ``batch_parent`` names it (task 406 owns that schema). Membership
is derived here once, into :attr:`TaskGraph.batch_children`, and is never a
scheduling edge: neither ``depends_on`` nor ``blocked_by`` is derived from it.

* :func:`global_readiness` is the dispatch answer. Its unit is the *entry*: a
  batch parent or an independent task. A request that names a member resolves
  through :func:`resolve_entry` to its parent, and :func:`ready_tasks` never
  lists a member, so no member is ever offered as an independent next action.
* :func:`internal_readiness` is the sibling-order answer, asked only of one
  batch. A member is ready when its sibling prerequisites are satisfied and the
  parent has started; a ``pending`` parent has not been dispatched, so it has no
  internal ready work.

Both answers read the same :func:`_readiness` core and the same
:func:`ordering_key`, so the two lists cannot order work differently. Dependency
depth is computed once over the scheduling edges: a member's chain runs inside
its batch (an edge out of the batch is refused below) and a parent's chain runs
over the external graph.

A dependent outside a batch is released only by the parent's integrated
acceptance, never by a member's ``done``. A prerequisite that crosses the batch
boundary is answered through :func:`integrated_acceptance_refusal`: while the
parent executes the dependent is ``pending`` and the reason names the missing
acceptance, and a ``done`` parent the closure helper refuses (task 408) answers
``blocked`` with the parent id and the helper's code. Sibling completion still
orders the next member inside the batch, which is the internal answer.

The scheduling refusals
-----------------------

:func:`integrity_findings` reports these beside the existing edge defects, all
under :data:`CHECK_DEPENDENCY` while the compatibility window is open, each
naming the record, the offending reference and the owner/action:

* a parent and its own member carrying a scheduling edge in either direction -
  orchestration is not a dependency;
* a member whose prerequisite lies outside its own batch - an external
  dependency attaches to the parent, which gates the whole batch;
* a ``batch_parent`` chain longer than one, and a hierarchy cycle;
* a dependency cycle, reported with its path and classified as internal when
  every member of the path belongs to one batch;
* an ``in-progress`` parent with every member still ``pending`` and no member
  ready - a dead batch, which is a defect rather than readiness.

Finding classes
---------------

``roadmap.py check`` reports these classes through the existing ``Finding``
shape. Under the milestone's temporary compatibility policy each is ``WARN``
while its live findings stand, with an enumerable set and a named promotion
owner, so the published verdict never hides a defect and never reddens the build
for one the milestone has already scheduled:

===========================  =======  =========================================
``dependency``               WARN     an invalid edge or a batch refusal
``priority``                 WARN     a priority the closed table does not know
``continuity``               WARN     an active objective without a continuation
``milestone-continuation``   WARN     a current milestone without a next action
===========================  =======  =========================================

Each class is promoted to ``FAIL`` in the commit that removes its findings and
never later than the compatibility cutover; :data:`PROMOTION_OWNERS` names that
owner per class.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from planning_state import (
    BATCH_TYPE,
    LEVEL_WARN,
    Corpus,
    Finding,
    MilestoneRecord,
    ObjectiveRecord,
    ReceiptEntry,
    ReceiptLedger,
    TaskRecord,
)

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Vocabulary
# ---------------------------------------------------------------------------

#: The closed readiness answer. The four ``awaiting_*`` forms record a real
#: condition rather than a pending dispatch: a delivered research task without
#: its verdict awaits a decision, and an implemented task that still sits in the
#: todo queue awaits its closure.
READINESS_STATES = (
    "pending",
    "ready",
    "blocked",
    "in_progress",
    "completed",
    "awaiting_acceptance",
    "awaiting_decision",
)
PENDING = "pending"
READY = "ready"
BLOCKED = "blocked"
IN_PROGRESS = "in_progress"
COMPLETED = "completed"
AWAITING_ACCEPTANCE = "awaiting_acceptance"
AWAITING_DECISION = "awaiting_decision"

#: The closed priority table. It is exhaustive over the live vocabulary
#: (``critical``/``major``/``high``/``medium``/``normal``/``low`` and an absent
#: field), so no live value silently becomes "default" and the order stays
#: deterministic in intent. An absent or unknown value takes the named default.
PRIORITY_WEIGHTS: Mapping[str, int] = {
    "critical": 5,
    "major": 4,
    "high": 3,
    "medium": 2,
    "normal": 1,
    "low": 0,
}
DEFAULT_PRIORITY = "normal"

#: A research or audit task releases its dependent only through a recorded
#: verdict; a ``no-go`` releases nothing because the approach was refused.
RESEARCH_TYPES = frozenset({"research", "audit"})
RELEASING_VERDICTS = frozenset({"go", "go-with-changes"})
SATISFYING_STATUSES = frozenset({"done", "accepted"})
TERMINAL_STATUSES = frozenset(
    {"done", "accepted", "superseded", "archived", "cancelled"}
)
#: Milestones that still hold current work; the Now block lists the same set.
CURRENT_MILESTONE_STATUSES = frozenset({"planned", "in-progress", "blocked"})
#: A milestone that takes no new work, whatever its tasks declare.
CLOSED_MILESTONE_STATUSES = frozenset({"accepted", "superseded", "archived"})

OPEN_QUEUE = "todo"
DONE_QUEUE = "done"
TASKS_ROOT = ".ai/tasks/"

CHECK_DEPENDENCY = "dependency"
CHECK_PRIORITY = "priority"
CHECK_CONTINUITY = "continuity"
CHECK_MILESTONE_CONTINUATION = "milestone-continuation"
GRAPH_CHECKS = (
    CHECK_DEPENDENCY,
    CHECK_PRIORITY,
    CHECK_CONTINUITY,
    CHECK_MILESTONE_CONTINUATION,
)

#: The class -> owner that promotes it once its findings are removed. The
#: migration task cleared what it could; the precondition defects it reconciles
#: without rewriting stay with the maintainer who decides them.
PROMOTION_OWNERS: Mapping[str, str] = {
    CHECK_DEPENDENCY: "maintainer",
    CHECK_PRIORITY: "maintainer",
    CHECK_CONTINUITY: "395",
    CHECK_MILESTONE_CONTINUATION: "395",
}
#: Every class enters as ``WARN`` while the compatibility window is open.
INTEGRITY_LEVEL = LEVEL_WARN

RESOLVE_ACTION = (
    "resolve the reference as a durable receipt, repair it with its reason, or "
    "record the missing prerequisite as a visible blocker"
)
CONTINUE_ACTION = (
    "supply a ready task, a planned stage with a trigger, a pending decision, "
    "an owned blocker or a ready acceptance gate"
)
MILESTONE_ACTION = (
    "record the blocker, the decision or the acceptance action that continues it"
)
PRIORITY_ACTION = (
    "map the value onto critical|major|high|medium|normal|low or remove it"
)
#: Why a scheduling edge between a parent and its own member is refused, in
#: either direction, and the action that repairs it.
BATCH_EDGE_ACTION = (
    "drop the scheduling edge: membership already orders the work, and the "
    "parent coordinates its members rather than depending on them"
)
#: Why a member's prerequisite outside its own batch is refused, and the action.
BATCH_EXTERNAL_ACTION = (
    "move the dependency onto the batch parent, which gates the whole batch, or "
    "point the member at a sibling"
)
#: Why a hierarchy chain longer than one is refused, and the action.
BATCH_HIERARCHY_ACTION = (
    "flatten the chain to one parent and let each member name it directly"
)
#: Why an executing batch with no startable member is a defect, and the action.
BATCH_DEAD_ACTION = (
    "dispatch the next member, record the internal blocker, or close the batch; "
    "an in-progress parent with no startable work is not readiness"
)
#: The kind :func:`resolve_entry` reports when a request named a member and was
#: answered with its parent.
ENTRY_KIND = "batch_parent"

#: The settled-corpus refusal the closure helper (task 408) reports when a
#: member of a ``done`` batch parent is open again. A parent only reaches
#: ``done/`` after the helper accepted it, so this is the one integrated-
#: acceptance refusal a settled corpus can newly produce.
BATCH_MEMBER_REOPENED = "BATCH-MEMBER-REOPENED"

_QUOTES = "\"'"
_TASK_PREFIX = re.compile(r"^task[-_ ]?(\d+)$", re.IGNORECASE)
_NUMBER = re.compile(r"^(\d+)$")
_STEM = re.compile(r"^(\d+)[-_][^/]*$")
_SUFFIX = re.compile(r"\.(?:ya?ml|md)$", re.IGNORECASE)
_ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


# ---------------------------------------------------------------------------
# Reference normalisation
# ---------------------------------------------------------------------------


def _clean_reference(reference: str) -> str:
    """Return ``reference`` without quotes, a record suffix or padding."""
    text = str(reference).strip()
    while len(text) >= 2 and text[0] == text[-1] and text[0] in _QUOTES:
        text = text[1:-1].strip()
    return _SUFFIX.sub("", text).strip()


def normalise_reference(reference: str) -> str:
    """Return the deterministic identity a legacy reference names.

    A bare number, a quoted number, a zero-padded number such as ``028``, a
    ``TASK_`` prefix and a filename stem such as ``216-verify-….yaml`` all
    normalise to the unpadded number, so every legacy spelling of one identity
    compares equal. Anything else is returned as its stripped text and is
    resolved, or refused, against the graph's exact ids. The function is
    idempotent: normalising its own output changes nothing.
    """
    text = _clean_reference(reference)
    prefixed = _TASK_PREFIX.match(text)
    if prefixed:
        return str(int(prefixed.group(1)))
    number = _NUMBER.match(text)
    if number:
        return str(int(number.group(1)))
    stem = _STEM.match(text)
    if stem:
        return str(int(stem.group(1)))
    return text


def is_task_reference(reference: str) -> bool:
    """Return whether ``reference`` is shaped like a task id rather than prose.

    ``verifies`` sometimes carries a commit sha or a free-text evidence note.
    Only a number, a ``TASK_`` prefix or a filename stem is a prerequisite-like
    reference; anything else is evidence and is never reported as dangling.
    """
    text = _clean_reference(reference)
    return bool(
        _TASK_PREFIX.match(text) or _NUMBER.match(text) or _STEM.match(text)
    )


def queue_of(record: TaskRecord) -> str:
    """Return the queue directory a record was read from."""
    path = record.source_path.replace("\\", "/")
    if not path.startswith(TASKS_ROOT):
        return ""
    remainder = path[len(TASKS_ROOT) :]
    return remainder.split("/", 1)[0] if "/" in remainder else ""


def priority_weight(value: str | None) -> int:
    """Return the weight of one priority value from the closed table.

    An absent value takes :data:`DEFAULT_PRIORITY`'s weight; an unknown value is
    reported by :func:`integrity_findings` and ordered at the default weight
    rather than crashing the order.
    """
    if value is None or not str(value).strip():
        return PRIORITY_WEIGHTS[DEFAULT_PRIORITY]
    name = str(value).strip().lower()
    weight = PRIORITY_WEIGHTS.get(name)
    if weight is None:
        logger.warning("priority %r is not in the closed table", value)
        return PRIORITY_WEIGHTS[DEFAULT_PRIORITY]
    return weight


# ---------------------------------------------------------------------------
# Records
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Resolution:
    """One prerequisite reference and what, if anything, it resolves to.

    ``kind`` is ``task``, ``receipt``, ``batch_parent``, ``self``,
    ``ambiguous`` or ``unresolved``. A ``depends_on`` reference always resolves
    to the exact record it names; only :func:`resolve_entry` rewrites a member
    reference to its parent, because only dispatch asks for an entry.
    """

    reference: str
    target: str | None = None
    problem: str | None = None
    kind: str = "unresolved"
    receipt: ReceiptEntry | None = None

    @property
    def resolved(self) -> bool:
        """Return whether the reference names an identity."""
        return self.target is not None and self.problem is None


@dataclass(frozen=True)
class Readiness:
    """The readiness answer for one task and the reasons behind it."""

    task_id: str
    state: str
    reasons: tuple[str, ...] = ()
    unsatisfied: tuple[str, ...] = ()
    external_blockers: tuple[str, ...] = ()

    @property
    def is_ready(self) -> bool:
        """Return whether the task may be dispatched now."""
        return self.state == READY


@dataclass(frozen=True)
class Continuation:
    """What continues an objective or a current milestone.

    ``kind`` is the shape of the continuation: a ready ``task``, a stored
    ``planned_stage``, a ``pending_decision``, an owned ``blocker``, a ready
    ``acceptance_gate`` or ``pending_work`` when the only thing left is other
    open work. ``text`` is the single line a renderer prints.
    """

    kind: str
    text: str
    owner: str = ""
    task_ids: tuple[str, ...] = ()
    missing: tuple[str, ...] = ()


@dataclass(frozen=True)
class IntegrityFinding:
    """One structured integrity or continuity finding.

    The fields keep the subject, the offending reference, the reason and the
    owner/action separable, so a caller can group or promote the class without
    reparsing :attr:`detail`.
    """

    check: str
    subject: str
    reason: str
    owner: str
    action: str
    reference: str = ""

    @property
    def detail(self) -> str:
        """Return the one-line detail in the ``Finding`` shape."""
        reference = f" prerequisite {self.reference!r}" if self.reference else ""
        return (
            f"{self.subject}{reference} {self.reason}; "
            f"owner {self.owner!r} must {self.action}"
        )

    def to_finding(self) -> Finding:
        """Return this finding at the staged level of its class."""
        return Finding(INTEGRITY_LEVEL, self.check, self.detail)


@dataclass(frozen=True)
class TaskGraph:
    """The derived graph: task nodes, edges, milestones, objectives, receipts.

    ``batch_children`` is the one derived membership index: parent id -> the ids
    of the records whose ``batch_parent`` names it, in corpus order. The parent
    stores no member list, so this index and every member's own field cannot
    disagree, and no edge is derived from it.
    """

    tasks: Mapping[str, TaskRecord] = field(default_factory=dict)
    numbers: Mapping[str, tuple[str, ...]] = field(default_factory=dict)
    milestones: Mapping[str, MilestoneRecord] = field(default_factory=dict)
    objectives: tuple[ObjectiveRecord, ...] = ()
    receipts: ReceiptLedger = field(default_factory=ReceiptLedger)
    prerequisites: Mapping[str, tuple[Resolution, ...]] = field(
        default_factory=dict
    )
    verifications: Mapping[str, tuple[Resolution, ...]] = field(
        default_factory=dict
    )
    problems: Mapping[str, tuple[Resolution, ...]] = field(default_factory=dict)
    depths: Mapping[str, int] = field(default_factory=dict)
    cycles: Mapping[str, tuple[str, ...]] = field(default_factory=dict)
    batch_children: Mapping[str, tuple[str, ...]] = field(default_factory=dict)

    def resolve(self, reference: str) -> Resolution:
        """Resolve one reference against the loaded graph."""
        return _resolve(self.tasks, self.numbers, self.receipts, reference, 0)

    def children_of(self, parent_id: str) -> tuple[TaskRecord, ...]:
        """Return one batch's members in dispatch order.

        Membership is read from the derived index, never from the parent, and
        the members are ordered by the same :func:`ordering_key` the global list
        uses, so the two answers cannot order work differently.
        """
        members = (
            self.tasks[child_id]
            for child_id in self.batch_children.get(parent_id, ())
            if child_id in self.tasks
        )
        return tuple(
            sorted(members, key=lambda record: ordering_key(self, record))
        )

    def milestone_of(self, record: TaskRecord) -> MilestoneRecord | None:
        """Return the registry row a task claims, when it claims a known one."""
        name = (record.roadmap_milestone or "").strip()
        return self.milestones.get(name) if name else None

    def milestone_tasks(self, milestone_id: str) -> tuple[TaskRecord, ...]:
        """Return every task that claims ``milestone_id``, in either queue."""
        return tuple(
            sorted(
                (
                    record
                    for record in self.tasks.values()
                    if (record.roadmap_milestone or "").strip() == milestone_id
                ),
                key=lambda record: ordering_key(self, record),
            )
        )

    def open_tasks(
        self,
        *,
        milestone_id: str | None = None,
        objective_id: str | None = None,
    ) -> tuple[TaskRecord, ...]:
        """Return the open tasks of a milestone, an objective or the whole graph."""
        return tuple(
            sorted(
                (
                    record
                    for record in self.tasks.values()
                    if _is_open(record)
                    and (
                        milestone_id is None
                        or (record.roadmap_milestone or "").strip()
                        == milestone_id
                    )
                    and (
                        objective_id is None
                        or objective_id in record.objective
                    )
                ),
                key=lambda record: ordering_key(self, record),
            )
        )


# ---------------------------------------------------------------------------
# Building the graph
# ---------------------------------------------------------------------------


def _delivered(record: TaskRecord) -> bool:
    """Return whether a task's outcome is a proof a dependent may rely on.

    A task is delivered when its declared status satisfies a dependent or when
    its file sits in ``done/`` - the same rule ``roadmap`` uses for membership.
    ``cancelled`` is never a proof and a ``superseded`` record follows its
    successor instead of satisfying directly.
    """
    status = record.status.strip().lower()
    if status in {"cancelled", "superseded"}:
        return False
    if status in SATISFYING_STATUSES:
        return True
    return queue_of(record) == DONE_QUEUE


def _is_open(record: TaskRecord) -> bool:
    """Return whether the task is unfinished work in the open queue."""
    if queue_of(record) != OPEN_QUEUE:
        return False
    return record.status.strip().lower() not in TERMINAL_STATUSES


def _number_candidates(
    numbers: Mapping[str, tuple[str, ...]],
    text: str,
) -> tuple[str, ...]:
    """Return the ids whose number equals ``text`` when it is numeric."""
    return numbers.get(text, ())


def _receipt_resolution(
    receipts: ReceiptLedger,
    tasks: Mapping[str, TaskRecord],
    numbers: Mapping[str, tuple[str, ...]],
    reference: str,
    depth: int,
) -> Resolution | None:
    """Return the receipt that resolves ``reference``, if the archive holds one."""
    entry = receipts.resolve(reference)
    if entry is None:
        cleaned = normalise_reference(reference)
        entry = receipts.resolve(cleaned)
    if entry is None:
        return None
    if entry.satisfies:
        return Resolution(reference, entry.id, None, "receipt", entry)
    if entry.outcome == "superseded" and entry.replaced_by and depth < 4:
        successor = _resolve(
            tasks,
            numbers,
            receipts,
            entry.replaced_by,
            depth + 1,
        )
        if successor.resolved:
            return Resolution(reference, successor.target, None, "receipt", entry)
        return Resolution(
            reference,
            None,
            "is superseded and its recorded successor does not resolve",
            "receipt",
            entry,
        )
    if entry.outcome == "cancelled":
        return Resolution(
            reference,
            None,
            "is cancelled by an archive receipt, and a cancelled prerequisite "
            "never satisfies a dependent",
            "receipt",
            entry,
        )
    if entry.outcome == "archived":
        return Resolution(
            reference,
            None,
            "is retired by an archive receipt with outcome 'archived', which "
            "records a move rather than a proof",
            "receipt",
            entry,
        )
    return Resolution(
        reference,
        None,
        f"is retired by an archive receipt whose outcome {entry.outcome!r} "
        "satisfies no dependent",
        "receipt",
        entry,
    )


def _resolve(
    tasks: Mapping[str, TaskRecord],
    numbers: Mapping[str, tuple[str, ...]],
    receipts: ReceiptLedger,
    reference: str,
    depth: int,
) -> Resolution:
    """Resolve one reference to an exact id, an ambiguity or a named problem.

    An exact declaration wins: a reference that spells a declared id resolves to
    that id. A derived form - a stem, a ``TASK_`` prefix or a padded number - is
    resolved by its number, and a number two ids claim is refused as ambiguous
    rather than guessed.
    """
    cleaned = _clean_reference(reference)
    if cleaned in tasks:
        return Resolution(reference, cleaned, None, "task")
    text = normalise_reference(reference)
    candidates = _number_candidates(numbers, text)
    if len(candidates) == 1:
        return Resolution(reference, candidates[0], None, "task")
    if len(candidates) > 1:
        shown = ", ".join(repr(candidate) for candidate in candidates)
        return Resolution(
            reference,
            None,
            f"is an ambiguous legacy reference: {text!r} matches {shown}",
            "ambiguous",
        )
    if text in tasks:
        return Resolution(reference, text, None, "task")
    receipt = _receipt_resolution(receipts, tasks, numbers, reference, depth)
    if receipt is not None:
        return receipt
    return Resolution(
        reference,
        None,
        "is neither a task in either queue nor a retired id with an archive "
        "receipt",
        "unresolved",
    )


def _prerequisite_references(record: TaskRecord) -> tuple[str, ...]:
    """Return the references that gate a task, in a deterministic order.

    ``depends_on`` is the declared prerequisite set. A ``blocked_by`` entry that
    names a task is the same gate; free text there is an external blocker and
    is handled by readiness instead of the graph. Duplicates keep their first
    position so a reference is reported once.
    """
    references: list[str] = []
    for reference in record.depends_on:
        if reference not in references:
            references.append(reference)
    for reference in record.blocked_by:
        if not is_task_reference(reference) or reference in references:
            continue
        references.append(reference)
    return tuple(references)


def _external_blockers(record: TaskRecord) -> tuple[str, ...]:
    """Return the free-text ``blocked_by`` entries of a task."""
    return tuple(
        reference
        for reference in record.blocked_by
        if not is_task_reference(reference)
    )


def _detect_cycles(
    edges: Mapping[str, tuple[str, ...]],
) -> dict[str, tuple[str, ...]]:
    """Return one cycle path per task that participates in a dependency cycle."""
    cycles: dict[str, tuple[str, ...]] = {}
    colour: dict[str, int] = {}

    def visit(node: str, stack: list[str]) -> None:
        colour[node] = 1
        stack.append(node)
        for target in edges.get(node, ()):
            if colour.get(target) == 1:
                path = tuple([*stack[stack.index(target) :], target])
                for member in path:
                    cycles.setdefault(member, path)
            elif colour.get(target, 0) == 0:
                visit(target, stack)
        stack.pop()
        colour[node] = 2

    for node in sorted(edges):
        if colour.get(node, 0) == 0:
            visit(node, [])
    return cycles


def _dependency_depth(
    task_id: str,
    edges: Mapping[str, tuple[str, ...]],
    cache: dict[str, int],
    stack: frozenset[str],
) -> int:
    """Return the length of the longest prerequisite chain below ``task_id``."""
    if task_id in cache:
        return cache[task_id]
    if task_id in stack:
        return 0
    longest = 0
    for target in edges.get(task_id, ()):
        longest = max(
            longest,
            _dependency_depth(target, edges, cache, stack | {task_id}) + 1,
        )
    cache[task_id] = longest
    return longest


def build_graph(corpus: Corpus) -> TaskGraph:
    """Build the derived graph from one loaded corpus."""
    tasks: dict[str, TaskRecord] = {}
    numbers: dict[str, list[str]] = {}
    for record in corpus.tasks:
        tasks[record.id] = record
        if record.number is not None:
            numbers.setdefault(str(record.number), []).append(record.id)
    number_index = {
        key: tuple(sorted(set(ids))) for key, ids in numbers.items()
    }
    milestones = (
        {row.id: row for row in corpus.registry.milestones}
        if corpus.registry is not None
        else {}
    )
    objectives = (
        corpus.objectives.objectives if corpus.objectives is not None else ()
    )
    parent_ids = sorted(
        {
            record.batch_parent
            for record in corpus.tasks
            if record.batch_parent is not None
        }
    )
    batch_children = {
        parent_id: tuple(child.id for child in corpus.children_of(parent_id))
        for parent_id in parent_ids
    }

    prereq: dict[str, tuple[Resolution, ...]] = {}
    verified: dict[str, tuple[Resolution, ...]] = {}
    problems: dict[str, tuple[Resolution, ...]] = {}
    edges: dict[str, tuple[str, ...]] = {}
    for record in corpus.tasks:
        resolutions: list[Resolution] = []
        for reference in _prerequisite_references(record):
            resolution = _resolve(
                tasks,
                number_index,
                corpus.receipts,
                reference,
                0,
            )
            if resolution.target == record.id:
                resolution = Resolution(
                    reference,
                    record.id,
                    "depends on itself",
                    "self",
                    resolution.receipt,
                )
            resolutions.append(resolution)
        prereq[record.id] = tuple(resolutions)
        problems[record.id] = tuple(
            resolution for resolution in resolutions if not resolution.resolved
        )
        edges[record.id] = tuple(
            resolution.target
            for resolution in resolutions
            if resolution.resolved
            and resolution.kind == "task"
            and resolution.target is not None
        )
        verified[record.id] = tuple(
            _resolve(tasks, number_index, corpus.receipts, reference, 0)
            for reference in record.verifies
        )
    verified_problems = {
        record.id: tuple(
            resolution
            for resolution in verified[record.id]
            if not resolution.resolved
            and is_task_reference(resolution.reference)
        )
        for record in corpus.tasks
    }
    for task_id, extra in verified_problems.items():
        present = {item.reference for item in problems.get(task_id, ())}
        merged = list(problems.get(task_id, ()))
        for item in extra:
            if item.reference in present:
                continue
            present.add(item.reference)
            merged.append(item)
        problems[task_id] = tuple(merged)

    cycles = _detect_cycles(edges)
    cache: dict[str, int] = {}
    depths = {
        task_id: _dependency_depth(task_id, edges, cache, frozenset())
        for task_id in tasks
    }
    return TaskGraph(
        tasks=tasks,
        numbers=number_index,
        milestones=milestones,
        objectives=objectives,
        receipts=corpus.receipts,
        prerequisites=prereq,
        verifications=verified,
        problems=problems,
        depths=depths,
        cycles=cycles,
        batch_children=batch_children,
    )


# ---------------------------------------------------------------------------
# Batches: the entry, the members and the two readiness answers
# ---------------------------------------------------------------------------


def _is_member(record: TaskRecord) -> bool:
    """Return whether a record belongs to a batch rather than being an entry."""
    return record.batch_parent is not None


def _has_members(graph: TaskGraph, record: TaskRecord) -> bool:
    """Return whether ``record`` is the parent of at least one member."""
    return bool(graph.batch_children.get(record.id))


def _batch_started(record: TaskRecord) -> bool:
    """Return whether a batch parent has been dispatched.

    A ``pending`` parent has not started, so its members have no internal ready
    work. ``in-progress`` is the dispatch-time state; a terminal parent has
    finished executing, so the members answer for themselves.
    """
    status = record.status.strip().lower()
    return status == "in-progress" or status in TERMINAL_STATUSES


def resolve_entry(graph: TaskGraph, reference: str) -> Resolution:
    """Resolve a dispatch request to the record that owns it.

    A request that names a batch member resolves to its parent, because the
    parent is the only dispatchable unit of a batch. A request that names an
    independent task, or a parent, resolves to itself. Prerequisite resolution
    stays exact: only a dispatch answered through here is rewritten.
    """
    resolution = graph.resolve(reference)
    target = resolution.target
    if not resolution.resolved or target is None or resolution.receipt is not None:
        return resolution
    record = graph.tasks.get(target)
    parent_id = record.batch_parent if record is not None else None
    if parent_id is None:
        return resolution
    return Resolution(reference, parent_id, None, ENTRY_KIND, resolution.receipt)


def internal_readiness(
    graph: TaskGraph,
    parent_id: str,
) -> tuple[Readiness, ...]:
    """Return each member of one batch with its own readiness, in dispatch order.

    This is the sibling-order answer, not the dispatch answer: it is asked of
    one batch and never lists anything outside it. A member is ready when its
    sibling prerequisites are satisfied and the parent has started, so a
    ``pending`` parent has no internal ready work - it has not been dispatched.
    """
    members = graph.children_of(parent_id)
    parent = graph.tasks.get(parent_id)
    if parent is None or not _batch_started(parent):
        reason = (
            f"waits for batch {parent_id!r} to start; members are dispatched by "
            "their parent and never independently"
        )
        return tuple(
            Readiness(record.id, PENDING, (reason,)) for record in members
        )
    return tuple(
        _readiness(graph, record.id, frozenset()) for record in members
    )


def internal_ready_tasks(
    graph: TaskGraph,
    parent_id: str,
) -> tuple[TaskRecord, ...]:
    """Return the members of one batch that may start next, in dispatch order."""
    answers = {
        answer.task_id: answer
        for answer in internal_readiness(graph, parent_id)
    }
    return tuple(
        record
        for record in graph.children_of(parent_id)
        if answers[record.id].is_ready
    )


# ---------------------------------------------------------------------------
# Ordering
# ---------------------------------------------------------------------------


def ordering_key(graph: TaskGraph, record: TaskRecord) -> tuple[Any, ...]:
    """Return the deterministic dispatch key of one task.

    Priority weight first (descending), then dependency depth (a shallower task
    is more upstream), then the numeric id, then the path. The numeric prefix is
    only the third tie-breaker, so a ready ``high`` task is chosen over a
    lower-numbered blocked one and the order cannot drift between runs.
    """
    return (
        -priority_weight(record.priority),
        graph.depths.get(record.id, 0),
        record.number is None,
        record.number or 0,
        record.source_path,
    )


def task_label(record: TaskRecord) -> str:
    """Return ``id - title`` for a rendered next action."""
    title = " ".join((record.title or "").split())
    return f"{record.id} - {title}" if title else record.id


# ---------------------------------------------------------------------------
# Readiness
# ---------------------------------------------------------------------------


def _milestone_problem(
    graph: TaskGraph,
    record: TaskRecord,
) -> str | None:
    """Return why a task's declared milestone takes no work, or ``None``."""
    name = (record.roadmap_milestone or "").strip()
    if not name:
        return None
    milestone = graph.milestones.get(name)
    if milestone is None:
        return f"claims milestone {name!r}, which is not in the registry"
    if milestone.status in CLOSED_MILESTONE_STATUSES:
        return (
            f"belongs to milestone {name!r}, which is {milestone.status} and "
            "takes no new work"
        )
    if milestone.status == "blocked":
        blocker = " ".join((milestone.blocked_by or "").split())
        detail = f": {blocker}" if blocker else ""
        return f"belongs to milestone {name!r}, which is blocked{detail}"
    return None


def _unreleased_verdict(record: TaskRecord) -> str | None:
    """Return why a delivered research task releases no dependent."""
    kind = (record.type or "").strip().lower()
    if kind not in RESEARCH_TYPES:
        return None
    verdict = record.research_verdict
    if verdict is None:
        return (
            f"is a {kind} task whose research_verdict is not recorded, so its "
            "dependent is not released"
        )
    if verdict not in RELEASING_VERDICTS:
        return (
            f"closed with research_verdict {verdict!r}, which releases no "
            "dependent"
        )
    undisposed = [
        item.id for item in record.residual_items if not item.disposition.strip()
    ]
    if undisposed:
        return (
            "has residual items without a disposition: "
            f"{', '.join(undisposed)}"
        )
    return None


def _is_batch_parent(record: TaskRecord) -> bool:
    """Return whether ``record`` is a ``type: batch`` parent."""
    return (record.type or "").strip().lower() == BATCH_TYPE


def _batch_of(record: TaskRecord) -> str | None:
    """Return the batch id ``record`` belongs to, member or parent."""
    if record.batch_parent is not None:
        return record.batch_parent
    return record.id if _is_batch_parent(record) else None


def _crosses_batch(record: TaskRecord, dependent: TaskRecord) -> bool:
    """Return whether ``record``'s batch lies outside ``dependent``'s own batch.

    A member's ``done`` orders its siblings inside the batch - that is the
    internal-readiness answer - but it never proves anything to work outside the
    batch. Membership is not scheduling, so only a crossing prerequisite is
    answered by the parent's integrated acceptance.
    """
    batch = _batch_of(record)
    if batch is None:
        return False
    if dependent.batch_parent == batch or dependent.id == batch:
        return False
    return True


def _member_open(record: TaskRecord) -> bool:
    """Return whether one member is still open in the settled corpus.

    The closure helper's settled-corpus rule: a member is terminal only when it
    is out of ``todo/`` *and* its declared status is terminal. This mirrors the
    helper's own ``BATCH-MEMBER-REOPENED`` condition rather than deciding a
    second closure rule.
    """
    return queue_of(record) == OPEN_QUEUE or not record.is_terminal


def integrated_acceptance_refusal(
    graph: TaskGraph,
    parent: TaskRecord,
) -> str | None:
    """Return the closure code that refuses ``parent``'s integrated acceptance.

    The parent reaches ``done/`` only because the closure helper (task 408)
    accepted its integrated closure; every other refusal is decided at move
    time. The one refusal a settled corpus can still produce is a member
    reopened after the parent closed, which the helper reports as
    :data:`BATCH_MEMBER_REOPENED`. A parent whose closure state is not ``done``
    makes no integrated-acceptance claim, so the helper's batch rules do not
    apply to it and this function answers ``None``.
    """
    closure = parent.closure
    if closure is None or closure.state != "done":
        return None
    for member in graph.children_of(parent.id):
        if _member_open(member):
            return BATCH_MEMBER_REOPENED
    return None


def _batch_satisfaction(
    graph: TaskGraph,
    target: TaskRecord,
) -> tuple[str, str | None]:
    """Answer a crossing prerequisite through its parent's integrated acceptance.

    A member's own terminal state is never the proof: the dependent is released
    only when the parent records the integrated acceptance and no settled-corpus
    refusal stands. While the parent executes the answer is ``pending`` and names
    the missing acceptance rather than a missing task, and a ``done`` parent the
    helper refuses answers ``blocked`` with the parent id and the code.
    """
    parent_id = _batch_of(target)
    assert parent_id is not None  # a batch record always names one
    parent = graph.tasks.get(parent_id)
    if parent is None:
        return (
            "blocked",
            f"prerequisite {target.id} belongs to batch {parent_id!r}, which is "
            "not in either queue",
        )
    if parent.status.strip().lower() == "cancelled":
        return (
            "blocked",
            f"prerequisite {parent_id} is cancelled and never satisfies a dependent",
        )
    if not _delivered(parent):
        return "pending", f"{parent_id} integrated acceptance"
    refusal = integrated_acceptance_refusal(graph, parent)
    if refusal is not None:
        return (
            "blocked",
            f"prerequisite {parent_id} recorded done, but its integrated "
            f"acceptance is refused with {refusal}",
        )
    return "satisfied", None


def _record_satisfaction(
    graph: TaskGraph,
    record: TaskRecord,
    stack: frozenset[str],
) -> tuple[str, str | None]:
    """Answer one prerequisite that is not answered by a batch's acceptance."""
    status = record.status.strip().lower()
    if status == "cancelled":
        return (
            "blocked",
            f"prerequisite {record.id} is cancelled and never satisfies a dependent",
        )
    if status == "superseded":
        return (
            "blocked",
            f"prerequisite {record.id} is superseded and names no live successor",
        )
    if _delivered(record):
        unreleased = _unreleased_verdict(record)
        if unreleased is not None:
            return "blocked", f"prerequisite {record.id} {unreleased}"
        return "satisfied", None
    if record.id in stack:
        return "blocked", f"prerequisite {record.id} forms a dependency cycle"
    answer = _readiness(graph, record.id, stack)
    if answer.state == BLOCKED:
        reason = answer.reasons[0] if answer.reasons else "it is blocked"
        return "blocked", f"prerequisite {record.id} is blocked: {reason}"
    return "pending", record.id


def _satisfaction(
    graph: TaskGraph,
    resolution: Resolution,
    stack: frozenset[str],
    dependent: TaskRecord,
) -> tuple[str, str | None]:
    """Return ``(satisfied|pending|blocked, detail)`` for one prerequisite."""
    if resolution.receipt is not None and resolution.resolved:
        return "satisfied", None
    if not resolution.resolved:
        return (
            "blocked",
            f"prerequisite {resolution.reference!r} {resolution.problem}",
        )
    target = resolution.target
    assert target is not None  # a resolved reference always names an identity
    record = graph.tasks.get(target)
    if record is None:
        return "satisfied", None
    if _crosses_batch(record, dependent):
        return _batch_satisfaction(graph, record)
    return _record_satisfaction(graph, record, stack)


def _readiness(
    graph: TaskGraph,
    task_id: str,
    stack: frozenset[str],
) -> Readiness:
    """Return the readiness answer for one task without re-entering a cycle."""
    record = graph.tasks.get(task_id)
    if record is None:
        return Readiness(
            task_id,
            BLOCKED,
            (f"task {task_id!r} is not in either queue",),
        )
    status = record.status.strip().lower()
    if status == "cancelled":
        return Readiness(task_id, COMPLETED, ("the task is cancelled",))
    if status == "superseded":
        return Readiness(task_id, COMPLETED, ("the task is superseded",))
    if status == "done" and queue_of(record) != DONE_QUEUE:
        return Readiness(
            task_id,
            AWAITING_ACCEPTANCE,
            ("the record is implemented but still queued in todo/",),
        )
    if _delivered(record):
        unreleased = _unreleased_verdict(record)
        if unreleased is not None:
            return Readiness(task_id, AWAITING_DECISION, (unreleased,))
        return Readiness(task_id, COMPLETED, ())
    cycle = graph.cycles.get(task_id)
    if cycle is not None:
        return Readiness(
            task_id,
            BLOCKED,
            (f"is in a dependency cycle: {' -> '.join(cycle)}",),
            (),
            (),
        )
    external = _external_blockers(record)
    reasons: list[str] = [
        f"external blocker: {text}" for text in external
    ]
    milestone = _milestone_problem(graph, record)
    if milestone is not None:
        reasons.append(milestone)
    unsatisfied: list[str] = []
    for resolution in graph.prerequisites.get(task_id, ()):
        state, detail = _satisfaction(
            graph, resolution, stack | {task_id}, record
        )
        if state == "satisfied":
            continue
        if state == "pending":
            unsatisfied.append(detail or resolution.reference)
        else:
            reasons.append(detail or resolution.reference)
    if reasons:
        return Readiness(
            task_id,
            BLOCKED,
            tuple(reasons),
            tuple(unsatisfied),
            external,
        )
    if status == "blocked":
        return Readiness(
            task_id,
            BLOCKED,
            (
                "is declared blocked but records no blocker and no unmet "
                "prerequisite",
            ),
            tuple(unsatisfied),
        )
    if unsatisfied:
        return Readiness(
            task_id,
            PENDING,
            tuple(f"waits on {name}" for name in unsatisfied),
            tuple(unsatisfied),
        )
    if status == "in-progress":
        return Readiness(task_id, IN_PROGRESS, ())
    return Readiness(task_id, READY, ())


def global_readiness(graph: TaskGraph, task_id: str) -> Readiness:
    """Return the dispatch answer for a request naming ``task_id``.

    The unit of the global answer is the entry: a batch parent or an independent
    task. A request that names a member answers with its parent's state and says
    so, because only the parent is dispatchable; a member is therefore never
    ready in this answer. The internal answer for a member is
    :func:`internal_readiness`, which is a different question.
    """
    record = graph.tasks.get(task_id)
    parent_id = record.batch_parent if record is not None else None
    if parent_id is None or parent_id == task_id:
        return _readiness(graph, task_id, frozenset())
    parent = _readiness(graph, parent_id, frozenset())
    return Readiness(
        task_id,
        PENDING,
        (
            f"is a member of batch {parent_id!r}, whose readiness is "
            f"{parent.state}; only the parent is dispatchable",
            *parent.reasons,
        ),
        parent.unsatisfied,
        parent.external_blockers,
    )


def readiness(graph: TaskGraph, task_id: str) -> Readiness:
    """Return the global (dispatch) readiness answer for ``task_id``.

    Kept as the public name every consumer already calls; it delegates to
    :func:`global_readiness` so the dispatch rule has one implementation.
    """
    return global_readiness(graph, task_id)


def prerequisite_state(
    graph: TaskGraph, dependent: TaskRecord, resolution: Resolution
) -> tuple[str, str | None]:
    """Return readiness's state and reason for one prerequisite."""
    return _satisfaction(graph, resolution, frozenset({dependent.id}), dependent)


def ready_tasks(
    graph: TaskGraph,
    *,
    milestone_id: str | None = None,
    objective_id: str | None = None,
) -> tuple[TaskRecord, ...]:
    """Return the dispatchable entries in the deterministic order.

    This is the single choke point for batch membership: only an entry - a batch
    parent or an independent task - is ever listed, so a member cannot reach the
    Now block, an objective continuation or dispatch selection by any consumer.
    """
    return tuple(
        record
        for record in graph.open_tasks(
            milestone_id=milestone_id,
            objective_id=objective_id,
        )
        if not _is_member(record) and readiness(graph, record.id).is_ready
    )


# ---------------------------------------------------------------------------
# Continuation
# ---------------------------------------------------------------------------


def _today() -> date:
    """Return today's date through one seam a test can monkeypatch."""
    return date.today()


def trigger_met(graph: TaskGraph, trigger: str | None) -> bool:
    """Return whether a planned stage's trigger has been met.

    A trigger is met when it is an ISO date that has passed, or when it names a
    task that is delivered. A free-text trigger is never silently met: an
    unevaluable condition stays an open stage instead of becoming a success.
    """
    text = " ".join((trigger or "").split())
    if not text:
        return False
    if _ISO_DATE.match(text):
        try:
            return date.fromisoformat(text) <= _today()
        except ValueError:
            return False
    if not is_task_reference(text):
        return False
    resolution = graph.resolve(text)
    if not resolution.resolved:
        return False
    if resolution.receipt is not None:
        return True
    record = graph.tasks.get(resolution.target or "")
    return record is not None and _delivered(record)


def _due_elapsed(value: Any) -> bool:
    """Return whether a declared due date has passed."""
    return isinstance(value, date) and value < _today()


def objective_continuation(
    graph: TaskGraph,
    objective: ObjectiveRecord,
) -> Continuation | None:
    """Return what continues an active objective, or ``None`` when nothing does.

    Ready work is derived from the graph; only the non-derivable part is read
    from the objective's stored ``continuation``. A cancelled prerequisite, a
    cycle, a dead end or an open task that does not name the objective never
    counts as its continuation.
    """
    if objective.state != "active":
        return None
    ready = ready_tasks(graph, objective_id=objective.id)
    if ready:
        head = ready[0]
        return Continuation(
            "task",
            task_label(head),
            objective.owner,
            (head.id,),
        )
    stored = objective.continuation
    if stored is None:
        return None
    if stored.kind == "planned_stage":
        met = trigger_met(graph, stored.trigger)
        trigger = stored.trigger or ""
        state = "trigger met" if met else f"trigger: {trigger}"
        return Continuation(
            "planned_stage",
            f"{stored.title} ({state})",
            stored.owner,
            (),
            (trigger,),
        )
    if stored.kind == "pending_decision":
        return Continuation(
            "pending_decision",
            f"{stored.title} (decision: {stored.decision_request or ''})".strip(),
            stored.owner,
        )
    if stored.kind == "blocker":
        return Continuation(
            "blocker",
            f"{stored.title} (missing: {stored.missing_input or ''})".strip(),
            stored.owner,
            (),
            (stored.missing_input or "",),
        )
    return Continuation("acceptance_gate", stored.title, stored.owner)


def _batch_continuation(
    graph: TaskGraph,
    parent: TaskRecord,
    owner: str,
) -> Continuation:
    """Return what an executing batch waits for, always naming the parent.

    The parent is the only dispatchable unit, so the milestone's next action
    names it and never a member as if the member were independent. The internal
    order is still the answer to "which member starts next", so it is quoted
    beside the parent rather than in place of it.
    """
    answers = internal_readiness(graph, parent.id)
    ready = [answer for answer in answers if answer.is_ready]
    if ready:
        member = graph.tasks.get(ready[0].task_id)
        label = task_label(member) if member is not None else ready[0].task_id
        return Continuation(
            "task",
            f"{parent.id} in progress; next member {label}",
            owner,
            (parent.id, ready[0].task_id),
        )
    blocked = [answer for answer in answers if answer.state == BLOCKED]
    if blocked:
        answer = blocked[0]
        if answer.external_blockers:
            text = answer.external_blockers[0]
        elif answer.reasons:
            text = answer.reasons[0]
        else:
            text = "its prerequisites are not met"
        return Continuation(
            "blocker",
            f"{parent.id} blocked - member {answer.task_id}: {text}",
            owner,
            (parent.id,),
            answer.unsatisfied,
        )
    members = graph.children_of(parent.id)
    remaining = [record for record in members if _is_open(record)]
    if members and not remaining:
        return Continuation(
            "acceptance_gate",
            f"Acceptance gate: all {len(members)} member(s) of {parent.id} are "
            "delivered; the integrated acceptance is pending",
            owner,
            (parent.id,),
        )
    first = answers[0] if answers else None
    waiting = (
        ", ".join(first.unsatisfied) if first is not None and first.unsatisfied
        else "open work"
    )
    return Continuation(
        "pending_work",
        f"{parent.id} in progress; members wait on {waiting}",
        owner,
        (parent.id,),
        () if first is None else first.unsatisfied,
    )


def _refused_batch_parents(
    graph: TaskGraph,
    milestone_id: str,
) -> tuple[tuple[str, str], ...]:
    """Return each done batch parent of the milestone the helper refuses.

    The pair is ``(parent id, refusal code)`` in dispatch order, so a milestone
    whose only remaining work is a refused integrated acceptance names the
    parent and the code rather than reporting a generic acceptance gate.
    """
    refused: list[tuple[str, str]] = []
    for record in graph.milestone_tasks(milestone_id):
        if not _is_batch_parent(record) or not _delivered(record):
            continue
        code = integrated_acceptance_refusal(graph, record)
        if code is not None:
            refused.append((record.id, code))
    return tuple(refused)


def milestone_continuation(
    graph: TaskGraph,
    milestone_id: str,
) -> Continuation:
    """Return what a current milestone waits for next.

    A milestone never renders an empty cell while it holds current work: when
    nothing is ready the answer is the owning blocker, the pending decision or
    the acceptance gate, with the milestone owner named. The scan runs over
    entries only, so a batch is answered by its parent and never by a member.
    """
    milestone = graph.milestones.get(milestone_id)
    owner = milestone.owner if milestone is not None else ""
    if milestone is None:
        return Continuation(
            "pending_decision",
            f"No registered milestone {milestone_id!r}; owner must register it",
            owner,
        )
    if milestone.status == "blocked" and milestone.blocked_by:
        return Continuation("blocker", milestone.blocked_by, owner)
    ready = ready_tasks(graph, milestone_id=milestone_id)
    if ready:
        head = ready[0]
        return Continuation("task", task_label(head), owner, (head.id,))
    refused = _refused_batch_parents(graph, milestone_id)
    if refused:
        parent_id, code = refused[0]
        return Continuation(
            "blocker",
            f"{parent_id} recorded done, but its integrated acceptance is "
            f"refused with {code}; the parent must reopen or the member must "
            "close again",
            owner,
            (parent_id,),
        )
    open_members = graph.open_tasks(milestone_id=milestone_id)
    if not open_members:
        delivered = len(graph.milestone_tasks(milestone_id))
        if milestone.status == "in-progress":
            return Continuation(
                "acceptance_gate",
                f"Acceptance gate: no open task; {delivered} delivered task(s) "
                "await acceptance",
                owner,
            )
        return Continuation(
            "pending_decision",
            "No open task names this milestone; owner must plan work or record "
            "the decision",
            owner,
        )
    entries = [record for record in open_members if not _is_member(record)]
    if not entries:
        parent_id = open_members[0].batch_parent or ""
        return Continuation(
            "pending_work",
            f"{parent_id} is no longer open while its members are; the owner must "
            "reconcile the batch",
            owner,
            (parent_id,),
        )
    reports = [
        (record, readiness(graph, record.id)) for record in entries
    ]
    blocked = [
        (record, answer) for record, answer in reports if answer.state == BLOCKED
    ]
    if blocked:
        record, answer = min(
            blocked,
            key=lambda pair: ordering_key(graph, pair[0]),
        )
        if answer.external_blockers:
            text = answer.external_blockers[0]
        elif answer.reasons:
            text = answer.reasons[0]
        else:
            text = "its prerequisites are not met"
        return Continuation(
            "blocker",
            f"{record.id} blocked - {text}",
            owner,
            (record.id,),
            answer.unsatisfied,
        )
    record, answer = min(reports, key=lambda pair: ordering_key(graph, pair[0]))
    if answer.state == IN_PROGRESS and _has_members(graph, record):
        return _batch_continuation(graph, record, owner)
    waiting = ", ".join(answer.unsatisfied) if answer.unsatisfied else "open work"
    return Continuation(
        "pending_work",
        f"{record.id} waits on {waiting}",
        owner,
        (record.id,),
        answer.unsatisfied,
    )


# ---------------------------------------------------------------------------
# Integrity and continuity findings
# ---------------------------------------------------------------------------


def _batch_edge_reason(
    source: TaskRecord,
    parent_id: str | None,
    target: TaskRecord,
) -> tuple[str | None, str]:
    """Return why one scheduling edge crosses a batch boundary, if it does.

    ``None`` means the edge is inside one batch or between independent tasks and
    is an ordinary prerequisite. A parent and its own member never schedule each
    other, and an external dependency belongs on the parent, which gates the
    whole batch.
    """
    if parent_id is None:
        if target.batch_parent == source.id:
            return (
                "is a member of this batch; a parent coordinates its members "
                "through membership, never through a scheduling edge",
                BATCH_EDGE_ACTION,
            )
        return None, ""
    if target.batch_parent == parent_id or target.id == source.id:
        return None, ""
    if target.id == parent_id:
        return (
            f"is the batch parent {parent_id!r}; a member schedules work with "
            "its siblings, never with its parent",
            BATCH_EDGE_ACTION,
        )
    return (
        f"is outside batch {parent_id!r}; an external dependency attaches to the "
        "parent, which gates the whole batch",
        BATCH_EXTERNAL_ACTION,
    )


def _dependency_findings(graph: TaskGraph) -> list[IntegrityFinding]:
    """Return one finding per invalid prerequisite reference.

    A batch adds three scheduling refusals to the same class: an edge between a
    parent and its own member in either direction, and a member's reference
    outside its own batch. Membership is not a dependency, so an external
    dependency is expressed on the parent and never on a member.
    """
    findings: list[IntegrityFinding] = []
    seen: set[tuple[str, str]] = set()
    batch_seen: set[tuple[str, str]] = set()
    for task_id in sorted(graph.tasks):
        source = graph.tasks[task_id]
        parent_id = source.batch_parent
        for resolution in graph.problems.get(task_id, ()):
            key = (task_id, resolution.reference)
            if key in seen:
                continue
            seen.add(key)
            findings.append(
                IntegrityFinding(
                    CHECK_DEPENDENCY,
                    task_id,
                    resolution.problem or "does not resolve",
                    PROMOTION_OWNERS[CHECK_DEPENDENCY],
                    RESOLVE_ACTION,
                    resolution.reference,
                )
            )
        for resolution in graph.prerequisites.get(task_id, ()):
            if not resolution.resolved:
                continue
            target = graph.tasks.get(resolution.target or "")
            if target is not None and resolution.receipt is None:
                reason, action = _batch_edge_reason(source, parent_id, target)
                key = (task_id, resolution.reference)
                if reason is not None and key not in batch_seen:
                    batch_seen.add(key)
                    findings.append(
                        IntegrityFinding(
                            CHECK_DEPENDENCY,
                            task_id,
                            reason,
                            PROMOTION_OWNERS[CHECK_DEPENDENCY],
                            action,
                            resolution.reference,
                        )
                    )
            if target is None or resolution.receipt is not None:
                continue
            status = target.status.strip().lower()
            if status not in {"cancelled", "superseded"}:
                continue
            key = (task_id, resolution.reference)
            if key in seen:
                continue
            seen.add(key)
            reason = (
                "is cancelled and never satisfies a dependent"
                if status == "cancelled"
                else "is superseded and names no live successor"
            )
            findings.append(
                IntegrityFinding(
                    CHECK_DEPENDENCY,
                    task_id,
                    reason,
                    PROMOTION_OWNERS[CHECK_DEPENDENCY],
                    RESOLVE_ACTION,
                    resolution.reference,
                )
            )
    return findings


def _cycle_batch(graph: TaskGraph, path: tuple[str, ...]) -> str | None:
    """Return the batch a cycle stays inside, or ``None`` for a global cycle."""
    parents = {
        graph.tasks[member].batch_parent
        for member in path[:-1]
        if member in graph.tasks
    }
    if len(parents) != 1:
        return None
    return parents.pop()


def _cycle_findings(graph: TaskGraph) -> list[IntegrityFinding]:
    """Return one finding per dependency cycle, naming the cycle path.

    A cycle whose every node belongs to one batch is reported as an internal
    batch cycle: it orders no member inside that batch and is repaired by a
    different owner than a cycle in the external graph. Both name the path.
    """
    findings: list[IntegrityFinding] = []
    reported: set[tuple[str, ...]] = set()
    for task_id in sorted(graph.cycles):
        path = graph.cycles[task_id]
        if path in reported:
            continue
        reported.add(path)
        parent_id = _cycle_batch(graph, path)
        reason = (
            f"forms the dependency cycle {' -> '.join(path)}"
            if parent_id is None
            else f"forms the internal batch cycle {' -> '.join(path)} inside "
            f"batch {parent_id!r}"
        )
        findings.append(
            IntegrityFinding(
                CHECK_DEPENDENCY,
                path[0],
                reason,
                PROMOTION_OWNERS[CHECK_DEPENDENCY],
                "break the cycle by repairing one edge with its reason",
            )
        )
    return findings


def _hierarchy_cycles(
    tasks: Mapping[str, TaskRecord],
) -> dict[str, tuple[str, ...]]:
    """Return one ``batch_parent`` chain per hierarchy cycle, keyed by member.

    The walk keeps its own visited set, so a chain that closes is reported and
    the traversal terminates: no `batch_parent` fixture can make the graph
    recurse through a hierarchy cycle.
    """
    cycles: dict[str, tuple[str, ...]] = {}
    for start in sorted(tasks):
        path: list[str] = []
        positions: dict[str, int] = {}
        node: str | None = start
        while node is not None and node in tasks:
            if node in positions:
                cycle = tuple(path[positions[node] :] + [node])
                for member in cycle:
                    cycles.setdefault(member, cycle)
                break
            positions[node] = len(path)
            path.append(node)
            node = tasks[node].batch_parent
    return cycles


def _hierarchy_findings(graph: TaskGraph) -> list[IntegrityFinding]:
    """Return one finding per invalid ``batch_parent`` chain.

    A chain longer than one parent is refused even when it does not close: the
    schema keeps one level, and a member of a member hides which batch owns the
    work. A chain that closes is a hierarchy cycle and is reported with its path
    instead of as two nested members.
    """
    findings: list[IntegrityFinding] = []
    cycles = _hierarchy_cycles(graph.tasks)
    reported: set[tuple[str, ...]] = set()
    for task_id in sorted(cycles):
        path = cycles[task_id]
        if path in reported:
            continue
        reported.add(path)
        findings.append(
            IntegrityFinding(
                CHECK_DEPENDENCY,
                path[0],
                f"forms the batch hierarchy cycle {' -> '.join(path)}; a "
                "batch_parent chain longer than one is refused",
                PROMOTION_OWNERS[CHECK_DEPENDENCY],
                BATCH_HIERARCHY_ACTION,
            )
        )
    for task_id in sorted(graph.tasks):
        if task_id in cycles:
            continue
        parent_id = graph.tasks[task_id].batch_parent
        parent = graph.tasks.get(parent_id) if parent_id is not None else None
        if parent is None or parent.batch_parent is None:
            continue
        findings.append(
            IntegrityFinding(
                CHECK_DEPENDENCY,
                task_id,
                f"is a member of {parent_id!r}, which is itself a member of "
                f"{parent.batch_parent!r}; a batch_parent chain longer than one "
                "is refused",
                PROMOTION_OWNERS[CHECK_DEPENDENCY],
                BATCH_HIERARCHY_ACTION,
            )
        )
    return findings


def _dead_batch_findings(graph: TaskGraph) -> list[IntegrityFinding]:
    """Return one finding per executing batch that can start no member.

    A parent is ``in-progress`` because dispatch started it. If every member is
    still ``pending`` and no member is ready, the batch was dispatched into a
    state where nothing can run: that is a defect, not a readiness answer, and
    the milestone's next action must not present it as pending work.
    """
    findings: list[IntegrityFinding] = []
    for parent_id in sorted(graph.batch_children):
        parent = graph.tasks.get(parent_id)
        if parent is None or parent.status.strip().lower() != "in-progress":
            continue
        members = graph.children_of(parent_id)
        if not members:
            continue
        if any(
            member.status.strip().lower() != "pending" for member in members
        ):
            continue
        if any(
            answer.is_ready for answer in internal_readiness(graph, parent_id)
        ):
            continue
        milestone = graph.milestone_of(parent)
        findings.append(
            IntegrityFinding(
                CHECK_DEPENDENCY,
                parent_id,
                "is in progress while every member is pending and no member is "
                "ready, so the batch has no internal work to start",
                milestone.owner if milestone is not None else "planner",
                BATCH_DEAD_ACTION,
            )
        )
    return findings


def _priority_findings(graph: TaskGraph) -> list[IntegrityFinding]:
    """Return one finding per priority value outside the closed table."""
    findings: list[IntegrityFinding] = []
    for task_id in sorted(graph.tasks):
        record = graph.tasks[task_id]
        value = (record.priority or "").strip()
        if not value or value.lower() in PRIORITY_WEIGHTS:
            continue
        milestone = graph.milestone_of(record)
        owner = milestone.owner if milestone is not None else "planner"
        findings.append(
            IntegrityFinding(
                CHECK_PRIORITY,
                task_id,
                f"declares priority {value!r}, which the closed priority table "
                "does not know",
                owner,
                PRIORITY_ACTION,
            )
        )
    return findings


def _objective_findings(graph: TaskGraph) -> list[IntegrityFinding]:
    """Return one finding per active objective without a usable continuation."""
    findings: list[IntegrityFinding] = []
    for objective in graph.objectives:
        if objective.state == "deferred":
            disposition = objective.disposition
            if disposition is not None and _due_elapsed(disposition.review_by):
                findings.append(
                    IntegrityFinding(
                        CHECK_CONTINUITY,
                        objective.id,
                        "is deferred and its review_by "
                        f"{disposition.review_by.isoformat()} has elapsed",
                        objective.owner,
                        "review the deferral or re-record it with a new date",
                    )
                )
            continue
        if objective.state != "active":
            continue
        continuation = objective_continuation(graph, objective)
        if continuation is None:
            findings.append(
                IntegrityFinding(
                    CHECK_CONTINUITY,
                    objective.id,
                    "is active with no continuation: no ready task serves it and "
                    "it records no planned stage, decision, gate or owned blocker",
                    objective.owner,
                    CONTINUE_ACTION,
                )
            )
            continue
        stored = objective.continuation
        if stored is not None and stored.kind == "planned_stage":
            if trigger_met(graph, stored.trigger):
                findings.append(
                    IntegrityFinding(
                        CHECK_CONTINUITY,
                        objective.id,
                        f"records the planned stage {stored.title!r} whose "
                        f"trigger {stored.trigger!r} is met, so it is a stale "
                        "placeholder",
                        stored.owner,
                        "replace it with the next real stage",
                    )
                )
        if stored is not None and _due_elapsed(stored.due):
            findings.append(
                IntegrityFinding(
                    CHECK_CONTINUITY,
                    objective.id,
                    f"records the continuation {stored.title!r} due "
                    f"{stored.due.isoformat()}, which is overdue",
                    stored.owner,
                    "act on it or re-record the deferral",
                )
            )
    return findings


def _milestone_findings(graph: TaskGraph) -> list[IntegrityFinding]:
    """Return one finding per current milestone without a real next action."""
    findings: list[IntegrityFinding] = []
    for milestone_id in sorted(graph.milestones):
        milestone = graph.milestones[milestone_id]
        if milestone.status not in CURRENT_MILESTONE_STATUSES:
            continue
        open_members = graph.open_tasks(milestone_id=milestone_id)
        continuation = milestone_continuation(graph, milestone_id)
        if not open_members and milestone.status == "in-progress":
            findings.append(
                IntegrityFinding(
                    CHECK_MILESTONE_CONTINUATION,
                    milestone_id,
                    "is in-progress with no open task, so nothing distinguishes "
                    "acceptance from abandonment",
                    milestone.owner,
                    "accept the milestone or record the next stage",
                )
            )
            continue
        if continuation.kind == "pending_work":
            findings.append(
                IntegrityFinding(
                    CHECK_MILESTONE_CONTINUATION,
                    milestone_id,
                    f"is {milestone.status} with {len(open_members)} open "
                    "task(s) and none ready, and no blocker, decision or "
                    "acceptance action is named",
                    milestone.owner,
                    MILESTONE_ACTION,
                )
            )
    return findings


def integrity_findings(graph: TaskGraph) -> tuple[IntegrityFinding, ...]:
    """Return every integrity and continuity finding, in a stable order."""
    findings: list[IntegrityFinding] = [
        *_dependency_findings(graph),
        *_cycle_findings(graph),
        *_hierarchy_findings(graph),
        *_dead_batch_findings(graph),
        *_priority_findings(graph),
        *_objective_findings(graph),
        *_milestone_findings(graph),
    ]
    return tuple(
        sorted(
            findings,
            key=lambda finding: (
                finding.check,
                finding.subject,
                finding.reference,
                finding.reason,
            ),
        )
    )



