"""The canonical typed model and the one strict loader for planning state.

``.ai/tools/roadmap.py`` stays the only CLI, the only writer and the only
renderer. This module is the one place where the repository's planning records
are read: ``.ai/roadmap.yaml`` (the milestone registry), ``.ai/objectives.yaml``
(the objective ledger), ``.ai/tasks/**`` (the task queue) and the dependency
receipts in ``docs/roadmap/archive/<year>.md``. Every later ``planning_*``
module imports these records instead of parsing YAML a second time, so "one
home per fact" is mechanical rather than promised. The import direction is
one-way - ``roadmap.py -> planning_* -> planning_state -> planning_authority`` -
and this module imports no other planning tool, in particular never
``roadmap.py``; the one module it asks is the leaf authority policy, which
imports nothing. That leaf is the only home of the role matrix, so this loader
decides no role itself.

What the loader refuses that ``yaml.safe_load`` accepts
-------------------------------------------------------
``yaml.safe_load("id: A\\nid: B")`` returns ``{'id': 'B'}``: PyYAML keeps the
last duplicate key and no model ever sees the collision. Three layers close
that, and none of them is sufficient alone:

1. :class:`StrictLoader` scans a mapping's own keys - before
   ``flatten_mapping`` merges an anchored mapping in - and refuses a key the
   mapping itself repeats with a ``yaml.constructor.ConstructorError`` naming
   the key, its line and its mark. Merge semantics are preserved rather than
   overridden: the merge indicator ``<<`` is not a key, a mapping may carry more
   than one, and an explicit key that overrides a merged key is legal YAML whose
   explicit value wins. A duplicate inside an anchored mapping is still refused
   when that anchor's own mapping is constructed.
2. The Pydantic v2 records below validate with ``extra="forbid"``,
   ``strict=True`` and ``frozen=True``, dispatched from
   :data:`SCHEMA_VERSIONS` on the record's ``version``.
3. A post-load pass (:func:`check_corpus`) checks uniqueness across milestone
   ids, task ids, objective ids, criterion ids inside one objective,
   source-qualified finding ids inside one objective, and the ids the archive
   receipts retired. A task id is admitted only when the record is terminal and
   its outcome equals the receipt's, because that record is the one the receipt
   describes; every other record reuses the id. A duplicate id is only findable
   here, because the parser has already collapsed a duplicate key before any
   record exists.

A record file holds exactly one YAML document; a multi-document stream is
refused with the document count in the message. ``.ai/tasks/templates/
task_template.yaml`` *is* a two-document stream, so it is read through
:func:`load_documents`, which returns the documents unvalidated; it is a
fixture of the schema, not a record.

Finding classes
---------------
The :class:`Finding` shape matches ``roadmap.Finding`` field for field
(``level``, ``check``, ``detail``) so ``roadmap.py`` prints these findings
unchanged. Per the milestone's temporary compatibility policy, ``FAIL`` is
reserved for what the *new* schema owns:

================================  ======  ======================================
``schema-duplicate-key``          FAIL    a repeated mapping key
``schema-multi-document``         FAIL    a record file that is not one document
``schema-unknown-version``        FAIL    a ``version`` this loader does not know
``schema-duplicate-id``           FAIL    an id repeated where it must be unique
``retired-id-reuse``              FAIL    an id a receipt retired, reused by a
                                          non-terminal record or one whose
                                          outcome disagrees
``claim-shape``                   FAIL    a non-text milestone acceptance claim
``objective-shape``               FAIL    an objective off the canonical shape
``archive-receipts``              FAIL    a malformed or ambiguous receipts block
``batch-parent-missing``          FAIL    a ``batch_parent`` that names no task
``batch-parent-not-batch``        FAIL    a parent that is not ``type: batch``
``batch-parent-nested``           FAIL    a member whose apparent parent is a member
``batch-is-child``                FAIL    a ``type: batch`` task carrying ``batch_parent``
``batch-milestone``               FAIL    a member on another milestone than its parent
``batch-no-children``             FAIL    a ``type: batch`` task no record names
``batch-child-objective``         FAIL    a member naming no parent objective
``batch-objective-uncovered``     FAIL    a parent objective no member serves
``batch-no-acceptance``           FAIL    a batch declaring no acceptance criteria
``batch-context-on-non-batch``    FAIL    ``batch_context`` outside ``type: batch``
``schema-unknown-field``          WARN    a key the schema does not declare
``schema-missing-field``          WARN    a field the contract requires
``schema-record-shape``           WARN    a record its own model refuses
``task-status``                   WARN    a status outside the closed vocabulary
``task-type``                     WARN    a declared ``type`` outside the vocabulary
================================  ======  ======================================

Everything else the live corpus does is ``WARN`` for the life of the
compatibility window. Three consequences are stated rather than hidden:

* a task or milestone record that its model refuses (an integer id, a
  ``blocked_by`` mapping, a milestone status outside the vocabulary, an
  unreadable file) is *reported and not loaded*: the finding names the file and
  the field, and the record is absent from the returned sequence instead of
  entering state with a silently coerced value;
* a milestone row whose ``accepts_when`` carries an item that is not text is the
  one exception: it *is* loaded, with the textual claims it declares, and the
  refusal is a ``claim-shape`` ``FAIL`` naming the milestone and the claim
  position. Dropping the row would turn every task that names the milestone into
  an unknown-milestone finding and hide the defect behind a cascade, and no
  non-text item is ever coerced into requirement text (425);
* an unknown *task* field is a warning, never a refusal, because
  :data:`LEGACY_TASK_FIELDS` declares the field set the live queue already
  carries. A declared legacy field is either typed with a documented
  interpretation or preserved verbatim in ``TaskRecord.legacy``, and so is an
  undeclared one: no field is dropped, and the model is never widened to
  ``extra="allow"``.

The execution-batch shape
-------------------------
A batch is an ordinary task record with ``type: batch``. Its members are the
records whose ``batch_parent`` names it, and the parent stores no member list:
membership is derived (``Corpus.children_of``) and never written twice. The
batch fields are typed, so ``batch_parent`` is never reported as an unknown
field and the shared context is a block, never free prose. The structural rules
that need the whole task set - the parent exists and is a batch, no batch is a
member, a member shares its parent's milestone, a member's objectives are a
non-empty subset of its parent's, the members together cover every declared
parent objective, and the parent declares the integrated acceptance it is
judged on - are decided in the corpus pass
(:func:`_check_batch_structure`), not in the per-record model, because a parent
reference, a child set and an objective union cannot be judged from one record.
A record without ``batch_parent`` is not a member and produces no finding.

``type`` stays ``str | None`` even though :data:`TASK_TYPES` names its closed
vocabulary: live records that declare no ``type`` each keep exactly one
``schema-missing-field`` warning, so a second finding would double-report the
same absence, and a declared value outside the vocabulary is one ``task-type``
warning, never a refused record. No existing value is renamed or migrated.
"""

from __future__ import annotations

import hashlib
import logging
import re
import unicodedata
from collections.abc import Callable, Hashable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from types import MappingProxyType
from typing import Annotated, Any, Literal

import planning_authority
import yaml
from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    ValidationError,
    ValidationInfo,
    field_validator,
    model_validator,
)
from yaml.constructor import ConstructorError
from yaml.nodes import MappingNode

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Levels, finding classes and the paths this module reads
# ---------------------------------------------------------------------------

LEVEL_FAIL = "FAIL"
LEVEL_WARN = "WARN"

CHECK_DUPLICATE_KEY = "schema-duplicate-key"
CHECK_MULTI_DOCUMENT = "schema-multi-document"
CHECK_UNKNOWN_VERSION = "schema-unknown-version"
CHECK_DUPLICATE_ID = "schema-duplicate-id"
CHECK_RETIRED_ID = "retired-id-reuse"
#: A milestone ``accepts_when`` item that is not text: a mapping, a list, a
#: number or null. The loader used to coerce such an item with ``str``, and the
#: requirement gate then printed a Python ``repr`` as requirement text, so the
#: defect was invisible. It is a ``FAIL`` because a destroyed requirement is not
#: a warning (425).
CHECK_CLAIM_SHAPE = "claim-shape"
CHECK_OBJECTIVE_SHAPE = "objective-shape"
CHECK_ARCHIVE_RECEIPTS = "archive-receipts"
CHECK_UNKNOWN_FIELD = "schema-unknown-field"
CHECK_MISSING_FIELD = "schema-missing-field"
CHECK_RECORD_SHAPE = "schema-record-shape"
CHECK_TASK_STATUS = "task-status"
CHECK_TASK_TYPE = "task-type"
#: A recorded proof whose content fingerprint no longer matches the effective
#: criterion text. A ``WARN`` by design: staleness is a gate refusal, never a
#: load refusal, so one stale row cannot make the corpus unloadable (417).
CHECK_STALE_EVIDENCE = "stale-evidence"

#: The execution-batch structure, one class per refusal so a finding names the
#: defect it reports. Every one of them needs the whole task set to decide, so
#: they are raised by :func:`_check_batch_structure`, never by a record model.
CHECK_BATCH_PARENT_MISSING = "batch-parent-missing"
CHECK_BATCH_PARENT_NOT_BATCH = "batch-parent-not-batch"
CHECK_BATCH_PARENT_NESTED = "batch-parent-nested"
CHECK_BATCH_IS_CHILD = "batch-is-child"
CHECK_BATCH_MILESTONE = "batch-milestone"
CHECK_BATCH_NO_CHILDREN = "batch-no-children"
CHECK_BATCH_CHILD_OBJECTIVE = "batch-child-objective"
CHECK_BATCH_OBJECTIVE_UNCOVERED = "batch-objective-uncovered"
CHECK_BATCH_NO_ACCEPTANCE = "batch-no-acceptance"
CHECK_BATCH_CONTEXT_ON_NON_BATCH = "batch-context-on-non-batch"

#: The classes this module owns as build-breaking. Everything else is additive
#: and warns while the compatibility window is open.
FAIL_CHECKS = frozenset({
    CHECK_DUPLICATE_KEY,
    CHECK_MULTI_DOCUMENT,
    CHECK_UNKNOWN_VERSION,
    CHECK_DUPLICATE_ID,
    CHECK_RETIRED_ID,
    CHECK_CLAIM_SHAPE,
    CHECK_OBJECTIVE_SHAPE,
    CHECK_ARCHIVE_RECEIPTS,
    CHECK_BATCH_PARENT_MISSING,
    CHECK_BATCH_PARENT_NOT_BATCH,
    CHECK_BATCH_PARENT_NESTED,
    CHECK_BATCH_IS_CHILD,
    CHECK_BATCH_MILESTONE,
    CHECK_BATCH_NO_CHILDREN,
    CHECK_BATCH_CHILD_OBJECTIVE,
    CHECK_BATCH_OBJECTIVE_UNCOVERED,
    CHECK_BATCH_NO_ACCEPTANCE,
    CHECK_BATCH_CONTEXT_ON_NON_BATCH,
})

REGISTRY_PATH = Path(".ai/roadmap.yaml")
OBJECTIVES_PATH = Path(".ai/objectives.yaml")
TASKS_ROOT = Path(".ai/tasks")
TEMPLATE_PATH = Path(".ai/tasks/templates/task_template.yaml")
ARCHIVE_DIR = Path("docs/roadmap/archive")
#: The directories under ``.ai/tasks`` that hold the schema and consolidated
#: reports rather than a task queue. The same two ``roadmap.py`` skips.
NON_TASK_DIRECTORIES = frozenset({"templates", "validation"})
TASK_SUFFIXES = frozenset({".yaml", ".yml", ".md"})

SCHEMA_VERSION = 1
SUPPORTED_VERSIONS = frozenset({SCHEMA_VERSION})

TERMINAL_TASK_STATUSES = frozenset({
    "done",
    "accepted",
    "superseded",
    "archived",
    "cancelled",
})
#: The closed task-status vocabulary. ``roadmap.py`` reads a status by name and
#: never enforces this set, so an outside value is a warning that names the
#: spelling rather than a refused record.
TASK_STATUSES = frozenset({
    "pending",
    "in-progress",
    "blocked",
    *TERMINAL_TASK_STATUSES,
})
#: Required by the contract and tolerated as absent while the window is open.
#: The live corpus carries five files without ``type`` and one without
#: ``priority``; 395 dispositions each record by name rather than the loader
#: inventing a value.
TASK_WINDOW_REQUIRED_FIELDS = ("type", "priority")

#: The closed task-type vocabulary: the seven values the live queue already
#: uses (including upstream's ``bugfix`` on task 448) plus the batch parent.
#: ``TaskRecord.type`` stays ``str | None`` so that a value outside this set is
#: one ``task-type`` warning rather than a refused record, and so that records
#: declaring no type keep loading. The set is additive: no existing value is
#: renamed, normalised or migrated.
TASK_TYPES = frozenset({
    "implementation",
    "verification",
    "operational",
    "research",
    "documentation",
    "audit",
    "bugfix",
    "batch",
})
#: The one type a batch parent declares and a member must not declare.
BATCH_TYPE = "batch"

MILESTONE_STATUSES = (
    "planned",
    "in-progress",
    "blocked",
    "accepted",
    "superseded",
    "archived",
)
OBJECTIVE_STATES = ("active", "achieved", "deferred", "rejected", "superseded")
OBJECTIVE_KINDS = ("product", "maintenance")
CONTINUATION_KINDS = (
    "planned_stage",
    "pending_decision",
    "blocker",
    "acceptance_gate",
)
RESEARCH_VERDICTS = ("go", "go-with-changes", "no-go")
#: ``done`` and ``accepted`` satisfy a dependent. ``cancelled`` never does, a
#: ``superseded`` outcome resolves through ``replaced_by``, and ``archived``
#: records that the file moved rather than that the outcome is a proof.
SATISFYING_OUTCOMES = frozenset({"done", "accepted"})

_TASK_NUMBER = re.compile(r"^(\d+)")
_MILESTONE_ID = re.compile(r"^[A-Z][A-Z0-9]*(-[A-Z0-9]+)*$")
_OBJECTIVE_ID = re.compile(r"^OBJ-\d{3}$")
_CRITERION_ID = re.compile(r"^[A-Za-z][A-Za-z0-9_.-]*$")
_REFERENCE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]*$")
_YAML_FENCE = re.compile(r"^```ya?ml[ \t]*$")
_FENCE = re.compile(r"^```")
#: PyYAML's tag for a merge indicator (``<<``), which contributes the pairs of
#: an anchored mapping and is not a key of the mapping that carries it.
_MERGE_TAG = "tag:yaml.org,2002:merge"

_ID_QUOTE_MESSAGE = (
    "must be a quoted string: write it as '1234' (quote it), because YAML reads "
    "an unquoted number as an integer"
)


# ---------------------------------------------------------------------------
# Findings and errors
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Finding:
    """One check result, printed as ``[LEVEL] check: detail``.

    Field for field the same shape as ``roadmap.Finding``; ``roadmap.py``
    prints these records unchanged and never imports this module's models.
    """

    level: str
    check: str
    detail: str


class PlanningStateError(Exception):
    """A planning record cannot be read at all."""


class RecordSchemaError(PlanningStateError):
    """A record is refused; ``check`` names the finding class it belongs to."""

    def __init__(self, detail: str, check: str = CHECK_RECORD_SHAPE) -> None:
        super().__init__(detail)
        self.check = check


def fail(check: str, detail: str) -> Finding:
    """Return one ``FAIL`` finding."""
    return Finding(LEVEL_FAIL, check, detail)


def warn(check: str, detail: str) -> Finding:
    """Return one ``WARN`` finding."""
    return Finding(LEVEL_WARN, check, detail)


# ---------------------------------------------------------------------------
# Strict loading
# ---------------------------------------------------------------------------


class StrictLoader(yaml.SafeLoader):
    """A ``SafeLoader`` that refuses a key a mapping itself repeats.

    The duplicate scan runs on the pairs the author wrote, *before*
    ``flatten_mapping`` merges an anchored mapping in, so YAML merge semantics
    survive: an explicit key that overrides a key contributed by ``<<: *anchor``
    is legal, the explicit value wins, and the merge indicator itself is not a
    key (a mapping may carry more than one). A repeat among the mapping's own
    literal keys is still refused with the key and the line of its first
    definition. A duplicate inside an anchored mapping is caught when that
    anchor's own mapping is constructed, which is the case for every anchor a
    document defines as a value. ``SafeLoader`` already refuses an unknown tag,
    so no constructor for an arbitrary object is added.
    """

    def construct_mapping(  # type: ignore[override]
        self,
        node: MappingNode,
        deep: bool = False,
    ) -> dict[Any, Any]:
        """Construct one mapping, refusing a key the mapping itself repeats."""
        seen: dict[Any, Any] = {}
        for key_node, _value_node in node.value:
            if key_node.tag == _MERGE_TAG:
                # A merge indicator contributes pairs; it is not a key.
                continue
            key = self.construct_object(key_node, deep=deep)
            if not isinstance(key, Hashable):
                # A complex key cannot be compared here; PyYAML reports it.
                continue
            if key in seen:
                raise ConstructorError(
                    "while constructing a mapping",
                    node.start_mark,
                    f"found a duplicate key {key!r}, first defined at line "
                    f"{seen[key].start_mark.line + 1}",
                    key_node.start_mark,
                )
            seen[key] = key_node
        self.flatten_mapping(node)
        return super().construct_mapping(node, deep=deep)


def _first_line(exc: Exception) -> str:
    """Return the first line of a multi-line YAML or validation message."""
    text = str(exc).strip()
    return text.splitlines()[0] if text else exc.__class__.__name__


def _yaml_message(exc: yaml.YAMLError) -> str:
    """Return one line naming the YAML problem and the mark it was found at.

    ``str`` of a ``MarkedYAMLError`` starts with its context (``while
    constructing a mapping``), which would hide the reason; ``problem`` carries
    the reason and ``problem_mark`` the line, so both are named instead.
    """
    problem = getattr(exc, "problem", None)
    context = getattr(exc, "context", None)
    if not problem:
        return _first_line(exc)
    message = f"{context}: {problem}" if context else str(problem)
    mark = getattr(exc, "problem_mark", None)
    if mark is not None:
        message += f" (line {mark.line + 1})"
    return message


def _is_duplicate_key(exc: yaml.YAMLError) -> bool:
    """Return whether ``exc`` is this loader's duplicate-key refusal."""
    return isinstance(exc, ConstructorError) and "duplicate key" in str(exc)


def _display(path: Path) -> str:
    """Return a path as a repository-relative POSIX path when possible."""
    try:
        return path.resolve().relative_to(Path.cwd().resolve()).as_posix()
    except (OSError, ValueError):
        return path.as_posix()


def _relative(path: Path, root: Path) -> str:
    """Return ``path`` relative to ``root`` when it lives inside it."""
    try:
        return path.relative_to(root).as_posix()
    except ValueError:
        return path.as_posix()


def load_documents(path: Path) -> tuple[Any, ...]:
    """Return every document in ``path``, read by :class:`StrictLoader`.

    The fixture loader for a stream that is deliberately multi-document, such as
    ``.ai/tasks/templates/task_template.yaml``. The documents are returned raw
    and unvalidated; a record file must go through :func:`load_record`.
    """
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise RecordSchemaError(f"cannot read {_display(path)}: {exc}") from exc
    try:
        documents = list(yaml.load_all(text, Loader=StrictLoader))
    except yaml.YAMLError as exc:
        check = CHECK_DUPLICATE_KEY if _is_duplicate_key(exc) else CHECK_RECORD_SHAPE
        raise RecordSchemaError(
            f"{_display(path)} is not readable as YAML: {_yaml_message(exc)}",
            check,
        ) from exc
    return tuple(documents)


def _load_single_document(
    path: Path,
    source: str | None = None,
) -> Mapping[str, Any]:
    """Return the one mapping ``path`` holds, or refuse the file."""
    location = _display(path) if source is None else source
    documents = load_documents(path)
    if len(documents) != 1:
        raise RecordSchemaError(
            f"{location} holds {len(documents)} YAML documents; a record file "
            "must hold exactly one",
            CHECK_MULTI_DOCUMENT,
        )
    document = documents[0]
    if not isinstance(document, Mapping):
        raise RecordSchemaError(
            f"{location} must hold a mapping, not {type(document).__name__}",
        )
    return document


def _describe_errors(exc: ValidationError) -> str:
    """Return a compact ``field: message`` summary of a validation failure."""
    parts: list[str] = []
    for error in exc.errors(include_url=False):
        location = ".".join(str(item) for item in error["loc"]) or "<record>"
        parts.append(f"{location}: {error['msg']}")
    return "; ".join(parts)


def _record_version(document: Mapping[str, Any], kind: str, source: str) -> int:
    """Return the record's version, refusing an unknown or non-integer one."""
    models = SCHEMA_VERSIONS.get(kind)
    if models is None:
        raise RecordSchemaError(
            f"{source}: unknown record kind {kind!r}; expected one of "
            f"{sorted(SCHEMA_VERSIONS)}"
        )
    raw = document.get("version", SCHEMA_VERSION)
    if isinstance(raw, bool) or not isinstance(raw, int):
        raise RecordSchemaError(
            f"{source}: 'version' must be an integer, got {raw!r}",
            CHECK_UNKNOWN_VERSION,
        )
    if raw not in models:
        raise RecordSchemaError(
            f"{source}: unknown version {raw}; supported versions for {kind!r} are "
            f"{sorted(models)}",
            CHECK_UNKNOWN_VERSION,
        )
    return raw


def load_record(path: Path, kind: str) -> BaseModel:
    """Load exactly one document from ``path`` and validate it as ``kind``.

    ``kind`` is one of :data:`SCHEMA_VERSIONS` and the record's ``version``
    selects the model. A multi-document stream, an unknown version and a model
    refusal all raise :class:`RecordSchemaError` with its finding class attached.
    """
    document = _load_single_document(path)
    source = _display(path)
    version = _record_version(document, kind, source)
    model = SCHEMA_VERSIONS[kind][version]
    try:
        return model.model_validate(dict(document))
    except ValidationError as exc:
        raise RecordSchemaError(
            f"{source}: {_describe_errors(exc)}",
            CHECK_OBJECTIVE_SHAPE if kind == "objective" else CHECK_RECORD_SHAPE,
        ) from exc


# ---------------------------------------------------------------------------
# Value normalisers
# ---------------------------------------------------------------------------


def _as_tuple(value: Any) -> Any:
    """Return a list as a tuple so a strict ``tuple`` field accepts YAML."""
    if isinstance(value, (list, tuple)):
        return tuple(value)
    return value


def _as_date(value: Any) -> Any:
    """Return an ISO string as a :class:`datetime.date`."""
    if isinstance(value, str):
        text = value.strip()
        try:
            return date.fromisoformat(text)
        except ValueError as exc:
            raise ValueError(
                f"must be an ISO date (YYYY-MM-DD), got {value!r}"
            ) from exc
    return value


def _quoted(value: Any) -> Any:
    """Refuse a numeric id with the message that tells the author to quote it."""
    if isinstance(value, bool) or not isinstance(value, int):
        return value
    raise ValueError(_ID_QUOTE_MESSAGE)


def normalise_objective_refs(value: object) -> tuple[str, ...]:
    """Return objective references as a tuple, accepting one string or a list.

    A task may serve more than one objective (R01, scenario A02), so the field
    is a sequence at rest and a single string at the author's convenience. Order
    is preserved and a repeated reference collapses to its first occurrence.
    """
    if value is None:
        return ()
    if isinstance(value, str):
        candidates: Sequence[object] = (value,)
    elif isinstance(value, (list, tuple)):
        candidates = value
    else:
        raise ValueError(
            "must be one objective id or a list of objective ids, got "
            f"{type(value).__name__}"
        )
    refs: list[str] = []
    for candidate in candidates:
        if not isinstance(candidate, str):
            raise ValueError(
                f"an objective reference must be a string, got {candidate!r}"
            )
        text = candidate.strip()
        if not text:
            raise ValueError("an objective reference cannot be empty")
        if not _OBJECTIVE_ID.match(text):
            raise ValueError(f"{text!r} is not an objective id; the form is OBJ-NNN")
        if text not in refs:
            refs.append(text)
    return tuple(refs)


def _normalise_references(value: object, field: str) -> tuple[str, ...]:
    """Return a reference field as a tuple, accepting a string or a list.

    A legacy ``blocked_by`` is a list in nine files and a bare value in five; a
    ``depends_on`` entry is sometimes unquoted. Every shape names the same task,
    so a bare number is read as its own text rather than kept as an integer,
    which is what makes 386 able to resolve all of them to one identity.
    """
    if value is None:
        return ()
    if isinstance(value, str):
        text = value.strip()
        return (text,) if text else ()
    if isinstance(value, (list, tuple)):
        refs: list[str] = []
        for item in value:
            if isinstance(item, bool) or not isinstance(item, (str, int)):
                raise ValueError(f"{field} entries must be strings, got {item!r}")
            text = str(item).strip()
            if text:
                refs.append(text)
        return tuple(refs)
    raise ValueError(
        f"{field} must be a string or a list of strings, got {type(value).__name__}"
    )


def _as_texts(value: Any) -> Any:
    """Return a scalar as a one-item tuple and a list as a tuple of text."""
    if isinstance(value, str):
        return (value,)
    if isinstance(value, list | tuple):
        return tuple(str(item) for item in value)
    return value


def _claim_shape_message(kind: str) -> str:
    """Return the refusal of one non-text acceptance claim.

    The message carries no part of the offending value: a requirement is not
    proved by echoing the shape that destroyed it.
    """
    return (
        f"an acceptance claim must be one text string, and this is a {kind} - "
        "next: quote the claim as text; a mapping is not a claim"
    )


def _as_claims(value: Any) -> Any:
    """Return one milestone's claims as a tuple, refusing a non-text item.

    Unlike :func:`_as_texts`, ``str`` is never applied to an item: a mapping that
    YAML produced from an unquoted ``evidence:`` line is a shape error, not
    requirement text, and stringifying it is what let eight destroyed ``AMD-01``
    claims reach the acceptance gate as their Python ``repr`` (415 F1). The
    caller that must keep the row loaded reports the refusal as a
    ``claim-shape`` finding and hands this model only the textual claims; any
    other path that reaches the model with a non-text item is refused here.
    """
    if isinstance(value, str):
        return (value,)
    if isinstance(value, list | tuple):
        claims: list[str] = []
        for position, item in enumerate(value, start=1):
            if not isinstance(item, str):
                raise ValueError(
                    f"claim {position}: {_claim_shape_message(type(item).__name__)}"
                )
            claims.append(item)
        return tuple(claims)
    return value


Texts = Annotated[tuple[str, ...], BeforeValidator(_as_texts)]
#: The strict claim sequence of one milestone: text items only, order preserved.
Claims = Annotated[tuple[str, ...], BeforeValidator(_as_claims)]
References = Annotated[tuple[str, ...], BeforeValidator(_as_tuple)]
Dates = Annotated[date, BeforeValidator(_as_date)]
OptionalDate = Annotated[date | None, BeforeValidator(_as_date)]


# ---------------------------------------------------------------------------
# Records
# ---------------------------------------------------------------------------


class _Record(BaseModel):
    """Shared record configuration: no unknown field, no coercion, immutable."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)


class DocumentationPath(_Record):
    """One documentation path a task affects."""

    path: str = Field(min_length=1)
    action: str = Field(min_length=1)


class DocumentationImpact(_Record):
    """The documentation impact a task declares."""

    affected: Annotated[tuple[DocumentationPath, ...], BeforeValidator(_as_tuple)]
    no_impact_reason: str | None = None


class ClosureRecord(_Record):
    """The terminal state a closed task records and the evidence that proves it.

    The state-bearing closure block of task 389: the terminal state, the actor,
    the date and the revision whose evidence proves it. Whether a record may
    carry the block at all is the closure writer's rule, not this model's.
    """

    state: Literal["done", "accepted", "superseded", "archived", "cancelled"]
    closed_by: str = Field(min_length=1)
    closed_at: Dates
    revision: str = Field(min_length=1)
    evidence: Texts = ()


class ResidualItemRecord(_Record):
    """One material finding of a research or audit task and its disposition."""

    id: str = Field(pattern=_REFERENCE_ID)
    disposition: str = Field(min_length=1)
    owner: str | None = None
    detail: str | None = None


class SourceRecord(_Record):
    """One source of an objective: where its findings were discovered."""

    source: str = Field(min_length=1)
    section: str = Field(min_length=1)
    findings: References = ()


class CriterionRecord(_Record):
    """One acceptance criterion of an objective and its evidence obligation."""

    id: str = Field(pattern=_CRITERION_ID)
    statement: str = Field(min_length=1)
    mandatory: bool = True
    requires_discovery: bool = False
    resolution_action: str | None = None


class EvidenceRecord(_Record):
    """One per-criterion proof, pinned to the revision it was observed at.

    ``criterion`` is the bare id inside the owning objective; the qualified
    identity ``OBJ-NNN/Cn`` is formed where evidence joins a criterion. The
    optional ``criterion_fingerprint`` binds the proof to the effective text it
    was recorded against (:func:`criterion_fingerprint` of that text). It is
    optional because a row written before this binding existed carries no
    fingerprint: such a row proves an unchanged criterion and is stale once the
    criterion is amended, so a prior proof never satisfies an amended criterion.
    """

    criterion: str = Field(pattern=_CRITERION_ID)
    path: str = Field(min_length=1)
    revision: str = Field(min_length=1)
    observed: str = Field(min_length=1)
    criterion_fingerprint: str | None = None


class ResultRecord(_Record):
    """The outcome of an achieved objective: a summary and its evidence."""

    summary: str = Field(min_length=1)
    evidence: Annotated[tuple[EvidenceRecord, ...], BeforeValidator(_as_tuple)] = ()


class DispositionRecord(_Record):
    """Why an objective left ``active`` and what reopens or replaces it."""

    decided_by: str = Field(min_length=1)
    decided_at: Dates
    rationale: str = Field(min_length=1)
    reentry_when: str | None = None
    review_by: OptionalDate = None
    successor: str | None = None


class ContinuationRecord(_Record):
    """The non-derivable continuation fact of an active objective.

    Ready work is derived from the task graph and never stored twice, so only
    what cannot be derived lives here: a planned stage with its trigger, a
    pending decision, a ready acceptance gate, or an owned blocker with the
    missing input named.
    """

    kind: Literal[
        "planned_stage",
        "pending_decision",
        "blocker",
        "acceptance_gate",
    ]
    title: str = Field(min_length=1)
    owner: str = Field(min_length=1)
    trigger: str | None = None
    due: OptionalDate = None
    missing_input: str | None = None
    decision_request: str | None = None

    @model_validator(mode="after")
    def _check_kind(self) -> ContinuationRecord:
        """Refuse a continuation that lacks what its kind requires."""
        if self.kind == "planned_stage" and not self.trigger:
            raise ValueError("kind 'planned_stage' requires 'trigger'")
        if self.kind == "blocker" and not self.missing_input:
            raise ValueError("kind 'blocker' requires 'missing_input'")
        if self.kind == "pending_decision" and not self.decision_request:
            raise ValueError("kind 'pending_decision' requires 'decision_request'")
        return self


AmendmentKind = Literal["scope", "replacement", "waiver"]
AmendmentState = Literal["proposed", "approved"]
AmendmentClassification = Literal["clarifies", "strengthens", "weakens"]

#: The change class an amendment written before the field existed keeps: the
#: unchanged-scope class, because that is the only value the mechanism has ever
#: supplied. The default is bounded to those records; a value that is present and
#: outside :data:`planning_authority.CHANGE_CLASSES` is refused instead.
LEGACY_CHANGE_CLASS = planning_authority.INSIDE_SCOPE

#: How many hex characters of the ``sha256`` digest a fingerprint keeps.
FINGERPRINT_LENGTH = 16


class AmendmentRecord(_Record):
    """One attributed, append-only amendment to an admitted objective.

    ``actor``, ``date`` and ``rationale`` are required for every kind. A legacy
    entry carries ``field`` and no ``kind``; it is an authorisation to reduce or
    defer mandatory scope, which is the one meaning ``field`` keeps. A
    ``kind: replacement`` entry carries the exact criterion and its complete new
    text instead, refuses ``field`` so the two meanings never share a key, and
    is appended beside the admitted text it supersedes rather than written over
    it (``AM-1``). Every other field is optional, so the entries written before
    this schema re-render unchanged and no migration is needed.

    A replacement keeps two facts apart: ``authority`` is the **instrument** the
    change rests on - a decision-register row such as ``AM-1`` or ``EB-1``, an
    ADR or an explicit owner authorisation - and ``approved_by`` is the **role**
    that approved it. The role matrix is not written here: :func:`may_approve`
    in the leaf :mod:`planning_authority` is the one home, and this record asks
    it about ``approved_by`` alone, so a role written in ``authority``
    authorises nothing.

    ``prior_result`` is the retained outcome of an objective that returns to
    ``active`` from ``achieved``. The canonical shape refuses a ``result`` on an
    active record, so the earlier summary and its evidence are kept here as
    history on the ``field: state`` amendment instead of being lost. It belongs
    only to that legacy-shaped state amendment and never to a replacement.

    ``change_class`` is the class the amendment records, in the closed
    vocabulary :data:`planning_authority.CHANGE_CLASSES` declares, and it is not
    the ``field`` key: ``field`` authorises reducing or deferring mandatory scope,
    and recording a class never turns a replacement into a scope reduction. The
    class decides which reviewer obligation the matrix reserves; an entry written
    before the field keeps the unchanged-scope class, resolved once by
    :attr:`resolved_change_class`.
    """

    actor: str = Field(min_length=1)
    date: Dates
    rationale: str = Field(min_length=1)
    field: str | None = None
    kind: AmendmentKind | None = None
    state: AmendmentState | None = None
    criterion: str | None = Field(default=None, pattern=_CRITERION_ID)
    replacement: str | None = None
    classification: AmendmentClassification | None = None
    change_class: str | None = None
    authority: str | None = None
    approved_by: str | None = None
    approved_at: OptionalDate = None
    #: The retained outcome of a reopened achieved objective, on a
    #: legacy-shaped ``field: state`` amendment only.
    prior_result: ResultRecord | None = None

    @model_validator(mode="after")
    def _check_kind(self) -> AmendmentRecord:
        """Refuse an entry that mixes the two meanings or omits a required fact."""
        refusals = _amendment_refusals(self)
        if refusals:
            raise ValueError(" ".join(refusals))
        return self

    @property
    def is_replacement(self) -> bool:
        """Return whether this entry replaces a criterion's statement."""
        return self.kind == "replacement"

    @property
    def resolved_change_class(self) -> str:
        """Return the recorded change class, or the class a pre-field record keeps.

        An entry written before the field existed carries no class; it keeps
        :data:`LEGACY_CHANGE_CLASS`, the unchanged-scope class, because that is
        the only value the mechanism has ever supplied. The resolution lives here
        once, so the loader, the ``amend`` CLI and the acceptance gate cannot
        each invent a default of their own.
        """
        return self.change_class or LEGACY_CHANGE_CLASS


def _amendment_refusals(
    amendment: AmendmentRecord,
    *,
    objective_id: str | None = None,
    declared: frozenset[str] | None = None,
) -> list[str]:
    """Return every way one amendment breaks the amendment contract.

    ``declared`` is the set of criterion ids the owning objective admits. The
    rule that needs the owner - a criterion the objective does not declare -
    runs in :meth:`ObjectiveRecord._check_amendments`, which calls this same
    function so the objective's identity joins the message instead of a second
    implementation. The rest are decidable from the entry alone, so the record
    refuses them at construction. Every refusal names the criterion it is about
    and the next action, in the same shape as the loader's other findings. The
    one role question - may this ``approved_by`` approve this classification in
    this change class - is not answered here: it asks the leaf
    :func:`planning_authority.may_approve` with the class the entry records, so
    the matrix has one home and an approved proposal is judged on the role alone.
    """
    where = f"objective {objective_id!r}, " if objective_id else ""
    subject = (
        f"{where}criterion {amendment.criterion!r}"
        if amendment.criterion
        else f"{where}amendment"
    )
    named = amendment.criterion is not None
    written = amendment.replacement is not None
    problems: list[str] = []
    unknown_class = (
        amendment.change_class is not None
        and amendment.change_class not in planning_authority.CHANGE_CLASSES
    )
    if unknown_class:
        permitted = ", ".join(
            repr(value) for value in sorted(planning_authority.CHANGE_CLASSES)
        )
        problems.append(
            f"{subject}: 'change_class' is {amendment.change_class!r}, which the "
            f"authority policy does not name - next: record one of {permitted}"
        )
    if amendment.prior_result is not None and (
        amendment.is_replacement or amendment.field != "state"
    ):
        problems.append(
            f"{subject}: 'prior_result' is retained history, so it belongs only "
            "on a 'field: state' reopen - next: record it on the state amendment "
            "that returns the objective to active, or drop it"
        )
    if named and not written:
        problems.append(
            f"{subject}: 'criterion' is named without a 'replacement' text - "
            "next: write the complete statement the criterion becomes, or drop "
            "'criterion'"
        )
    elif written and not named:
        problems.append(
            "'replacement' is present without 'criterion' - next: name the "
            "criterion the replacement targets, or drop 'replacement'"
        )
    elif not named and not written and amendment.kind == "replacement":
        problems.append(
            f"{subject}: 'kind: replacement' requires 'criterion' and "
            "'replacement' - next: name the criterion and write its complete new "
            "text, or record the legacy scope amendment instead"
        )
    if amendment.kind == "replacement":
        if amendment.field is not None:
            problems.append(
                f"{subject}: a replacement also carries 'field' "
                f"({amendment.field!r}); 'field' means 'authorisation to reduce "
                "scope' and one field carries one meaning - next: drop 'field' "
                "from the replacement"
            )
        missing = [
            name
            for name, value in (
                ("state", amendment.state),
                ("classification", amendment.classification),
                ("authority", amendment.authority),
            )
            if not value
        ]
        if missing:
            problems.append(
                f"{subject}: 'kind: replacement' requires {', '.join(missing)} - "
                "next: record whether it is proposed or approved, what the change "
                "is classified as, and who approved it"
            )
        if written and not amendment.replacement.strip():
            problems.append(
                f"{subject}: the replacement text is empty - next: write the "
                "complete effective statement"
            )
        if amendment.state == "approved":
            if not (amendment.approved_by and amendment.approved_at):
                problems.append(
                    f"{subject}: an approved replacement requires 'approved_by' "
                    "and 'approved_at' - next: record who approved it and when"
                )
            elif amendment.classification and not unknown_class:
                refusal = planning_authority.may_approve(
                    amendment.classification,
                    amendment.resolved_change_class,
                    amendment.approved_by,
                )
                if refusal is not None:
                    problems.append(
                        f"{subject}: {refusal} - next: obtain the approving role's "
                        "approval, or record the truthful classification"
                    )
        if amendment.state == "proposed" and (
            amendment.approved_by or amendment.approved_at
        ):
            problems.append(
                f"{subject}: a proposed replacement carries no approval - next: "
                "drop 'approved_by' and 'approved_at' until it is approved"
            )
        if (
            declared is not None
            and amendment.criterion
            and amendment.criterion not in declared
        ):
            problems.append(
                f"{subject}: the objective declares no such criterion - next: use "
                f"one of {', '.join(sorted(declared))}, or admit the criterion "
                "before replacing it"
            )
        return problems
    if not amendment.field:
        problems.append(
            f"{subject}: a scope amendment requires 'field' - next: name the "
            "field it authorises, or make it a replacement"
        )
    carried = [
        name
        for name, value in (
            ("state", amendment.state),
            ("criterion", amendment.criterion),
            ("replacement", amendment.replacement),
            ("classification", amendment.classification),
            ("change_class", amendment.change_class),
            ("authority", amendment.authority),
            ("approved_by", amendment.approved_by),
            ("approved_at", amendment.approved_at),
        )
        if value is not None
    ]
    if carried and named == written:
        verb = "belongs" if len(carried) == 1 else "belong"
        problems.append(
            f"{subject}: {', '.join(carried)} {verb} only to a replacement, which "
            "is its own kind - next: set 'kind: replacement' and keep 'field' off "
            "the entry, or drop the replacement fields"
        )
    return problems


def criterion_fingerprint(text: str) -> str:
    """Return the content fingerprint of one criterion statement.

    The value is pure: NFC-normalised, its whitespace runs collapsed to one
    space, ``sha256`` of the UTF-8 bytes and the first
    :data:`FINGERPRINT_LENGTH` hex characters. Re-serialising or reordering the
    ledger cannot change it, no clock enters it and no counter has to be kept in
    step with the text.
    """
    normalised = " ".join(unicodedata.normalize("NFC", text).split())
    return hashlib.sha256(normalised.encode("utf-8")).hexdigest()[:FINGERPRINT_LENGTH]


@dataclass(frozen=True)
class CriterionText:
    """One criterion's admitted and effective text, and what produced them.

    ``admitted`` is ``CriterionRecord.statement`` and never moves. ``effective``
    is the last replacement in amendment order, or the admitted text when no
    replacement exists. ``fingerprint`` is derived from ``effective`` alone, so
    it is recomputable from the ledger and cannot drift from the text.
    """

    criterion: str
    admitted: str
    effective: str
    fingerprint: str
    replacements: tuple[AmendmentRecord, ...] = ()

    @property
    def amended(self) -> bool:
        """Return whether a replacement is in force for this criterion."""
        return bool(self.replacements)


class ObjectiveRecord(_Record):
    """One durable objective: the canonical shape of ``.ai/objectives.yaml``.

    ``statement``, ``owner``, ``milestone``, ``kind``, ``scope``, ``criteria``
    and ``sources`` are written at admission and append-only afterwards; an
    amendment is appended to ``amendments`` and never rewrites them. ``result``
    is present exactly when the state is ``achieved`` and ``disposition``
    exactly when it is not ``active``.
    """

    version: int = SCHEMA_VERSION
    id: str = Field(pattern=_OBJECTIVE_ID)
    statement: str = Field(min_length=1)
    owner: str = Field(min_length=1)
    milestone: str | None = None
    #: The authorising note a null ``milestone`` requires (a non-milestone
    #: objective is admissible only when someone says so, scenario A08).
    milestone_authorisation: str | None = None
    kind: Literal["product", "maintenance"]
    maintenance_justification: str | None = None
    scope: str = Field(min_length=1)
    state: Literal["active", "achieved", "deferred", "rejected", "superseded"]
    criteria: Annotated[tuple[CriterionRecord, ...], BeforeValidator(_as_tuple)]
    sources: Annotated[tuple[SourceRecord, ...], BeforeValidator(_as_tuple)] = ()
    amendments: Annotated[tuple[AmendmentRecord, ...], BeforeValidator(_as_tuple)] = ()
    continuation: ContinuationRecord | None = None
    result: ResultRecord | None = None
    disposition: DispositionRecord | None = None

    @model_validator(mode="after")
    def _check_shape(self) -> ObjectiveRecord:
        """Refuse an objective that violates the canonical shape."""
        self._check_admission()
        self._check_lifecycle()
        self._check_result()
        self._check_amendments()
        return self

    def _check_admission(self) -> None:
        """Refuse an incomplete admission."""
        if self.milestone is None and not self.milestone_authorisation:
            raise ValueError(
                "'milestone' is null, which needs an authorising note in "
                "'milestone_authorisation'"
            )
        if self.milestone is not None and self.milestone_authorisation:
            raise ValueError(
                "'milestone_authorisation' belongs only to an objective whose "
                "'milestone' is null"
            )
        if self.kind == "maintenance" and not self.maintenance_justification:
            raise ValueError("kind 'maintenance' requires 'maintenance_justification'")
        if self.kind == "product" and self.maintenance_justification:
            raise ValueError(
                "'maintenance_justification' belongs only to kind 'maintenance'"
            )
        if not self.criteria:
            raise ValueError("'criteria' must list at least one criterion")
        for criterion in self.criteria:
            if criterion.requires_discovery and not criterion.resolution_action:
                raise ValueError(
                    f"criterion {criterion.id!r} requires 'resolution_action' "
                    "because requires_discovery is true"
                )

    def _check_lifecycle(self) -> None:
        """Refuse a state that disagrees with ``result`` or ``disposition``."""
        if self.state == "achieved":
            if self.result is None:
                raise ValueError("state 'achieved' requires 'result'")
        elif self.result is not None:
            raise ValueError(f"state {self.state!r} must not carry 'result'")
        if self.state != "active" and self.disposition is None:
            raise ValueError(f"state {self.state!r} requires 'disposition'")
        if self.state == "active" and self.disposition is not None:
            raise ValueError("state 'active' must not carry 'disposition'")
        disposition = self.disposition
        if disposition is None:
            return
        if self.state == "deferred" and (
            not disposition.reentry_when or disposition.review_by is None
        ):
            raise ValueError(
                "state 'deferred' requires disposition 'reentry_when' and 'review_by'"
            )
        if self.state == "superseded" and not disposition.successor:
            raise ValueError("state 'superseded' requires disposition 'successor'")

    def _check_result(self) -> None:
        """Refuse evidence that names no criterion, or omits a mandatory one."""
        if self.result is None:
            return
        known = {criterion.id for criterion in self.criteria}
        for evidence in self.result.evidence:
            if evidence.criterion not in known:
                raise ValueError(
                    f"result evidence names criterion {evidence.criterion!r}, "
                    "which this objective does not declare"
                )
        proven = {evidence.criterion for evidence in self.result.evidence}
        unproven = [
            criterion.id
            for criterion in self.criteria
            if criterion.mandatory and criterion.id not in proven
        ]
        if unproven:
            raise ValueError(
                f"mandatory criteria without evidence: {', '.join(unproven)}"
            )

    def _check_amendments(self) -> None:
        """Refuse an amendment that names no declared criterion or repeats itself."""
        declared = frozenset(criterion.id for criterion in self.criteria)
        identified: set[tuple[str | None, date, str, str]] = set()
        for amendment in self.amendments:
            refusals = _amendment_refusals(
                amendment,
                objective_id=self.id,
                declared=declared,
            )
            if refusals:
                raise ValueError(" ".join(refusals))
            if not amendment.is_replacement:
                continue
            identity = (
                amendment.criterion,
                amendment.date,
                amendment.actor,
                amendment.rationale,
            )
            if identity in identified:
                raise ValueError(
                    f"objective {self.id!r}, criterion {amendment.criterion!r}: "
                    "two replacements share the date, the actor and the rationale "
                    "with different text, so the history is ambiguous - next: keep "
                    "one entry, because an ambiguous history cannot be resolved by "
                    "choosing one arbitrarily"
                )
            identified.add(identity)

    def effective_criterion(self, criterion_id: str) -> CriterionText:
        """Return one criterion's admitted and effective text in this objective.

        Amendment order is the ledger order, never the date: two entries may
        share a date, and a later replacement supersedes an earlier one for the
        same criterion. Only an ``approved`` replacement moves the text, and
        ``statement`` is never rewritten, so the admitted promise survives the
        amendment that supersedes it.
        """
        criterion = next(
            (item for item in self.criteria if item.id == criterion_id),
            None,
        )
        if criterion is None:
            raise LookupError(
                f"{self.id} declares no criterion {criterion_id!r}; the admitted "
                f"criteria are {', '.join(item.id for item in self.criteria)}"
            )
        applied = tuple(
            amendment
            for amendment in self.amendments
            if amendment.is_replacement
            and amendment.criterion == criterion_id
            and amendment.state == "approved"
        )
        effective = criterion.statement
        for amendment in applied:
            if amendment.replacement is None:
                raise ValueError(
                    f"{self.id} holds a replacement for criterion "
                    f"{criterion_id!r} with no text; the amendment schema refuses "
                    "such an entry, so this record did not come through the loader"
                )
            effective = amendment.replacement
        return CriterionText(
            criterion=criterion_id,
            admitted=criterion.statement,
            effective=effective,
            fingerprint=criterion_fingerprint(effective),
            replacements=applied,
        )


class ObjectiveLedger(_Record):
    """``.ai/objectives.yaml``: the objective home and its schema version."""

    version: int = SCHEMA_VERSION
    objectives: Annotated[tuple[ObjectiveRecord, ...], BeforeValidator(_as_tuple)] = ()


class MilestoneRecord(_Record):
    """One ``.ai/roadmap.yaml`` milestone row, read by field."""

    id: str = Field(pattern=_MILESTONE_ID)
    track: str = Field(min_length=1)
    title: str = Field(min_length=1)
    status: Literal[
        "planned",
        "in-progress",
        "blocked",
        "accepted",
        "superseded",
        "archived",
    ]
    owner: str = Field(min_length=1)
    plan: str | None = None
    review_by: OptionalDate = None
    blocked_by: str | None = None
    accepts_when: Claims = ()


class Registry(_Record):
    """``.ai/roadmap.yaml``: the only milestone state in the repository."""

    version: int = SCHEMA_VERSION
    updated: OptionalDate = None
    tracks: Mapping[str, str] = Field(default_factory=dict)
    milestones: Annotated[tuple[MilestoneRecord, ...], BeforeValidator(_as_tuple)] = ()


class BatchContextUpdate(_Record):
    """One append-only addition to a batch's shared context.

    An update appends a revision-stamped entry instead of rewriting the entry it
    follows, so a second update leaves the first one inspectable and an
    interrupted execution resumes from the durable sequence alone.
    """

    revision: str = Field(min_length=1)
    note: str = Field(min_length=1)


class BatchContextRecord(_Record):
    """The shared context a batch parent hands to every member.

    The block carries the six facts a member needs before it can work -
    ``objectives``, ``acceptance_criteria``, ``constraints``, ``findings``,
    ``decisions`` and ``expected_evidence`` - plus the ``updates`` sequence that
    extends them. Every fact is optional because a batch need not restate each
    one, but a block stating none of them carries no context and is refused, so
    an empty object can never stand in for a real hand-off.

    ``objectives`` restates the parent's declared objective set for the members;
    the declared set itself is the parent's ``objective`` field, which is what
    the subset and coverage rules read and what objective membership derives
    from. ``acceptance_criteria`` restates the integrated acceptance the members
    are judged on; the acceptance gate's home stays the parent's task-level
    ``acceptance_criteria`` field.
    """

    objectives: Annotated[
        tuple[str, ...],
        BeforeValidator(normalise_objective_refs),
    ] = ()
    acceptance_criteria: Texts = ()
    constraints: Texts = ()
    findings: Texts = ()
    decisions: Texts = ()
    expected_evidence: Texts = ()
    updates: Annotated[
        tuple[BatchContextUpdate, ...],
        BeforeValidator(_as_tuple),
    ] = ()

    @model_validator(mode="after")
    def _check_not_empty(self) -> BatchContextRecord:
        """Refuse a context that states none of the facts it exists to carry."""
        if not any((
            self.objectives,
            self.acceptance_criteria,
            self.constraints,
            self.findings,
            self.decisions,
            self.expected_evidence,
            self.updates,
        )):
            raise ValueError(
                "'batch_context' is empty; it must carry at least one of "
                "'objectives', 'acceptance_criteria', 'constraints', 'findings', "
                "'decisions', 'expected_evidence' or 'updates'"
            )
        return self


class TaskRecord(_Record):
    """One task file, with the fields the contract needs and the legacy set.

    ``objective`` is a sequence because one task may serve two justified
    objectives (R01); membership is derived from it and never stored as an
    inverse list. ``blocked_by`` accepts the legacy ``list | str`` union and is
    normalised to a tuple. Every other declared legacy field, and every
    undeclared one, is kept verbatim in ``legacy`` so that a refusal is never a
    silent drop.

    ``batch_parent`` is the only home of batch membership: a member names its
    parent and the parent stores no member list. ``batch_context`` is the shared
    context only a ``type: batch`` parent carries; the structural rules over
    both fields are decided in :func:`_check_batch_structure`.
    """

    version: int = SCHEMA_VERSION
    id: str = Field(pattern=_REFERENCE_ID)
    title: str = Field(min_length=1)
    type: str | None = None
    status: str = Field(min_length=1)
    priority: str | None = None
    roadmap_milestone: str | None = None
    objective: Annotated[
        tuple[str, ...],
        BeforeValidator(normalise_objective_refs),
    ] = ()
    depends_on: References = ()
    verifies: References = ()
    blocked_by: References = ()
    source_reference: str | None = None
    source_section: str | None = None
    source_findings: References = ()
    description: str | None = None
    files: Annotated[tuple[Mapping[str, Any], ...], BeforeValidator(_as_tuple)] = ()
    changes: Annotated[
        tuple[str | Mapping[str, Any], ...],
        BeforeValidator(_as_tuple),
    ] = ()
    acceptance_criteria: Texts = ()
    acceptance_evidence: Texts = ()
    tests_to_run: Texts = ()
    out_of_scope: Texts = ()
    risk: str | None = None
    documentation_impact: DocumentationImpact | str | Mapping[str, Any] | None = None
    closure: ClosureRecord | None = None
    research_verdict: Literal["go", "go-with-changes", "no-go"] | None = None
    residual_items: Annotated[
        tuple[ResidualItemRecord, ...],
        BeforeValidator(_as_tuple),
    ] = ()
    executor: str | None = None
    verification_owner: str | None = None
    validate_gate: str | None = None
    failure_action: str | None = None
    #: The one parent this record belongs to, when it is a batch member. Absent
    #: is the ordinary case and is not a finding.
    batch_parent: str | None = None
    #: The shared context a batch parent hands to its members; refused on any
    #: other type by :func:`_check_batch_structure`.
    batch_context: BatchContextRecord | None = None
    #: The file this record was read from. Set by the loader and never by the
    #: document, so a duplicate-id finding can name both origins.
    source_path: str = ""
    legacy: Mapping[str, Any] = Field(default_factory=dict)

    @field_validator("id", mode="before")
    @classmethod
    def _refuse_numeric_id(cls, value: object) -> object:
        """Refuse an integer id with the message that tells the author to quote it."""
        return _quoted(value)

    @field_validator("batch_parent", mode="before")
    @classmethod
    def _normalise_batch_parent(cls, value: object) -> object:
        """Refuse an integer parent id, and read a blank value as no parent."""
        quoted = _quoted(value)
        if isinstance(quoted, str) and not quoted.strip():
            return None
        return quoted

    @field_validator(
        "depends_on",
        "verifies",
        "blocked_by",
        "source_findings",
        mode="before",
    )
    @classmethod
    def _normalise_reference_fields(
        cls,
        value: object,
        info: ValidationInfo,
    ) -> object:
        """Normalise every reference field, including the legacy union."""
        return _normalise_references(value, info.field_name or "reference")

    @property
    def label(self) -> str:
        """Return the stable display label: the declared id."""
        return self.id

    @property
    def number(self) -> int | None:
        """Return the numeric prefix of the id, when it has one."""
        match = _TASK_NUMBER.match(self.id)
        return int(match.group(1)) if match else None

    @property
    def is_terminal(self) -> bool:
        """Return whether the declared status is a terminal one."""
        return self.status.strip().lower() in TERMINAL_TASK_STATUSES


#: Dispatch table: record kind -> version -> model. ``version`` is read from the
#: document itself and defaults to :data:`SCHEMA_VERSION`, because no task file
#: in the live corpus carries a ``version`` field.
SCHEMA_VERSIONS: Mapping[str, Mapping[int, type[BaseModel]]] = {
    "registry": {1: Registry},
    "objectives": {1: ObjectiveLedger},
    "milestone": {1: MilestoneRecord},
    "objective": {1: ObjectiveRecord},
    "task": {1: TaskRecord},
}


# ---------------------------------------------------------------------------
# The accepted task field set
# ---------------------------------------------------------------------------

#: Fields this module models as typed fields, canonical or legacy.
_TYPED_TASK_FIELDS = frozenset({
    "version",
    "id",
    "title",
    "type",
    "status",
    "priority",
    "roadmap_milestone",
    "objective",
    "depends_on",
    "verifies",
    "blocked_by",
    "source_reference",
    "source_section",
    "source_findings",
    "description",
    "files",
    "changes",
    "acceptance_criteria",
    "acceptance_evidence",
    "tests_to_run",
    "out_of_scope",
    "risk",
    "documentation_impact",
    "closure",
    "research_verdict",
    "residual_items",
    "executor",
    "verification_owner",
    "validate_gate",
    "failure_action",
    "batch_parent",
    "batch_context",
})

#: The legacy field set, accepted by name with a normalised interpretation.
#:
#: Every field here is declared because the live queue already carries it:
#: refusing it would reject the corpus this window exists to migrate. The ones
#: with a defined interpretation are typed fields above - ``blocked_by`` as the
#: ``list | str`` union normalised to a sequence, ``source_findings`` as
#: references, ``executor``/``verification_owner``/``validate_gate``/
#: ``failure_action`` as text. The rest are the one-off keys the audit
#: enumerated; they are preserved verbatim in ``TaskRecord.legacy`` so that an
#: accepted legacy field and an undeclared field stay distinguishable in the
#: finding log.
LEGACY_TASK_FIELDS = frozenset({
    "executor",
    "verification_owner",
    "validate_gate",
    "source_findings",
    "goals",
    "ownership",
    "amendments",
    "verification_steps",
    "pass_criteria",
    "failure_action",
    "blocked_by",
    "research_gate",
    "deliverables",
    "unblocked",
    "acceptance_note",
    "extra_context",
    "execution",
    "blockers",
    "prepared_evidence",
    "addendum",
    "coordination",
    "time_budget",
    "blocker",
    "record_correction",
    "evidence",
    "evidence_reference",
    "handoff",
    "codex_review",
    "constraints",
    "former_id",
    "rollback_note",
    "g1_addendum",
    "related_plan",
    "approved_bounds",
    "approved_bounds_sha256",
    "codex_acceptance",
    "codex_acceptance_recovery_20261124",
    "codex_rework",
    "implementation_evidence",
    "baseline_revision",
    "candidate_revision",
    "r1_only_revision",
    "notes",
    "feat_react_owner_decision_union",
    "feat_react_criteria_addendum",
    "superseded_criteria",
    "verification_report",
    "remaining_verification",
    "regenerate",
    "evidence_correction",
    "refusal_payload_correction",
    # Integrated upstream (feat/react) record fields, preserved verbatim.
    "acceptance_note_superseded",
    "completion_note",
    "completion_note_required",
    "criterion_supersession",
    "perf_01_handover",
    "provenance_note",
    "renumbering_map",
})

#: Every task field the loader accepts: the typed set plus the legacy set.
TASK_FIELDS = _TYPED_TASK_FIELDS | LEGACY_TASK_FIELDS


# ---------------------------------------------------------------------------
# Findings plumbing
# ---------------------------------------------------------------------------


def _publish(local: Sequence[Finding], sink: list[Finding] | None) -> None:
    """Pass collected findings to ``sink``, or log them when there is none."""
    if sink is not None:
        sink.extend(local)
        return
    for finding in local:
        logger.warning("[%s] %s: %s", finding.level, finding.check, finding.detail)


def _attempt[T](findings: list[Finding], loader: Callable[[], T]) -> T | None:
    """Run ``loader`` and turn a refusal into its finding, or return ``None``."""
    try:
        return loader()
    except RecordSchemaError as exc:
        findings.append(Finding(LEVEL_FAIL, exc.check, str(exc)))
        return None


def _split_unknown(
    document: Mapping[str, Any],
    known: frozenset[str],
    source: str,
    findings: list[Finding],
) -> dict[str, Any]:
    """Return the declared fields and warn once per undeclared key."""
    accepted: dict[str, Any] = {}
    for key, value in document.items():
        name = str(key)
        if name in known:
            accepted[name] = value
        else:
            findings.append(warn(
                CHECK_UNKNOWN_FIELD,
                f"{source}: field {name!r} is not part of the declared field set",
            ))
    return accepted


# ---------------------------------------------------------------------------
# Registry
# ---------------------------------------------------------------------------

_REGISTRY_KEYS = frozenset({"version", "updated", "tracks", "milestones"})
_OBJECTIVE_LEDGER_KEYS = frozenset({"version", "objectives"})


def load_registry(root: Path, findings: list[Finding] | None = None) -> Registry:
    """Return the parsed milestone registry, or raise :class:`RecordSchemaError`."""
    local: list[Finding] = []
    try:
        registry = _read_registry(root, local)
    finally:
        _publish(local, findings)
    return registry


def _text_claims(
    identifier: str,
    value: Any,
    location: str,
) -> tuple[tuple[str, ...], list[Finding]]:
    """Return one milestone row's textual claims and a ``FAIL`` per other shape.

    The row must still load. Dropping it would turn every task that names the
    milestone into an unknown-milestone finding and hide the defect behind a
    cascade, so the row keeps its textual claims in order, each item that is not
    text is reported here against the milestone id and its one-based position,
    and ``str`` is never applied to it. An absent value is no claim and is not a
    finding.
    """
    if value is None:
        return (), []
    if isinstance(value, (list, tuple)):
        items: Sequence[Any] = value
    else:
        items = (value,)
    claims: list[str] = []
    findings: list[Finding] = []
    for position, item in enumerate(items, start=1):
        if isinstance(item, str):
            claims.append(item)
            continue
        findings.append(fail(
            CHECK_CLAIM_SHAPE,
            f"{location}: milestone {identifier!r}, claim {position}: "
            f"{_claim_shape_message(type(item).__name__)}",
        ))
    return tuple(claims), findings


def _read_registry(root: Path, findings: list[Finding]) -> Registry:
    """Read one registry, warning per refused row and failing per non-text claim.

    A row that its model refuses is reported and not loaded, as before. A row
    whose ``accepts_when`` carries an item that is not text is different: the
    shape is a finding, not a reason to drop the row (425).
    """
    path = root / REGISTRY_PATH
    source = _relative(path, root)
    document = _load_single_document(path, source)
    version = _record_version(document, "registry", source)
    accepted = _split_unknown(document, _REGISTRY_KEYS, source, findings)
    entries = accepted.get("milestones")
    if not isinstance(entries, list):
        raise RecordSchemaError(
            f"{source}: 'milestones' must be a list, not {type(entries).__name__}"
        )
    milestones: list[MilestoneRecord] = []
    for order, entry in enumerate(entries):
        if not isinstance(entry, Mapping):
            findings.append(warn(
                CHECK_RECORD_SHAPE,
                f"{source}: milestones[{order}] is not a mapping",
            ))
            continue
        row = dict(entry)
        identifier = row.get("id")
        claims, claim_findings = _text_claims(
            str(identifier) if identifier is not None else f"milestones[{order}]",
            row.get("accepts_when"),
            source,
        )
        findings.extend(claim_findings)
        if "accepts_when" in row:
            row["accepts_when"] = claims
        try:
            milestones.append(MilestoneRecord.model_validate(row))
        except ValidationError as exc:
            findings.append(warn(
                CHECK_RECORD_SHAPE,
                f"{source}: milestones[{order}]: {_describe_errors(exc)}",
            ))
    header = {key: value for key, value in accepted.items() if key != "milestones"}
    header["milestones"] = milestones
    header["version"] = version
    return Registry.model_validate(header)


# ---------------------------------------------------------------------------
# Objectives
# ---------------------------------------------------------------------------


def load_objectives(
    root: Path,
    findings: list[Finding] | None = None,
) -> ObjectiveLedger:
    """Return the objective ledger; a refused objective is a ``FAIL`` finding."""
    local: list[Finding] = []
    try:
        ledger = _read_objectives(root, local)
    finally:
        _publish(local, findings)
    return ledger


def _read_objectives(root: Path, findings: list[Finding]) -> ObjectiveLedger:
    """Read one objective ledger, failing per objective that breaks the shape."""
    path = root / OBJECTIVES_PATH
    source = _relative(path, root)
    document = _load_single_document(path, source)
    version = _record_version(document, "objectives", source)
    accepted = _split_unknown(document, _OBJECTIVE_LEDGER_KEYS, source, findings)
    entries = accepted.get("objectives")
    if not isinstance(entries, list):
        raise RecordSchemaError(
            f"{source}: 'objectives' must be a list, not {type(entries).__name__}"
        )
    objectives: list[ObjectiveRecord] = []
    for order, entry in enumerate(entries):
        if not isinstance(entry, Mapping):
            findings.append(fail(
                CHECK_OBJECTIVE_SHAPE,
                f"{source}: objectives[{order}] is not a mapping",
            ))
            continue
        try:
            objectives.append(ObjectiveRecord.model_validate(dict(entry)))
        except ValidationError as exc:
            findings.append(fail(
                CHECK_OBJECTIVE_SHAPE,
                f"{source}: objectives[{order}]: {_describe_errors(exc)}",
            ))
    return ObjectiveLedger(version=version, objectives=tuple(objectives))


# ---------------------------------------------------------------------------
# Tasks
# ---------------------------------------------------------------------------


def task_paths(root: Path) -> list[Path]:
    """Return every task file under ``.ai/tasks``, templates excluded."""
    base = root / TASKS_ROOT
    if not base.is_dir():
        return []
    paths: list[Path] = []
    for directory in sorted(
        path
        for path in base.iterdir()
        if path.is_dir() and path.name not in NON_TASK_DIRECTORIES
    ):
        paths.extend(
            sorted(
                candidate
                for candidate in directory.iterdir()
                if candidate.is_file() and candidate.suffix in TASK_SUFFIXES
            )
        )
    return paths


def load_tasks(
    root: Path,
    findings: list[Finding] | None = None,
) -> tuple[TaskRecord, ...]:
    """Return every task record, warning once per record the schema refuses."""
    local: list[Finding] = []
    try:
        records = _read_tasks(root, local)
    finally:
        _publish(local, findings)
    return records


def _read_tasks(root: Path, findings: list[Finding]) -> tuple[TaskRecord, ...]:
    """Read every task file, partitioning the declared and undeclared fields."""
    records: list[TaskRecord] = []
    for path in task_paths(root):
        record = _read_task(path, root, findings)
        if record is not None:
            records.append(record)
    return tuple(records)


def _read_task(path: Path, root: Path, findings: list[Finding]) -> TaskRecord | None:
    """Read one task file into a record, or report it and return ``None``."""
    source = _relative(path, root)
    try:
        document = _load_single_document(path, source)
        version = _record_version(document, "task", source)
    except RecordSchemaError as exc:
        level = LEVEL_FAIL if exc.check in FAIL_CHECKS else LEVEL_WARN
        findings.append(Finding(level, exc.check, str(exc)))
        return None
    accepted, legacy, unknown = _partition_task(document)
    for key in unknown:
        findings.append(warn(
            CHECK_UNKNOWN_FIELD,
            f"{source}: field {key!r} is neither a canonical nor a declared legacy "
            "task field",
        ))
    for field in TASK_WINDOW_REQUIRED_FIELDS:
        if field not in document:
            findings.append(warn(
                CHECK_MISSING_FIELD,
                f"{source}: required field {field!r} is absent",
            ))
    accepted["legacy"] = legacy
    accepted["version"] = version
    accepted["source_path"] = source
    try:
        record = TaskRecord.model_validate(accepted)
    except ValidationError as exc:
        findings.append(warn(
            CHECK_RECORD_SHAPE,
            f"{source}: {_describe_errors(exc)}",
        ))
        return None
    _check_task_status(record, source, findings)
    _check_task_type(record, source, findings)
    return record


def _check_task_status(
    record: TaskRecord,
    source: str,
    findings: list[Finding],
) -> None:
    """Warn once when the declared status is outside the closed vocabulary."""
    status = record.status.strip()
    if status in TASK_STATUSES:
        return
    candidate = status.lower().replace("_", "-")
    if candidate in TASK_STATUSES:
        detail = f"status {status!r} is outside the vocabulary; write {candidate!r}"
    else:
        detail = (
            f"status {status!r} is outside the vocabulary "
            f"({'|'.join(sorted(TASK_STATUSES))})"
        )
    findings.append(warn(CHECK_TASK_STATUS, f"{source}: {detail}"))


def _check_task_type(
    record: TaskRecord,
    source: str,
    findings: list[Finding],
) -> None:
    """Warn once when a declared type is outside the closed vocabulary.

    An absent ``type`` is silent here on purpose: it is already exactly one
    ``schema-missing-field`` warning, and a second finding would report the same
    absence twice - which the compatibility window counts as a regression on a
    record this task did not touch.
    """
    if record.type is None:
        return
    declared = record.type.strip()
    if declared in TASK_TYPES:
        return
    candidate = declared.lower().replace("_", "-")
    if candidate in TASK_TYPES:
        detail = f"type {declared!r} is outside the vocabulary; write {candidate!r}"
    else:
        detail = (
            f"type {declared!r} is outside the vocabulary "
            f"({'|'.join(sorted(TASK_TYPES))})"
        )
    findings.append(warn(CHECK_TASK_TYPE, f"{source}: {detail}"))


def _partition_task(
    document: Mapping[str, Any],
) -> tuple[dict[str, Any], dict[str, Any], tuple[str, ...]]:
    """Split a task document into typed fields, preserved fields and unknowns.

    Nothing is dropped: a declared legacy field and an undeclared field both
    keep their value in ``TaskRecord.legacy``; only the finding differs.
    """
    accepted: dict[str, Any] = {}
    preserved: dict[str, Any] = {}
    unknown: list[str] = []
    for key, value in document.items():
        name = str(key)
        if name in _TYPED_TASK_FIELDS:
            accepted[name] = value
            continue
        preserved[name] = value
        if name not in LEGACY_TASK_FIELDS:
            unknown.append(name)
    return accepted, preserved, tuple(unknown)


# ---------------------------------------------------------------------------
# Dependency receipts
# ---------------------------------------------------------------------------


class ReceiptTask(_Record):
    """One task whose outcome a milestone receipt records."""

    id: str = Field(pattern=_REFERENCE_ID)
    outcome: Literal["done", "accepted", "superseded", "archived", "cancelled"]
    replaced_by: str | None = None


class ReceiptBlock(_Record):
    """One fenced YAML block in ``docs/roadmap/archive/<year>.md``.

    The block shape this module fixes for tasks 395 and 397: ``milestone``,
    ``satisfied_at`` (the revision at which the recorded evidence still exists)
    and one ``{id, outcome, replaced_by}`` per task. A block is append-only and
    a milestone has at most one.
    """

    milestone: str = Field(pattern=_MILESTONE_ID)
    satisfied_at: str = Field(min_length=1)
    tasks: Annotated[tuple[ReceiptTask, ...], BeforeValidator(_as_tuple)]


@dataclass(frozen=True)
class ReceiptEntry:
    """One recorded task outcome, as a reader of the receipts sees it."""

    id: str
    outcome: str
    milestone: str
    satisfied_at: str
    replaced_by: str | None = None

    @property
    def satisfies(self) -> bool:
        """Return whether this outcome satisfies a dependent."""
        return self.outcome in SATISFYING_OUTCOMES


@dataclass(frozen=True)
class ReceiptLedger:
    """Every dependency receipt the archive holds, and the retired-id set."""

    entries: tuple[ReceiptEntry, ...] = ()
    blocks: tuple[ReceiptBlock, ...] = ()

    @property
    def retired_ids(self) -> frozenset[str]:
        """Return every id the archive has retired."""
        return frozenset(entry.id for entry in self.entries)

    @property
    def by_id(self) -> Mapping[str, ReceiptEntry]:
        """Return every receipt keyed by the id it retires, read-only."""
        return MappingProxyType({entry.id: entry for entry in self.entries})

    @property
    def satisfying_ids(self) -> frozenset[str]:
        """Return the ids whose recorded outcome satisfies a dependent."""
        return frozenset(entry.id for entry in self.entries if entry.satisfies)

    def resolve(self, identifier: str) -> ReceiptEntry | None:
        """Return the receipt for ``identifier``, when the archive holds one."""
        for entry in self.entries:
            if entry.id == identifier:
                return entry
        return None

    def satisfies(self, identifier: str) -> bool:
        """Return whether ``identifier`` is satisfied by a recorded outcome."""
        entry = self.resolve(identifier)
        return entry is not None and entry.satisfies


def load_receipts(root: Path, findings: list[Finding] | None = None) -> ReceiptLedger:
    """Return the archive receipts; a malformed block is a ``FAIL`` finding."""
    local: list[Finding] = []
    try:
        ledger = _read_receipts(root, local)
    finally:
        _publish(local, findings)
    return ledger


def _read_receipts(root: Path, findings: list[Finding]) -> ReceiptLedger:
    """Read every fenced YAML block under ``docs/roadmap/archive``."""
    directory = root / ARCHIVE_DIR
    if not directory.is_dir():
        return ReceiptLedger()
    blocks: list[ReceiptBlock] = []
    entries: list[ReceiptEntry] = []
    by_milestone: dict[str, str] = {}
    by_id: dict[str, str] = {}
    for path in sorted(directory.glob("*.md")):
        source = _relative(path, root)
        parsed = _yaml_blocks(path, source, findings)
        for order, block in enumerate(parsed, start=1):
            location = f"{source}: receipts block #{order}"
            try:
                receipt = ReceiptBlock.model_validate(block)
            except ValidationError as exc:
                findings.append(fail(
                    CHECK_ARCHIVE_RECEIPTS,
                    f"{location} is malformed: {_describe_errors(exc)}",
                ))
                continue
            if receipt.milestone in by_milestone:
                findings.append(fail(
                    CHECK_ARCHIVE_RECEIPTS,
                    f"{location} repeats the block for {receipt.milestone}, already "
                    f"recorded in {by_milestone[receipt.milestone]}",
                ))
                continue
            by_milestone[receipt.milestone] = location
            for task in receipt.tasks:
                if task.id in by_id:
                    findings.append(fail(
                        CHECK_DUPLICATE_ID,
                        f"{location} records task id {task.id!r}, already recorded "
                        f"in {by_id[task.id]}",
                    ))
                    continue
                by_id[task.id] = location
                entries.append(ReceiptEntry(
                    id=task.id,
                    outcome=task.outcome,
                    milestone=receipt.milestone,
                    satisfied_at=receipt.satisfied_at,
                    replaced_by=task.replaced_by,
                ))
            blocks.append(receipt)
    return ReceiptLedger(entries=tuple(entries), blocks=tuple(blocks))


def _yaml_blocks(
    path: Path,
    source: str,
    findings: list[Finding],
) -> list[Mapping[str, Any]]:
    """Return the fenced YAML documents of one archive file."""
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        findings.append(fail(CHECK_ARCHIVE_RECEIPTS, f"{source}: cannot read: {exc}"))
        return []
    blocks: list[Mapping[str, Any]] = []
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
        content = "\n".join(lines[start:stop])
        index = stop + 1
        try:
            documents = list(yaml.load_all(content, Loader=StrictLoader))
        except yaml.YAMLError as exc:
            check = CHECK_ARCHIVE_RECEIPTS
            if _is_duplicate_key(exc):
                check = CHECK_DUPLICATE_KEY
            findings.append(Finding(
                LEVEL_FAIL,
                check,
                f"{source}: receipts block at line {start} is not readable: "
                f"{_yaml_message(exc)}",
            ))
            continue
        if len(documents) != 1:
            findings.append(fail(
                CHECK_ARCHIVE_RECEIPTS,
                f"{source}: receipts block at line {start} holds "
                f"{len(documents)} YAML documents; a block holds exactly one",
            ))
            continue
        document = documents[0]
        if not isinstance(document, Mapping):
            findings.append(fail(
                CHECK_ARCHIVE_RECEIPTS,
                f"{source}: receipts block at line {start} must be a mapping",
            ))
            continue
        blocks.append(document)
    return blocks


# ---------------------------------------------------------------------------
# Post-load passes
# ---------------------------------------------------------------------------


def _task_outcome(task: TaskRecord) -> str | None:
    """Return the outcome a receipt must record for this task, or ``None``.

    The closure block is the state-bearing record once it exists (see
    ``Closure`` in ``docs/00-overview/development-process.md``), so its ``state``
    is the outcome; a record without one falls back to its ``status``. Only a
    terminal record supplies an outcome at all, because a live record can never
    be the record a receipt describes.
    """
    if not task.is_terminal:
        return None
    if task.closure is not None:
        return task.closure.state
    return task.status.strip().lower()


def _retired_id_detail(
    label: str,
    identifier: str,
    origin: str,
    outcome: str | None,
    entry: ReceiptEntry,
) -> str:
    """Return the refusal that names the record and the receipt it reuses."""
    claimed = (
        "carries no terminal outcome"
        if outcome is None
        else f"carries outcome {outcome!r}"
    )
    return (
        f"{label} id {identifier!r} at {origin} is already retired by the "
        f"{entry.milestone} receipt at {entry.satisfied_at}, which records "
        f"outcome {entry.outcome!r}; the record {claimed} and cannot be the "
        "record that receipt describes"
    )


def _collect_unique(
    pairs: Iterable[tuple[str, str, str | None]],
    label: str,
    retired: Mapping[str, ReceiptEntry],
    findings: list[Finding],
) -> None:
    """Report a repeated id, and an id a receipt retired that this record reuses.

    ``pairs`` carries each record's origin and the outcome it claims, when its
    kind has one. A task supplies its terminal outcome; a milestone, an
    objective and a criterion supply ``None`` and keep the absolute refusal. An
    id a receipt retired is admitted only when the record *is* the one that
    receipt describes: it is terminal and its outcome equals the receipt's. A
    non-terminal record, or a terminal one whose outcome differs, reuses the id.
    """
    seen: dict[str, str] = {}
    for identifier, origin, outcome in pairs:
        if identifier in seen:
            findings.append(fail(
                CHECK_DUPLICATE_ID,
                f"{label} id {identifier!r} appears more than once "
                f"({seen[identifier]} and {origin})",
            ))
            continue
        seen[identifier] = origin
        entry = retired.get(identifier)
        if entry is None or (outcome is not None and outcome == entry.outcome):
            continue
        findings.append(fail(
            CHECK_RETIRED_ID,
            _retired_id_detail(label, identifier, origin, outcome, entry),
        ))


def _check_unique_ids(
    registry: Registry | None,
    ledger: ObjectiveLedger | None,
    tasks: Sequence[TaskRecord],
    receipts: ReceiptLedger,
    findings: list[Finding],
) -> None:
    """Refuse a duplicate id and an id that reuses one a receipt retired."""
    retired = receipts.by_id
    if registry is not None:
        _collect_unique(
            (
                (milestone.id, REGISTRY_PATH.as_posix(), None)
                for milestone in registry.milestones
            ),
            "milestone",
            retired,
            findings,
        )
    _collect_unique(
        ((task.id, task.source_path, _task_outcome(task)) for task in tasks),
        "task",
        retired,
        findings,
    )
    if ledger is None:
        return
    _collect_unique(
        (
            (objective.id, OBJECTIVES_PATH.as_posix(), None)
            for objective in ledger.objectives
        ),
        "objective",
        retired,
        findings,
    )
    for objective in ledger.objectives:
        _collect_unique(
            (
                (criterion.id, f"{OBJECTIVES_PATH.as_posix()}#{objective.id}", None)
                for criterion in objective.criteria
            ),
            f"criterion of {objective.id}",
            {},
            findings,
        )


def _check_finding_ids(ledger: ObjectiveLedger, findings: list[Finding]) -> None:
    """Refuse a finding id repeated inside one objective's same source.

    A local finding id is unique only inside its report: two reports may both
    use ``O3`` (scenario A02), and the identity that must not collide is the
    pair ``(source, finding)`` - see :func:`finding_identity`.
    """
    for objective in ledger.objectives:
        seen: set[tuple[str, str]] = set()
        for source in objective.sources:
            for finding in source.findings:
                key = (source.source, finding)
                if key in seen:
                    findings.append(fail(
                        CHECK_DUPLICATE_ID,
                        f"finding {finding!r} of {objective.id} repeats source "
                        f"{source.source!r}; a local finding id is unique only "
                        "inside one report",
                    ))
                    continue
                seen.add(key)


def _check_successors(ledger: ObjectiveLedger, findings: list[Finding]) -> None:
    """Refuse a successor that does not exist or that closes a cycle."""
    successors: dict[str, str] = {}
    for objective in ledger.objectives:
        disposition = objective.disposition
        if disposition is not None and disposition.successor:
            successors[objective.id] = disposition.successor
    known = {objective.id for objective in ledger.objectives}
    for identifier, successor in successors.items():
        if successor not in known:
            findings.append(fail(
                CHECK_OBJECTIVE_SHAPE,
                f"{OBJECTIVES_PATH.as_posix()}: {identifier} is superseded by "
                f"{successor!r}, which is not an objective in the ledger",
            ))
    reported: set[str] = set()
    for identifier in sorted(successors):
        if identifier in reported:
            continue
        path: list[str] = []
        current: str | None = identifier
        while current is not None and current in successors:
            if current in reported:
                break
            if current in path:
                cycle = " -> ".join([*path[path.index(current):], current])
                findings.append(fail(
                    CHECK_OBJECTIVE_SHAPE,
                    f"{OBJECTIVES_PATH.as_posix()}: the successor chain {cycle} "
                    "forms a cycle",
                ))
                break
            path.append(current)
            current = successors[current]
        reported.update(path)


def finding_identity(source: str, finding: str) -> str:
    """Return the source-qualified identity of one local finding id."""
    return f"{source}#{finding}"


def _evidence_is_stale(entry: EvidenceRecord, effective: CriterionText) -> bool:
    """Return whether a recorded proof no longer proves the effective text.

    A fingerprint-less row proves an unchanged criterion and is stale as soon as
    an approved replacement exists, because the row carries no evidence of
    *which* text it proved. A fingerprinted row is stale when the value differs
    from the current effective text. This is the single staleness rule; the
    acceptance gate and the ``check`` warning both read it.
    """
    if entry.criterion_fingerprint is None:
        return effective.amended
    return entry.criterion_fingerprint != effective.fingerprint


def _check_stale_evidence(
    ledger: ObjectiveLedger,
    findings: list[Finding],
) -> None:
    """Warn when a recorded proof no longer matches its effective criterion.

    Staleness is reported, never refused at load: an evidence entry is a fact
    that was recorded, and :meth:`ObjectiveRecord._check_result` stays
    presence-only so one stale row cannot make the corpus unloadable (417). The
    acceptance gate refuses the proof; this warning makes the missing
    revalidation visible in the one lane a maintainer runs.
    """
    for objective in ledger.objectives:
        if objective.result is None:
            continue
        for entry in objective.result.evidence:
            try:
                effective = objective.effective_criterion(entry.criterion)
            except LookupError:
                continue  # _check_result already refuses an undeclared criterion
            if not _evidence_is_stale(entry, effective):
                continue
            carried = entry.criterion_fingerprint or "no fingerprint"
            findings.append(warn(
                CHECK_STALE_EVIDENCE,
                f"{OBJECTIVES_PATH.as_posix()}#{objective.id}/{entry.criterion}: "
                f"the evidence row at {entry.path!r} carries {carried} and no "
                "longer proves the current effective text "
                f"(fingerprint {effective.fingerprint}); a prior proof never "
                "satisfies an amended criterion - next: append a revalidated "
                "evidence row carrying the current fingerprint",
            ))


# ---------------------------------------------------------------------------
# The execution-batch structure
# ---------------------------------------------------------------------------


def _batch_children(tasks: Sequence[TaskRecord]) -> dict[str, list[TaskRecord]]:
    """Return every parent id's members, derived from ``batch_parent`` alone."""
    children: dict[str, list[TaskRecord]] = {}
    for task in tasks:
        parent_id = task.batch_parent
        if parent_id is not None:
            children.setdefault(parent_id, []).append(task)
    return children


def _check_batch_structure(
    tasks: Sequence[TaskRecord],
    findings: list[Finding],
) -> None:
    """Refuse every structurally invalid execution batch, one class per defect.

    A parent reference, the child set and the union of the members' objectives
    cannot be decided from one record, so the batch rules run here and not in a
    record model. A record without ``batch_parent`` is not a member and is never
    refused for membership; the one rule that can still name it is the
    ``batch_context`` check. A corpus holding no batch produces no finding of any
    of these classes, so the rules are silent until a batch exists. Every finding
    names the record it refuses and the next action its owner takes.
    """
    index = {task.id: task for task in tasks}
    children = _batch_children(tasks)

    for task in tasks:
        if task.type == BATCH_TYPE and task.batch_parent is not None:
            findings.append(fail(
                CHECK_BATCH_IS_CHILD,
                f"{task.source_path}: a {BATCH_TYPE!r} task must not carry "
                f"'batch_parent' ({task.batch_parent!r}); the owner must remove "
                "the field and keep every batch at the top level",
            ))
        if task.batch_context is not None and task.type != BATCH_TYPE:
            findings.append(fail(
                CHECK_BATCH_CONTEXT_ON_NON_BATCH,
                f"{task.source_path}: 'batch_context' belongs only to a "
                f"{BATCH_TYPE!r} task, and this one declares type {task.type!r}; "
                "the owner must set the type or remove the block",
            ))
        parent_id = task.batch_parent
        if parent_id is None:
            continue
        parent = index.get(parent_id)
        if parent is None:
            findings.append(fail(
                CHECK_BATCH_PARENT_MISSING,
                f"{task.source_path}: batch_parent {parent_id!r} names no task in "
                "either queue; the owner must point it at an existing parent task "
                "or drop the field",
            ))
            continue
        if parent.type != BATCH_TYPE:
            findings.append(fail(
                CHECK_BATCH_PARENT_NOT_BATCH,
                f"{task.source_path}: batch_parent {parent_id!r} is "
                f"{parent.source_path}, whose type is {parent.type!r} rather than "
                f"{BATCH_TYPE!r}; the owner must make the parent a batch or drop "
                "the membership",
            ))
            continue
        if parent.batch_parent is not None:
            findings.append(fail(
                CHECK_BATCH_PARENT_NESTED,
                f"{task.source_path}: batch_parent {parent_id!r} is itself a "
                f"member of batch {parent.batch_parent!r}; nesting is refused, so "
                "the owner must flatten the hierarchy to one parent",
            ))
            continue
        if task.roadmap_milestone != parent.roadmap_milestone:
            findings.append(fail(
                CHECK_BATCH_MILESTONE,
                f"{task.source_path}: roadmap_milestone "
                f"{task.roadmap_milestone!r} differs from that of its batch parent "
                f"{parent_id!r} ({parent.roadmap_milestone!r}); the owner must put "
                "the member on its parent's milestone",
            ))
        declared = parent.objective
        if not task.objective:
            findings.append(fail(
                CHECK_BATCH_CHILD_OBJECTIVE,
                f"{task.source_path}: the member names no objective; the owner "
                f"must name at least one objective that {parent_id!r} declares "
                f"({', '.join(declared) or 'none declared'})",
            ))
            continue
        outside = [ref for ref in task.objective if ref not in declared]
        if outside:
            findings.append(fail(
                CHECK_BATCH_CHILD_OBJECTIVE,
                f"{task.source_path}: objective {', '.join(outside)} is not "
                f"declared by batch parent {parent_id!r} "
                f"({', '.join(declared) or 'none declared'}); the owner must drop "
                "it from the member or add it to the parent",
            ))

    for parent in tasks:
        if parent.type != BATCH_TYPE:
            continue
        members = children.get(parent.id, [])
        if not members:
            findings.append(fail(
                CHECK_BATCH_NO_CHILDREN,
                f"{parent.source_path}: a {BATCH_TYPE!r} task that no record names "
                "in batch_parent is not a batch; the owner must add its members "
                "or drop the type",
            ))
            continue
        if not parent.acceptance_criteria:
            findings.append(fail(
                CHECK_BATCH_NO_ACCEPTANCE,
                f"{parent.source_path}: the batch declares no "
                "'acceptance_criteria'; the owner must state the integrated "
                "acceptance its members are judged on",
            ))
        covered = {ref for member in members for ref in member.objective}
        for reference in parent.objective:
            if reference in covered:
                continue
            findings.append(fail(
                CHECK_BATCH_OBJECTIVE_UNCOVERED,
                f"{parent.source_path}: declared objective {reference!r} is served "
                "by no member; the owner must add a member that serves it or drop "
                "it from the parent",
            ))


# ---------------------------------------------------------------------------
# The corpus
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Corpus:
    """Everything the planning tooling reads, and the findings that survived."""

    registry: Registry | None
    objectives: ObjectiveLedger | None
    tasks: tuple[TaskRecord, ...]
    receipts: ReceiptLedger
    findings: tuple[Finding, ...]

    @property
    def failures(self) -> tuple[Finding, ...]:
        """Return the findings that make the corpus invalid."""
        return tuple(
            finding for finding in self.findings if finding.level == LEVEL_FAIL
        )

    @property
    def objective_ids(self) -> tuple[str, ...]:
        """Return every objective id, in ledger order."""
        if self.objectives is None:
            return ()
        return tuple(objective.id for objective in self.objectives.objectives)

    def objective(self, identifier: str) -> ObjectiveRecord | None:
        """Return the objective with ``identifier``, when the ledger holds it."""
        if self.objectives is None:
            return None
        for objective in self.objectives.objectives:
            if objective.id == identifier:
                return objective
        return None

    def members(self, identifier: str) -> tuple[TaskRecord, ...]:
        """Return the tasks whose ``objective`` names ``identifier``.

        Membership is derived here and stored nowhere, so a task that serves two
        objectives is reported under both without a second list.
        """
        return tuple(task for task in self.tasks if identifier in task.objective)

    def children_of(self, identifier: str) -> tuple[TaskRecord, ...]:
        """Return the tasks whose ``batch_parent`` names ``identifier``.

        Batch membership is the one join into a parent and it is derived here:
        the parent stores no member list, so :meth:`children_of` and the child's
        own ``batch_parent`` can never disagree.
        """
        return tuple(task for task in self.tasks if task.batch_parent == identifier)

    def counts(self) -> dict[str, int]:
        """Return how many findings each ``LEVEL check`` class contributes."""
        counts: dict[str, int] = {}
        for finding in self.findings:
            key = f"{finding.level} {finding.check}"
            counts[key] = counts.get(key, 0) + 1
        return dict(sorted(counts.items()))


def load_corpus(root: Path) -> Corpus:
    """Load every planning record under ``root`` and return it with its findings.

    A record the schema refuses never enters the corpus: its finding names the
    file and the field, and the model is absent instead of coerced. The
    compatibility window is what keeps that a ``WARN`` for a legacy record and a
    ``FAIL`` for a record the new schema owns.
    """
    findings: list[Finding] = []
    registry = _attempt(findings, lambda: load_registry(root, findings))
    ledger = _attempt(findings, lambda: load_objectives(root, findings))
    records = _attempt(findings, lambda: load_tasks(root, findings)) or ()
    receipts = (
        _attempt(findings, lambda: load_receipts(root, findings)) or ReceiptLedger()
    )
    _check_unique_ids(registry, ledger, records, receipts, findings)
    _check_batch_structure(records, findings)
    if ledger is not None:
        _check_finding_ids(ledger, findings)
        _check_successors(ledger, findings)
        _check_stale_evidence(ledger, findings)
    return Corpus(
        registry=registry,
        objectives=ledger,
        tasks=tuple(records),
        receipts=receipts,
        findings=tuple(findings),
    )


def check_corpus(root: Path) -> list[Finding]:
    """Return the findings of one full corpus load."""
    return list(load_corpus(root).findings)
