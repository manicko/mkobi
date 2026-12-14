"""Roadmap registry checks and the generated Now block.

This module is the product behind ``.\\Makefile.ps1 roadmap-check`` and
``.\\Makefile.ps1 roadmap-render``. The milestone registry
``.ai/roadmap.yaml`` is the only machine-readable milestone state in the
repository; task state is read from ``.ai/tasks/{todo,done}`` by the
``roadmap_milestone`` field, so it keeps exactly one home. The prose under
``docs/roadmap/`` links to the registry; it never duplicates it.

``check``
    Verifies that the registry, the task queue and the roadmap documents
    agree, and that ``docs/ROADMAP.md`` carries the Now block the generator
    would write. Prints one line per finding, then a verdict. Exit ``0`` when
    nothing FAILs (warnings are printed and tolerated), exit ``1`` on any FAIL,
    exit ``2`` on a usage or environment error.

``render``
    Rewrites *only* the lines between ``<!-- BEGIN:now -->`` and
    ``<!-- END:now -->`` in ``docs/ROADMAP.md``: one table of
    ``Milestone | Status | Owner | Open tasks | Next action`` for the
    milestones that are ``in-progress``, ``blocked`` or ``planned``, in that
    order. The milestone cell is a link built from the milestone's ``track``
    through the registry's ``tracks:`` mapping.

    ``Next action`` is the shared readiness continuation of
    :mod:`planning_graph`: the first ready task in the deterministic order, or -
    when nothing is ready - the owning blocker, the pending decision or the
    acceptance gate. A current milestone therefore never renders an empty cell
    while it holds work, and check 6 compares exactly what this command writes,
    so the check and the render cannot disagree. Output is deterministic and
    carries no timestamp, so a second run is a no-op. Markers absent means
    refuse to write: the generator never guesses where its region belongs and
    never touches the rest of the document.

    ``render`` also writes the ``roadmap-tree`` region produced by
    :mod:`planning_render` immediately below the Now block, and inserts it when
    that marker pair is absent. The tree is one deterministic block: a summary,
    a global milestone map, one ``Milestone -> Objective -> Task`` hierarchy per
    current milestone, a separate prerequisite-to-dependent dependency graph, a
    legend and the rendering-relevant integrity findings. Every diagram is
    checked by the renderer's structural validator before the write; the verdict
    is "structurally valid, render unverified", never a claimed render.

``objective``
    Plans one objective lifecycle transition against ``.ai/objectives.yaml``:
    ``admit``, ``achieve``, ``defer``, ``reject``, ``supersede``, ``reopen`` and
    ``amend``. It is read-only by default - it prints the exact diff and exits
    ``0`` - and with ``--apply`` it runs the whole request under the writer lock
    of :mod:`planning_write`, recovering a pending journal first and
    regenerating the generated views afterwards through the renderer above. A
    refusal exits ``1`` with its stable code on stdout; a held lock or an
    unreadable checkout exits ``2``.

``migrate``
    Plans, applies or rolls back the live migration of
    :mod:`planning_migrate`. Without ``--apply`` it prints every planned action
    with its reason and writes nothing; with ``--apply`` it writes the corpus as
    one journaled transaction, regenerates the views, measures the check and
    records the tracked migration report; ``--rollback REVISION`` restores the
    pre-migration bytes from the revision the report pins. A rerun plans no
    write and leaves the report byte-identical.

``docs-audit``
    Prints the documentation review state - owner, cadence, last review, next
    due, overdue days, record path, report path and covered scope - and returns
    the gate's exit code. The ``--due`` switch names the invocation a scheduler
    or a maintainer runs. It is read-only: no lock, no journal and no write. It
    exits ``0`` only when the record is present, the report it names exists and
    evidences the recorded date, and the due date has not elapsed; otherwise
    ``1``; ``2`` is a usage error. The shared ``check`` lane reports the same
    facts as ``WARN`` so ``ci-config`` never reddens for unrelated work.

``milestone accept-check``
    Answers whether a milestone may be accepted, and with exactly which evidence,
    through :mod:`planning_acceptance`. It prints one line per blocker - the
    code, the offending item, its owner and the required action - followed by the
    evidence table of one row per ``accepts_when`` item and per mandatory
    objective criterion. It is read-only: no lock, no journal, no write, and it
    never accepts. Exit ``0`` only when every mandatory condition holds, ``1`` on
    any blocker. Documentation drift and the review cadence enter through
    :mod:`planning_docs`, so the gate and the ``check`` lane cannot disagree.

``milestone accept-apply``
    Performs the consequences of an acceptance already decided: it consumes the
    gate above, appends the archive row and the dependency receipts, refuses a
    deletion set that would destroy shared, sole-required or still-referenced
    evidence, deletes exactly the milestone's disposable artifacts and recovers
    an interrupted cleanup from the recorded plan. Without ``--apply`` it prints
    the exact diff and inventory and writes nothing; with it the whole request
    runs under :mod:`planning_write`'s lock and one journaled transaction. It
    never writes a milestone ``status`` and never accepts a milestone itself.

Check vocabulary
----------------

FAIL (exit ``1``)
    1. The registry is missing, unparsable, structurally unusable, or a
       milestone id repeats.
    2. A milestone status is outside
       ``planned|in-progress|blocked|accepted|superseded|archived``.
    3. A ``blocked`` milestone has no ``blocked_by``, or an
       ``accepted``/``archived`` milestone still appears in the Now block.
    4. An open task's ``roadmap_milestone`` is not in the registry.
    5. Two task files under ``.ai/tasks/`` share the same numeric prefix.
    6. The Now block in ``docs/ROADMAP.md`` differs from what ``render``
       produces, or the markers are missing.
    7. A relative link inside ``docs/ROADMAP.md`` or ``docs/roadmap/**/*.md``
       does not resolve to an existing file or anchor.
    8. A roadmap document under ``docs/roadmap/`` is linked from neither
       ``docs/ROADMAP.md`` nor another roadmap file.
    9. A milestone's ``track`` has no entry in the registry's ``tracks:``
       mapping, or the document that entry names does not exist.
    10. A relative link inside a Markdown file under ``.agents/skills/`` does
        not resolve to an existing file or anchor. Skill references are part of
        the product: a rule moved between skills must not leave a dangling link
        behind it.
    11. The generated ``roadmap-tree`` region in ``docs/ROADMAP.md`` is absent,
        stale against the current corpus, or contains a Mermaid diagram the
        renderer's structural validator rejects.
    12. ``docs-link``: a relative link or heading anchor in any other ``*.md``
        under ``docs/`` does not resolve. The seven genuinely broken anchors are
        a declared baseline that reports as ``WARN`` until task ``394`` corrects
        the text; anything else is a ``FAIL`` here.
    13. ``frontmatter``: a domain document lacks ``id``, ``domain``, ``tags`` or
        ``related``, a document id repeats, or a ``related`` entry resolves to
        neither an id nor a path. The two root entry points
        (``docs/README.md``, ``docs/SPEC.md``) are the documented exemption; the
        eight live dangling entries are the declared baseline owned by ``394``.
    14. ``docs-inventory-shape`` / ``docs-review-shape``: the inventory or
        review record exists but violates its published schema.
    15. ``mermaid-structure``: a fenced Mermaid diagram under ``docs/`` is
        outside the subset the renderer emits. A pass is "structurally valid,
        render unverified", never a claimed render.
    16. ``generated-parity``: the delegated ``config-check --offline`` lane
        reports drift in a generated artifact it owns.
    17. The record-schema classes of :mod:`planning_state`: a duplicate key, a
        multi-document record, an unknown version, a duplicate id, a retired-id
        reuse, an objective-shape violation or a malformed receipts block.

WARN (printed, exit stays ``0``)
    1. A milestone's ``review_by`` is in the past (or is not a date).
    2. A file in ``.ai/tasks/done/`` does not carry ``status: done``. Task 395
       classified the class from git evidence; a record it could not prove stays
       here, owned by ``maintainer``, until the class is empty and is promoted.
    3. A file in ``.ai/tmp/`` is older than 14 days and its name is not
       referenced by any tracked file.
    4. ``dependency``: a prerequisite is dangling, self-referential, cyclic,
       ambiguous between legacy forms, cancelled or superseded without a
       successor, or a retired id without an archive receipt. The finding names
       the task, the offending reference, the reason and the owner.
    5. ``priority``: a task declares a priority outside the closed table
       ``critical|major|high|medium|normal``.
    6. ``continuity``: an active objective has no resolvable continuation, a
       planned stage whose trigger is met is still a placeholder, or a
       continuation or deferral is overdue.
    7. ``milestone-continuation``: a current milestone has no next action that
       is a task, a blocker, a decision or an acceptance gate.
    8. ``closure-state``: a terminal record in ``done/`` whose closure block is
       incomplete, or a research or audit record without a recorded verdict.
       After task 395 every remaining finding is a record the migration could not
       prove; it stays visible, owned by ``maintainer``.
    9. ``docs-link``: a broken anchor on the declared
       :data:`planning_docs.KNOWN_BROKEN_ANCHORS` baseline, with owner ``394``.
    10. ``frontmatter``: a dangling ``related`` entry on the declared
        :data:`planning_docs.KNOWN_FRONTMATTER_GAPS` baseline, owner ``394``.
    11. ``docs-inventory``: a document the inventory does not classify, or an
        inventory source that does not exist, with owner ``394``.
    12. ``docs-review``: a missing review record, a missing report, an elapsed
        due date or a date the report does not evidence; the finding names the
        reviewer, the next due date and the ``docs-audit --due`` command. This
        class is never promoted in ``check``.
    13. The loader's declared legacy record tolerances (an absent ``type`` or
        ``priority``, a status outside the vocabulary), owner ``maintainer``:
        after task 395 these are records the migration deliberately did not
        rewrite.

    Classes 4-7 come from :mod:`planning_graph`, the one readiness and
    integrity implementation this module consumes. Classes 9-13 and the FAIL
    classes 12-17 come from :mod:`planning_docs`, the one documentation reader.
    Under the milestone's temporary compatibility policy each enters as
    ``WARN`` with an enumerable finding set and a named promotion owner; task 395
    cleared and promoted the classes it could prove, and every finding it left
    names the owner who removes it. None is hidden, and none reddens the build
    for a defect the milestone has already scheduled.

Interpretation notes (deliberate, because the contract is silent):

* the registry path is fixed: only ``.ai/roadmap.yaml`` is read. When that file
  is absent while ``docs/roadmap/roadmap.yaml`` is present, the checkout points
  at a retired location, and the message names it;
* a "roadmap document" is a ``*.md`` file under ``docs/roadmap/``. Check 8 is
  about unreachable documents, so a data file beside them is not an orphan;
  checks 1-5 already own the registry's integrity;
* the milestone link is written relative to the document that holds the table,
  ``docs/ROADMAP.md``: the registry stores ``docs/roadmap/r-01-….md``, and the
  cell carries ``roadmap/r-01-….md#<id>``. The root-relative form the registry
  uses would resolve to ``docs/docs/roadmap/…`` from inside ``docs/`` and break
  check 7, so the document-relative form is the one emitted;
* an "open" task is unfinished work: it sits in the ``todo`` queue and its
  declared status is not terminal (``done``, ``accepted``, ``superseded``,
  ``archived``, ``cancelled``). A file under ``done/`` is finished by location;
  a status there that disagrees is warn 2, never a second open task;
* the Now block *counts* the ``todo`` queue only, because the registry's
  write-authority comment names ``.ai/tasks/todo/*.yaml`` as the source of
  ``roadmap_milestone``. Check 4 watches the same open set, so a task in any
  other directory is a member only once it reaches ``todo/``;
* every task directory that exists on disk under ``.ai/tasks/`` is scanned, not
  a fixed list: a stale or reintroduced queue still collides loudly on a
  duplicate prefix instead of being silently ignored. ``templates/`` (the
  schema) and ``validation/`` (consolidated reports) are not task queues and
  are skipped;
* a task file without ``roadmap_milestone`` makes no membership claim, so it
  is not a FAIL; an unparsable task file is reported on stderr as a diagnostic
  and only its filename-derived prefix still participates in check 5;
* links are read as Markdown ``[label](target)``; fenced blocks, inline code,
  URL schemes and root-absolute targets are not relative links. Reference-style
  links and raw HTML anchors are out of scope;
* the skill-link check reuses that reader over every ``*.md`` file under
  ``.agents/skills/`` (``SKILL.md`` and the ``references/`` files), resolving
  each target from the file's own directory and validating anchors with the
  same slug rule. It is a separate FAIL class from the roadmap-document link
  check so a broken skill reference is never confused with a broken roadmap
  link;
* anchors are compared with GitHub's heading algorithm: lower-case, drop
  punctuation except ``-`` and ``_``, one hyphen per space, and a repeated
  heading numbered ``-1``, ``-2`` … in document order. ``_`` survives, which is
  what makes ``#4-idx_aggregated_data_dims_gin`` resolve. The reader lives in
  :mod:`planning_docs` and is shared by the roadmap links, the skill links and
  the docs-wide class, so the three cannot disagree;
* the docs-wide class reads every other ``*.md`` under ``docs/`` - the roadmap
  documents above are excluded because checks 7 and 10 already own them - and
  the frontmatter, inventory, review, generated-structure and record classes
  come from :mod:`planning_docs`; the numeric prefix is the leading digits of
  the filename, and a duplicate is a duplicate regardless of which task
  directory holds it.
"""

from __future__ import annotations

import argparse
import logging
import re
import subprocess
import sys
import time
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

import planning_acceptance
import planning_docs
import planning_graph
import planning_lifecycle
import planning_migrate
import planning_render
import planning_retention
import planning_state
import planning_write
import yaml

logger = logging.getLogger(__name__)

# Exit codes are part of the public contract.
EXIT_OK = 0
EXIT_FAIL = 1
EXIT_USAGE = 2

LEVEL_FAIL = "FAIL"
LEVEL_WARN = "WARN"

# The single accepted registry path, relative to the repository root. The
# retired ``docs/roadmap/roadmap.yaml`` is never read; its presence only
# explains a miss.
REGISTRY_PATH = Path(".ai/roadmap.yaml")
STALE_REGISTRY_PATH = Path("docs/roadmap/roadmap.yaml")
ROADMAP_DOC = Path("docs/ROADMAP.md")
ROADMAP_DIR = Path("docs/roadmap")
# Skill documents are product: their relative links are checked too, because a
# rule moved between skills must not leave a dangling target behind it. The set
# is discovered recursively, so ``SKILL.md`` and every ``references/`` file are
# covered without listing them.
SKILLS_DIR = Path(".agents/skills")
# Task files live in the immediate subdirectories of ``.ai/tasks/``. That set is
# discovered on disk rather than listed here, so a stale or reintroduced queue is
# still scanned and a duplicate prefix in it still FAILs instead of being
# silently ignored. ``templates/`` holds the schema and ``validation/`` the
# consolidated reports; neither is a task queue.
TASKS_ROOT = Path(".ai/tasks")
NON_TASK_DIRECTORIES = frozenset({"templates", "validation"})
DONE_DIRECTORY = Path(".ai/tasks/done")
TMP_DIRECTORY = Path(".ai/tmp")

BEGIN_MARKER = "<!-- BEGIN:now -->"
END_MARKER = "<!-- END:now -->"
# The second generated region: the living milestone tree. It lives immediately
# below the Now block and is owned by :mod:`planning_render`.
TREE_BEGIN_MARKER = planning_render.BEGIN_MARKER
TREE_END_MARKER = planning_render.END_MARKER
# Must equal the line the document carries, byte for byte: a cosmetic difference
# between generator and document would be a permanent staleness FAIL.
GENERATED_COMMENT = (
    "<!-- Generated by `.ai/tools/roadmap.py render` from "
    "`.ai/roadmap.yaml` and open tasks. "
    "Do not edit inside the markers. -->"
)

MILESTONE_STATUSES = (
    "planned",
    "in-progress",
    "blocked",
    "accepted",
    "superseded",
    "archived",
)
# The Now block lists current work only, in this order.
NOW_STATUS_ORDER = ("in-progress", "blocked", "planned")
HISTORICAL_STATUSES = frozenset({"accepted", "superseded", "archived"})
TERMINAL_TASK_STATUSES = frozenset({
    "done",
    "accepted",
    "superseded",
    "archived",
    "cancelled",
})
#: The closure-state class and its promotion owner while legacy closures stand.
CHECK_CLOSURE_STATE = "closure-state"
#: The done-queue contradiction class. Task 395 proved every record it could
#: prove, so the class holds no finding and is a blocking invariant from the
#: cutover commit; the closure-state class stays ``WARN`` for the records the
#: migration could not prove, and each names the maintainer who owns them.
CHECK_DONE_STATUS = "done-status"
DONE_STATUS_LEVEL = LEVEL_WARN
CLOSURE_STATE_LEVEL = LEVEL_WARN
CLOSURE_PROMOTION_OWNER = "maintainer"
RESEARCH_TASK_TYPES = frozenset({"research", "audit"})
# The queues that hold unfinished work. ``done`` is finished by location, and
# ``plan/`` is no longer a queue: open work is ``todo/`` only.
OPEN_QUEUES = frozenset({"todo"})
# The membership source named by the registry's write-authority comment: task
# membership is read from ``.ai/tasks/todo/*.yaml`` by ``roadmap_milestone``.
MEMBERSHIP_QUEUES = frozenset({"todo"})
TASK_SUFFIXES = frozenset({".yaml", ".yml", ".md"})
TMP_RETENTION_DAYS = 14
EMPTY_CELL = "-"
TABLE_HEADER = ("Milestone", "Status", "Owner", "Open tasks", "Next action")

_TASK_NUMBER = re.compile(r"^(\d+)")
_ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_SIMPLE_FIELD = re.compile(r"^(?P<key>[a-z_]+):[ \t]*(?P<value>.*)$")
# A Now table row starts with its milestone cell: a linked id when the
# milestone has a track, otherwise the bare id. Only that cell identifies the
# row; prose in the later cells never makes a milestone a Now row.
_NOW_ROW = re.compile(
    r"^\|\s*(?:\[(?P<linked>[^\]|]+)\]\([^)]*\)|(?P<bare>[^|]+?))\s*\|"
)

# Reading a repository file can fail on permissions and on non-UTF-8 content;
# both are reported where they happen, never raised into the verdict.
READ_ERRORS = (OSError, UnicodeDecodeError)


class RoadmapError(Exception):
    """The registry or the checkout cannot be read at all."""


class RegistryError(RoadmapError):
    """The registry is missing, unparsable or structurally unusable."""


@dataclass(frozen=True)
class Finding:
    """One check result, printed as ``[LEVEL] check: detail``."""

    level: str
    check: str
    detail: str


@dataclass(frozen=True)
class Milestone:
    """One registry entry, read by field."""

    identifier: str
    track: str
    title: str
    status: str
    owner: str
    blocked_by: str
    review_by: date | None
    review_by_text: str
    order: int


@dataclass(frozen=True)
class Registry:
    """The parsed registry: milestone entries and the track-to-document mapping."""

    milestones: tuple[Milestone, ...]
    tracks: Mapping[str, str]


@dataclass(frozen=True)
class TaskFile:
    """One task file, read by field; the prefix comes from the filename."""

    path: str
    queue: str
    prefix: str
    number: int | None
    identifier: str
    title: str
    status: str
    milestone: str

    @property
    def is_open(self) -> bool:
        """Return whether the task is still in flight.

        A file under ``done/`` is finished work whatever its status field says;
        contradicting that field is warn 2, not a second open task. Open work
        therefore lives in the ``todo`` queue and is not terminal.
        """
        if self.queue not in OPEN_QUEUES:
            return False
        return self.status.strip().lower() not in TERMINAL_TASK_STATUSES

    @property
    def label(self) -> str:
        """Return the stable display label: declared id, else filename prefix."""
        return self.identifier or self.prefix or self.path


@dataclass(frozen=True)
class Region:
    """Half-open line range of a marker-delimited region."""

    start: int
    stop: int


# ---------------------------------------------------------------------------
# Repository and document seams
# ---------------------------------------------------------------------------


def find_repo_root(start: Path) -> Path:
    """Return the checkout that holds ``start``, walking up to ``.git``.

    A linked worktree keeps ``.git`` as a file, so existence is enough; the
    path is never hardcoded and the tool therefore behaves identically from a
    primary checkout and from a worktree.
    """
    for candidate in (start, *start.parents):
        if (candidate / ".git").exists():
            return candidate
    raise RoadmapError(f"no .git entry above {start}")


def read_document(path: Path) -> tuple[list[str], str, bool]:
    """Return ``(lines, newline, trailing_newline)`` for a Markdown document.

    Line endings are remembered so a rewrite changes the generated region and
    nothing else, not even the file's byte-level line-ending convention.
    """
    raw = path.read_bytes().decode("utf-8")
    newline = "\r\n" if "\r\n" in raw else "\n"
    lines = raw.replace("\r\n", "\n").split("\n")
    trailing_newline = False
    if lines and lines[-1] == "":
        lines.pop()
        trailing_newline = True
    return lines, newline, trailing_newline


def write_document(
    path: Path, lines: Sequence[str], newline: str, trailing: bool
) -> None:
    """Write ``lines`` back with the document's own line ending."""
    text = newline.join(lines)
    if trailing or not text:
        text += newline
    path.write_bytes(text.encode("utf-8"))


def marker_region(lines: Sequence[str]) -> Region | None:
    """Return the Now block range, or ``None`` when the markers are absent."""
    return region_between(lines, BEGIN_MARKER, END_MARKER)


def region_between(
    lines: Sequence[str],
    begin: str,
    end: str,
) -> Region | None:
    """Return the range a marker pair delimits, or ``None`` when it is absent.

    The lookup is exact and non-guessing: exactly one ``begin`` line followed by
    exactly one ``end`` line forms the region. A repeated marker or an ``end``
    that appears before its ``begin`` is not a region, so a caller can refuse to
    write instead of cutting the document at the wrong line.
    """
    starts = [
        index
        for index, line in enumerate(lines)
        if line.strip() == begin
    ]
    ends = [
        index
        for index, line in enumerate(lines)
        if line.strip() == end
    ]
    if len(starts) != 1 or len(ends) != 1 or ends[0] < starts[0]:
        return None
    return Region(start=starts[0], stop=ends[0] + 1)


# ---------------------------------------------------------------------------
# Registry
# ---------------------------------------------------------------------------


def _text(entry: Mapping[str, Any], key: str) -> str:
    """Return one registry field as stripped text."""
    value = entry.get(key)
    return "" if value is None else str(value).strip()


def _review_date(entry: Mapping[str, Any]) -> tuple[date | None, str]:
    """Return the parsed ``review_by`` date and its raw text."""
    raw = entry.get("review_by")
    if isinstance(raw, date):
        return raw, raw.isoformat()
    text = _text(entry, "review_by")
    if _ISO_DATE.match(text):
        try:
            return date.fromisoformat(text), text
        except ValueError:
            return None, text
    return None, text


def registry_missing_message(root: Path) -> str:
    """Return the miss message, naming a retired location when one is detected."""
    message = f"{REGISTRY_PATH.as_posix()} is missing"
    if (root / STALE_REGISTRY_PATH).is_file():
        message += (
            f"; {STALE_REGISTRY_PATH.as_posix()} exists instead, which is a retired "
            "location. The registry lives only at "
            f"{REGISTRY_PATH.as_posix()}."
        )
    return message


def _tracks(document: Mapping[str, Any]) -> dict[str, str]:
    """Return the ``tracks:`` mapping, tolerating its absence but not its shape."""
    raw = document.get("tracks")
    if raw is None:
        return {}
    if not isinstance(raw, Mapping):
        raise RegistryError(f"{REGISTRY_PATH.as_posix()} has a non-mapping 'tracks'")
    return {str(key).strip(): str(value).strip() for key, value in raw.items()}


def load_registry(root: Path) -> Registry:
    """Return the parsed registry, or raise :class:`RegistryError`."""
    path = root / REGISTRY_PATH
    if not path.is_file():
        raise RegistryError(registry_missing_message(root))
    try:
        document = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        raise RegistryError(
            f"{REGISTRY_PATH.as_posix()} is not a readable YAML mapping: {exc}"
        ) from exc
    if not isinstance(document, Mapping):
        raise RegistryError(f"{REGISTRY_PATH.as_posix()} must be a mapping")
    entries = document.get("milestones")
    if not isinstance(entries, list):
        raise RegistryError(f"{REGISTRY_PATH.as_posix()} has no 'milestones' list")
    tracks = _tracks(document)

    milestones: list[Milestone] = []
    for order, entry in enumerate(entries):
        if not isinstance(entry, Mapping):
            raise RegistryError(f"milestone entry #{order + 1} is not a mapping")
        identifier = _text(entry, "id")
        if not identifier:
            raise RegistryError(f"milestone entry #{order + 1} has no 'id'")
        review_by, review_text = _review_date(entry)
        milestones.append(
            Milestone(
                identifier=identifier,
                track=_text(entry, "track"),
                title=_text(entry, "title"),
                status=_text(entry, "status"),
                owner=_text(entry, "owner"),
                blocked_by=_text(entry, "blocked_by"),
                review_by=review_by,
                review_by_text=review_text,
                order=order,
            )
        )
    return Registry(milestones=tuple(milestones), tracks=tracks)


# ---------------------------------------------------------------------------
# Tasks
# ---------------------------------------------------------------------------


def task_prefix(name: str) -> tuple[str, int | None]:
    """Return the filename's numeric prefix as written, and as an integer."""
    match = _TASK_NUMBER.match(name)
    if match is None:
        return "", None
    return match.group(1), int(match.group(1))


def _unquote(value: str) -> str:
    """Return ``value`` without one surrounding pair of quotes."""
    text = value.strip()
    if len(text) >= 2 and text[0] == text[-1] and text[0] in "\"'":
        return text[1:-1].strip()
    return text


def _line_fields(text: str) -> dict[str, str]:
    """Return the scalar ``key: value`` fields of a task file, first wins."""
    fields: dict[str, str] = {}
    for line in text.splitlines():
        match = _SIMPLE_FIELD.match(line)
        if match and match.group("key") not in fields:
            fields[match.group("key")] = _unquote(match.group("value"))
    return fields


def read_task_fields(path: Path) -> dict[str, str]:
    """Return the task's scalar fields, read by name and never by position.

    A task file may be YAML or Markdown. One whose YAML does not load is still
    read line by line, so a status or title is reported as declared; the parse
    failure itself is a diagnostic on stderr, not a finding class.
    """
    try:
        text = path.read_text(encoding="utf-8")
    except READ_ERRORS as exc:
        logger.warning("cannot read %s: %s", path, exc)
        return {}
    if path.suffix in {".yaml", ".yml"}:
        try:
            document = yaml.safe_load(text)
        except yaml.YAMLError as exc:
            logger.warning(
                "cannot parse %s as YAML (%s); reading its scalar lines instead",
                path,
                str(exc).splitlines()[0],
            )
            return _line_fields(text)
        if not isinstance(document, Mapping):
            logger.warning("cannot parse %s as a YAML mapping", path)
            return _line_fields(text)
        return {
            str(key): "" if value is None else str(value).strip()
            for key, value in document.items()
            if not isinstance(value, (list, Mapping))
        }
    return _line_fields(text)


def task_directories(root: Path) -> list[Path]:
    """Return the task directories that exist on disk under ``.ai/tasks/``.

    The queue set is discovered, not listed: a stale or reintroduced directory
    is still scanned, so a duplicate prefix inside it is a FAIL rather than a
    silent omission. Directories that hold the schema or reports are skipped.
    """
    base = root / TASKS_ROOT
    if not base.is_dir():
        return []
    return sorted(
        path
        for path in base.iterdir()
        if path.is_dir() and path.name not in NON_TASK_DIRECTORIES
    )


def load_tasks(
    root: Path,
    records: Sequence[planning_state.TaskRecord] | None = None,
) -> list[TaskFile]:
    """Return every task file in every task directory under ``.ai/tasks/``.

    The values are converged on the canonical record model in
    :mod:`planning_state` when a record loads, so a status, title, id or
    milestone is read once by the shared loader rather than parsed a second
    time. Membership and the numeric prefix stay this module's own surface: a
    file the schema refuses is still read line by line and still participates in
    check 4 and check 5, because a broken record must not disappear from the
    queue it sits in.
    """
    if records is None:
        records = planning_state.load_tasks(root, [])
    known = {record.source_path: record for record in records}
    tasks: list[TaskFile] = []
    for directory in task_directories(root):
        for path in sorted(
            candidate
            for candidate in directory.iterdir()
            if candidate.is_file() and candidate.suffix in TASK_SUFFIXES
        ):
            relative = path.relative_to(root).as_posix()
            prefix, number = task_prefix(path.name)
            record = known.get(relative)
            if record is not None:
                identifier = record.id
                title = record.title
                status = record.status
                milestone = record.roadmap_milestone or ""
            else:
                fields = read_task_fields(path)
                identifier = fields.get("id", "")
                title = fields.get("title", "")
                status = fields.get("status", "")
                milestone = fields.get("roadmap_milestone", "")
            tasks.append(
                TaskFile(
                    path=relative,
                    queue=directory.name,
                    prefix=prefix,
                    number=number,
                    identifier=identifier,
                    title=title,
                    status=status,
                    milestone=milestone,
                )
            )
    return tasks


# ---------------------------------------------------------------------------
# Rendering
# ---------------------------------------------------------------------------


def _cell(value: str) -> str:
    """Return one Markdown table cell: single-line, pipe-escaped, never empty."""
    text = " ".join(str(value).split())
    if not text:
        return EMPTY_CELL
    return text.replace("|", "\\|")


def table_row(values: Sequence[str]) -> str:
    """Return one Markdown table row."""
    return "| " + " | ".join(_cell(value) for value in values) + " |"


def link_href(target: str) -> str:
    """Return a registry document path expressed from ``docs/ROADMAP.md``.

    The registry stores repository-root-relative paths, but the table lives in
    ``docs/``, so ``docs/roadmap/r-01-….md`` must be emitted as
    ``roadmap/r-01-….md``; the root-relative form would resolve to
    ``docs/docs/roadmap/…`` and break the link check.
    """
    document_dir = ROADMAP_DOC.parent.as_posix()
    if target.startswith(f"{document_dir}/"):
        return target[len(document_dir) + 1 :]
    return target


def milestone_cell(milestone: Milestone, tracks: Mapping[str, str]) -> str:
    """Return the milestone cell: a track link when mapped, else the bare id."""
    target = tracks.get(milestone.track)
    if not milestone.track or not target:
        return milestone.identifier
    anchor = slugify(milestone.identifier)
    return f"[{milestone.identifier}]({link_href(target)}#{anchor})"


def open_tasks_by_milestone(tasks: Iterable[TaskFile]) -> dict[str, list[TaskFile]]:
    """Group the tasks that count as a milestone's open membership.

    Membership is the ``todo`` queue, exactly what the registry's
    write-authority comment names as the source of ``roadmap_milestone``.
    """
    grouped: dict[str, list[TaskFile]] = {}
    for task in tasks:
        if task.is_open and task.milestone and task.queue in MEMBERSHIP_QUEUES:
            grouped.setdefault(task.milestone, []).append(task)
    return grouped


def next_action(graph: planning_graph.TaskGraph, milestone_id: str) -> str:
    """Return the milestone's next action from the shared readiness engine.

    This is a delegation, not a second rule: the ordering, the readiness answer
    and the no-ready fallback all live in :mod:`planning_graph`, so the check,
    the render and dispatch selection cannot disagree.
    """
    return planning_graph.milestone_continuation(graph, milestone_id).text


def milestone_next_action(
    milestone: Milestone,
    graph: planning_graph.TaskGraph,
) -> str:
    """Return what the milestone waits for next."""
    return next_action(graph, milestone.identifier)


def render_region(
    registry: Registry,
    tasks: Iterable[TaskFile],
    graph: planning_graph.TaskGraph,
) -> list[str]:
    """Return the Now block lines, markers included, in deterministic order."""
    grouped = open_tasks_by_milestone(tasks)
    lines = [
        BEGIN_MARKER,
        GENERATED_COMMENT,
        "",
        table_row(TABLE_HEADER),
        table_row(tuple("---" for _ in TABLE_HEADER)),
    ]
    for status in NOW_STATUS_ORDER:
        for milestone in registry.milestones:
            if milestone.status != status:
                continue
            claimed = grouped.get(milestone.identifier, ())
            lines.append(
                table_row((
                    milestone_cell(milestone, registry.tracks),
                    milestone.status,
                    milestone.owner,
                    str(len(claimed)),
                    milestone_next_action(milestone, graph),
                ))
            )
    lines.append(END_MARKER)
    return lines


# ---------------------------------------------------------------------------
# Link reading
# ---------------------------------------------------------------------------
#
# The reader, the resolver and the GitHub anchor rule live in
# :mod:`planning_docs`, the one implementation this module and the docs-wide
# class share. Keeping the rule in one place is what stops the roadmap links,
# the skill links and the ``docs/**`` gate from disagreeing about an anchor.


def link_targets(text: str) -> list[str]:
    """Return the Markdown link targets of a document, in source order."""
    return planning_docs.link_targets(text)


def slugify(heading: str) -> str:
    """Return the GitHub-style anchor slug of a heading."""
    return planning_docs.slugify(heading)


def heading_slugs(text: str) -> set[str]:
    """Return the anchor slugs a document defines by its headings."""
    return set(planning_docs.heading_slugs(text))


def relative_target(source: Path, target: str) -> tuple[Path, str] | None:
    """Return ``(path, anchor)`` for a relative link, or ``None`` to skip it."""
    return planning_docs.relative_target(source, target)


def roadmap_documents(root: Path) -> list[Path]:
    """Return the documents that carry roadmap links: the hub, then the tree."""
    documents: list[Path] = []
    hub = root / ROADMAP_DOC
    if hub.is_file():
        documents.append(hub)
    directory = root / ROADMAP_DIR
    if directory.is_dir():
        documents.extend(
            sorted(path for path in directory.rglob("*.md") if path.is_file())
        )
    return documents


def skill_documents(root: Path) -> list[Path]:
    """Return every Markdown file under ``.agents/skills/``, in stable order."""
    directory = root / SKILLS_DIR
    if not directory.is_dir():
        return []
    return sorted(path for path in directory.rglob("*.md") if path.is_file())


def linked_paths(source: Path) -> set[Path]:
    """Return the resolved local paths a document links to."""
    try:
        text = source.read_text(encoding="utf-8")
    except READ_ERRORS as exc:
        logger.warning("cannot read %s: %s", source, exc)
        return set()
    resolved: set[Path] = set()
    for target in link_targets(text):
        pair = relative_target(source, target)
        if pair is not None:
            resolved.add(pair[0])
    return resolved


# ---------------------------------------------------------------------------
# Checks
# ---------------------------------------------------------------------------


def _check_registry(root: Path, findings: list[Finding]) -> Registry:
    """Check 1: the registry exists, parses and has unique milestone ids."""
    try:
        registry = load_registry(root)
    except RegistryError as exc:
        findings.append(Finding(LEVEL_FAIL, "registry", str(exc)))
        return Registry(milestones=(), tracks={})
    seen: dict[str, int] = {}
    for milestone in registry.milestones:
        seen[milestone.identifier] = seen.get(milestone.identifier, 0) + 1
    for identifier, count in seen.items():
        if count > 1:
            findings.append(
                Finding(
                    LEVEL_FAIL,
                    "registry",
                    f"milestone id {identifier!r} appears {count} times",
                )
            )
    return registry


def _check_tracks(root: Path, registry: Registry, findings: list[Finding]) -> None:
    """Check 9: every milestone resolves to an existing track document."""
    for milestone in registry.milestones:
        if not milestone.track:
            findings.append(
                Finding(
                    LEVEL_FAIL,
                    "track",
                    f"{milestone.identifier} declares no track",
                )
            )
            continue
        target = registry.tracks.get(milestone.track)
        if not target:
            findings.append(
                Finding(
                    LEVEL_FAIL,
                    "track",
                    f"{milestone.identifier} has track {milestone.track!r}, "
                    "which has no entry in the registry's tracks mapping",
                )
            )
            continue
        if not (root / target).is_file():
            findings.append(
                Finding(
                    LEVEL_FAIL,
                    "track",
                    f"track {milestone.track!r} maps to {target}, "
                    f"which does not exist (needed by {milestone.identifier})",
                )
            )


def _check_statuses(milestones: Sequence[Milestone], findings: list[Finding]) -> None:
    """Check 2: every status belongs to the closed vocabulary."""
    for milestone in milestones:
        if milestone.status not in MILESTONE_STATUSES:
            shown = milestone.status or "<missing>"
            findings.append(
                Finding(
                    LEVEL_FAIL,
                    "status",
                    f"{milestone.identifier} has status {shown!r}, "
                    f"expected one of {', '.join(MILESTONE_STATUSES)}",
                )
            )


def _now_row_identifier(line: str) -> str | None:
    """Return the milestone id a Now table row names in its first cell."""
    match = _NOW_ROW.match(line.strip())
    if match is None:
        return None
    linked = match.group("linked")
    if linked is not None:
        return linked.strip()
    bare = match.group("bare").strip()
    if bare == TABLE_HEADER[0] or set(bare) == {"-"}:
        return None
    return bare


def _check_milestone_consistency(
    root: Path,
    milestones: Sequence[Milestone],
    findings: list[Finding],
) -> None:
    """Check 3: blocked milestones are explained; history stays out of the Now block."""
    for milestone in milestones:
        if milestone.status == "blocked" and not milestone.blocked_by:
            findings.append(
                Finding(
                    LEVEL_FAIL,
                    "blocked-by",
                    f"{milestone.identifier} is blocked but has no blocked_by",
                )
            )
    historical = [m for m in milestones if m.status in HISTORICAL_STATUSES]
    if not historical:
        return
    doc = root / ROADMAP_DOC
    if not doc.is_file():
        return
    lines, _newline, _trailing = read_document(doc)
    region = marker_region(lines)
    if region is None:
        return
    rows = {
        identifier
        for line in lines[region.start : region.stop]
        if (identifier := _now_row_identifier(line)) is not None
    }
    for milestone in historical:
        if milestone.identifier in rows:
            findings.append(
                Finding(
                    LEVEL_FAIL,
                    "now-block-history",
                    f"{milestone.identifier} is {milestone.status} "
                    "and must not appear in the Now block",
                )
            )


def _check_task_milestones(
    tasks: Sequence[TaskFile],
    registry: Registry,
    findings: list[Finding],
) -> None:
    """Check 4: an open task's declared milestone exists in the registry."""
    known = {milestone.identifier for milestone in registry.milestones}
    for task in tasks:
        if not task.is_open or not task.milestone:
            continue
        if task.milestone not in known:
            findings.append(
                Finding(
                    LEVEL_FAIL,
                    "task-milestone",
                    f"{task.path} claims unknown milestone {task.milestone!r}",
                )
            )


def _check_task_prefixes(tasks: Sequence[TaskFile], findings: list[Finding]) -> None:
    """Check 5: one numeric prefix, one task, across every task directory."""
    grouped: dict[int, list[TaskFile]] = {}
    for task in tasks:
        if task.number is not None:
            grouped.setdefault(task.number, []).append(task)
    for number in sorted(grouped):
        claims = grouped[number]
        if len(claims) > 1:
            paths = ", ".join(
                task.path for task in sorted(claims, key=lambda t: t.path)
            )
            findings.append(
                Finding(
                    LEVEL_FAIL,
                    "task-prefix",
                    f"prefix {number:03d} is claimed by {len(claims)} files: {paths}",
                )
            )


def _check_tree_block(
    root: Path,
    corpus: planning_state.Corpus,
    graph: planning_graph.TaskGraph,
    findings: list[Finding],
) -> None:
    """Check 11: the generated milestone tree is present, current and valid.

    The region is compared byte for byte with what ``render`` writes, and every
    Mermaid diagram inside it is run through the renderer's structural validator.
    A structure pass is "structurally valid, render unverified"; it is never
    reported as a render.
    """
    doc = root / ROADMAP_DOC
    if not doc.is_file():
        return  # the Now block check already reports the missing document
    lines, _newline, _trailing = read_document(doc)
    region = region_between(lines, TREE_BEGIN_MARKER, TREE_END_MARKER)
    if region is None:
        findings.append(
            Finding(
                LEVEL_FAIL,
                "roadmap-tree",
                f"{ROADMAP_DOC.as_posix()} has no {TREE_BEGIN_MARKER} / "
                f"{TREE_END_MARKER} region; run `roadmap render`",
            )
        )
        return
    actual = [line.rstrip() for line in lines[region.start : region.stop]]
    try:
        expected = planning_render.render_regions(corpus, graph)
    except planning_render.RenderError as exc:
        findings.append(Finding(LEVEL_FAIL, "roadmap-tree", str(exc)))
    else:
        difference = _first_difference(actual, expected)
        if difference is not None:
            found_line, wanted_line = difference
            findings.append(
                Finding(
                    LEVEL_FAIL,
                    "roadmap-tree",
                    "the milestone tree region is stale; run `roadmap render`. "
                    f"First difference in {ROADMAP_DOC.as_posix()}: found "
                    f"{found_line!r}, expected {wanted_line!r}",
                )
            )
    for diagram in planning_render.mermaid_diagrams(actual):
        for structural in planning_render.validate_mermaid_structure(diagram):
            findings.append(
                Finding(
                    LEVEL_FAIL,
                    planning_render.CHECK_MERMAID,
                    f"{ROADMAP_DOC.as_posix()} {TREE_BEGIN_MARKER}: "
                    f"{structural.detail}",
                )
            )


def _first_difference(
    actual: Sequence[str],
    expected: Sequence[str],
) -> tuple[str, str] | None:
    """Return the first differing line pair, or ``None`` when equal."""
    for found, wanted in zip(actual, expected, strict=False):
        if found != wanted:
            return found, wanted
    if len(actual) == len(expected):
        return None
    found = actual[len(expected)] if len(actual) > len(expected) else "<end of block>"
    wanted = expected[len(actual)] if len(expected) > len(actual) else "<end of block>"
    return found, wanted


def _check_now_block(
    root: Path,
    registry: Registry,
    tasks: Iterable[TaskFile],
    graph: planning_graph.TaskGraph,
    findings: list[Finding],
) -> None:
    """Check 6: the Now block is present and matches what ``render`` produces."""
    doc = root / ROADMAP_DOC
    if not doc.is_file():
        findings.append(
            Finding(
                LEVEL_FAIL,
                "now-block",
                f"{ROADMAP_DOC.as_posix()} is missing, so the "
                f"{BEGIN_MARKER} / {END_MARKER} markers are absent; "
                "create the document and run `roadmap render`",
            )
        )
        return
    lines, _newline, _trailing = read_document(doc)
    region = marker_region(lines)
    if region is None:
        findings.append(
            Finding(
                LEVEL_FAIL,
                "now-block",
                f"{ROADMAP_DOC.as_posix()} has no {BEGIN_MARKER} / {END_MARKER} region",
            )
        )
        return
    expected = render_region(registry, tasks, graph)
    actual = [line.rstrip() for line in lines[region.start : region.stop]]
    if actual == expected:
        return
    mismatch = next(
        (
            index
            for index, (found, wanted) in enumerate(zip(actual, expected, strict=False))
            if found != wanted
        ),
        min(len(actual), len(expected)),
    )
    found_line = actual[mismatch] if mismatch < len(actual) else "<end of block>"
    wanted_line = expected[mismatch] if mismatch < len(expected) else "<end of block>"
    findings.append(
        Finding(
            LEVEL_FAIL,
            "now-block",
            "the Now block is stale; run `roadmap render`. First difference in "
            f"{ROADMAP_DOC.as_posix()}: found {found_line!r}, "
            f"expected {wanted_line!r}",
        )
    )


def _check_planning_graph(
    graph: planning_graph.TaskGraph,
    findings: list[Finding],
) -> None:
    """Report the shared integrity and continuity classes, staged as ``WARN``.

    Nothing is filtered: the graph's enumerable finding set is published, and
    the class's promotion owner flips it in the commit that removes it.
    """
    for integrity in planning_graph.integrity_findings(graph):
        findings.append(integrity.to_finding())


def _check_document_links(
    source: Path,
    root: Path,
    check: str,
    findings: list[Finding],
) -> None:
    """Append one FAIL per relative link in ``source`` that does not resolve.

    The check name is a parameter so the roadmap documents and the skill
    documents report under their own FAIL class while sharing the reader, the
    resolver and the GitHub anchor rule of :mod:`planning_docs`. A link target
    is resolved from the source file's own directory; anchors are validated
    against the target's headings, duplicate headings included.
    """
    planning_docs.check_document_links(source, root, check, findings)


def _check_links(root: Path, findings: list[Finding]) -> None:
    """Check 7: every relative link in a roadmap document resolves."""
    for source in roadmap_documents(root):
        _check_document_links(source, root, "link", findings)


def _check_skill_links(root: Path, findings: list[Finding]) -> None:
    """Check 10: every relative link in a skill document resolves."""
    for source in skill_documents(root):
        _check_document_links(source, root, "skill-link", findings)


def _check_docs_links(root: Path, findings: list[Finding]) -> None:
    """Check 12: every relative link and anchor under ``docs/**`` resolves.

    The roadmap documents are excluded here because checks 7 and 10 already own
    them; every other document under ``docs/`` is read with the same GitHub
    anchor rule. The seven anchors no algorithm resolves yet are the declared
    :data:`planning_docs.KNOWN_BROKEN_ANCHORS` baseline and report as ``WARN``
    with owner ``394``; anything else is a ``FAIL``.
    """
    planning_docs.check_docs_links(
        root,
        findings,
        exclude=roadmap_documents(root),
    )


def _check_orphans(root: Path, findings: list[Finding]) -> None:
    """Check 8: every roadmap document is linked from another roadmap document."""
    directory = root / ROADMAP_DIR
    if not directory.is_dir():
        return
    documents = sorted(path for path in directory.rglob("*.md") if path.is_file())
    if not documents:
        return
    linked: set[Path] = set()
    for source in roadmap_documents(root):
        linked |= linked_paths(source)
    for path in documents:
        if path.resolve() not in linked:
            findings.append(
                Finding(
                    LEVEL_FAIL,
                    "orphan",
                    f"{path.relative_to(root).as_posix()} is linked from neither "
                    f"{ROADMAP_DOC.as_posix()} nor another roadmap document",
                )
            )


def _check_review_by(milestones: Sequence[Milestone], findings: list[Finding]) -> None:
    """WARN 1: a milestone review date has passed."""
    today = date.today()
    for milestone in milestones:
        if not milestone.review_by_text:
            continue
        if milestone.review_by is None:
            findings.append(
                Finding(
                    LEVEL_WARN,
                    "review-by",
                    f"{milestone.identifier} has review_by "
                    f"{milestone.review_by_text!r}, which is not an ISO date",
                )
            )
        elif milestone.review_by < today:
            findings.append(
                Finding(
                    LEVEL_WARN,
                    "review-by",
                    f"{milestone.identifier} passed its review_by "
                    f"{milestone.review_by.isoformat()}",
                )
            )


def _closure_state_reasons(record: planning_state.TaskRecord) -> list[str]:
    """Return why a terminal record's closure state is incomplete.

    This is the presence half of the closure contract: the moving helper
    (``check_task_move.py``) enforces the per-finding research completeness at
    closure time, and the migration task ``395`` classifies the legacy records
    from git evidence.
    """
    reasons: list[str] = []
    if record.closure is None:
        reasons.append("carries a terminal status but no closure block")
    kind = (record.type or "").strip().lower()
    if kind in RESEARCH_TASK_TYPES:
        if record.research_verdict is None:
            reasons.append(f"is a {kind} task without research_verdict")
        else:
            undisposed = [
                item.id
                for item in record.residual_items
                if not item.disposition.strip()
            ]
            if undisposed:
                reasons.append(
                    "has residual items without a disposition: "
                    f"{', '.join(undisposed)}"
                )
    return reasons


def _check_done_statuses(
    tasks: Sequence[TaskFile],
    findings: list[Finding],
    records: Sequence[planning_state.TaskRecord] = (),
) -> None:
    """WARN 2 and 8: the done queue and its recorded closure state.

    WARN 2 was the pre-existing rule: a task archived under ``done/`` still
    claims a non-terminal status. Task 395 classified the whole set from git
    evidence; the class holds only the records it could not prove, each owned by
    the maintainer, and it is promoted to ``FAIL`` in the commit that empties it.
    WARN 8 is the closure contract's presence check: a terminal record must carry
    a complete closure block, and a research or audit record must carry its
    verdict. Every remaining closure-state finding is a record the migration could
    not prove; it stays visible, owned by the maintainer, and no value is
    rewritten to make it pass.
    """
    prefix = f"{DONE_DIRECTORY.as_posix()}/"
    by_path = {record.source_path: record for record in records}
    for task in tasks:
        if not task.path.startswith(prefix):
            continue
        status = task.status.strip().lower()
        shown = task.status or "<missing>"
        if status not in TERMINAL_TASK_STATUSES:
            findings.append(
                Finding(
                    DONE_STATUS_LEVEL,
                    CHECK_DONE_STATUS,
                    f"{task.path} sits in the done queue with status {shown!r} "
                    f"(owner {CLOSURE_PROMOTION_OWNER})",
                )
            )
            continue
        record = by_path.get(task.path)
        if record is None:
            reasons = ["has a terminal status but its closure state could not be read"]
        else:
            reasons = _closure_state_reasons(record)
        if reasons:
            findings.append(
                Finding(
                    CLOSURE_STATE_LEVEL,
                    CHECK_CLOSURE_STATE,
                    f"{task.path} {'; '.join(reasons)} "
                    f"(owner {CLOSURE_PROMOTION_OWNER})",
                )
            )


def _check_batch_closure_state(
    root: Path,
    graph: planning_graph.TaskGraph,
    findings: list[Finding],
) -> None:
    """WARN 8 for a done batch parent whose integrated acceptance no longer holds.

    The moving helper refuses a parent's ``done`` at closure time.  This runs the
    same helper over a settled corpus, so a member reopened after the parent
    closed invalidates the parent's claim and stays visible at the closure-state
    class.  A corpus with no batch parent produces no finding.
    """
    refusals = planning_acceptance.batch_closure_findings(root, graph)
    for parent_id in sorted(refusals):
        problems = refusals[parent_id]
        if not problems:
            continue
        record = graph.tasks.get(parent_id)
        path = record.source_path if record is not None else parent_id
        findings.append(
            Finding(
                CLOSURE_STATE_LEVEL,
                CHECK_CLOSURE_STATE,
                f"{path} {'; '.join(problems)} "
                f"(owner {CLOSURE_PROMOTION_OWNER})",
            )
        )


def _git_grep_candidates(root: Path, names: Sequence[str]) -> list[str] | None:
    """Return tracked files that contain one of ``names``, or ``None`` if unknown."""
    if not names:
        return []
    argv = ["git", "-C", str(root), "grep", "-l", "-F"]
    for name in names:
        argv.extend(["-e", name])
    argv.append("--")
    try:
        completed = subprocess.run(argv, capture_output=True, text=True, check=False)
    except OSError as exc:
        logger.warning("git grep unavailable: %s", exc)
        return None
    if completed.returncode not in (0, 1):
        logger.warning("git grep failed: %s", completed.stderr.strip())
        return None
    return [line for line in completed.stdout.splitlines() if line]


def referenced_names(root: Path, names: Sequence[str]) -> set[str] | None:
    """Return which of ``names`` appear inside a tracked file."""
    candidates = _git_grep_candidates(root, names)
    if candidates is None:
        return None
    contents: list[str] = []
    for relative in candidates:
        try:
            contents.append(
                (root / relative).read_text(encoding="utf-8", errors="ignore")
            )
        except OSError as exc:
            logger.warning("cannot read tracked file %s: %s", relative, exc)
    haystack = "\n".join(contents)
    return {name for name in names if name in haystack}


def _check_tmp_retention(root: Path, findings: list[Finding]) -> None:
    """WARN 3: scratch files outlive the retention window and are unreferenced."""
    directory = root / TMP_DIRECTORY
    if not directory.is_dir():
        return
    cutoff = time.time() - TMP_RETENTION_DAYS * 86400
    stale: list[Path] = []
    for path in directory.rglob("*"):
        if not path.is_file():
            continue
        try:
            if path.stat().st_mtime < cutoff:
                stale.append(path)
        except OSError as exc:
            logger.warning("cannot stat %s: %s", path, exc)
    if not stale:
        return
    names: dict[Path, tuple[str, str]] = {
        path: (path.relative_to(root).as_posix(), path.name) for path in stale
    }
    candidates = sorted({value for pair in names.values() for value in pair})
    referenced = referenced_names(root, candidates)
    if referenced is None:
        findings.append(
            Finding(
                LEVEL_WARN,
                "tmp-retention",
                f"{len(stale)} file(s) under {TMP_DIRECTORY.as_posix()} are older "
                f"than {TMP_RETENTION_DAYS} days; references could not be read",
            )
        )
        return
    for path in stale:
        relative, name = names[path]
        if relative in referenced or name in referenced:
            continue
        findings.append(
            Finding(
                LEVEL_WARN,
                "tmp-retention",
                f"{relative} is older than {TMP_RETENTION_DAYS} days and "
                "referenced by no tracked file",
            )
        )


def run_checks(root: Path) -> list[Finding]:
    """Return every finding for ``root`` in check order.

    The corpus is loaded once and shared by the Now block and the graph. The
    record-schema findings the loader collects belong to classes this lane does
    not yet publish, so they are read and left alone rather than reprinted under
    a roadmap check name.
    """
    findings: list[Finding] = []
    registry = _check_registry(root, findings)
    corpus = planning_state.load_corpus(root)
    graph = planning_graph.build_graph(corpus)
    tasks = load_tasks(root, corpus.tasks)
    _check_statuses(registry.milestones, findings)
    _check_milestone_consistency(root, registry.milestones, findings)
    _check_tracks(root, registry, findings)
    _check_task_milestones(tasks, registry, findings)
    _check_task_prefixes(tasks, findings)
    _check_now_block(root, registry, tasks, graph, findings)
    _check_tree_block(root, corpus, graph, findings)
    _check_planning_graph(graph, findings)
    _check_links(root, findings)
    _check_skill_links(root, findings)
    _check_docs_links(root, findings)
    _check_orphans(root, findings)
    _check_review_by(registry.milestones, findings)
    _check_done_statuses(tasks, findings, corpus.tasks)
    _check_batch_closure_state(root, graph, findings)
    _check_tmp_retention(root, findings)
    planning_docs.check_frontmatter(root, findings)
    planning_docs.check_inventory(root, findings)
    planning_docs.check_generated_freshness(root, findings)
    planning_docs.check_records(corpus, findings)
    findings.extend(planning_docs.review_cadence_findings(root))
    return findings


# ---------------------------------------------------------------------------
# Commands
# ---------------------------------------------------------------------------


def _emit_check(root: Path, findings: Sequence[Finding]) -> int:
    """Print every finding and return the exit code."""
    failures = sum(1 for finding in findings if finding.level == LEVEL_FAIL)
    warnings = sum(1 for finding in findings if finding.level == LEVEL_WARN)
    sys.stdout.write(f"roadmap check ({root})\n")
    for finding in findings:
        sys.stdout.write(f"  [{finding.level}] {finding.check}: {finding.detail}\n")
    exit_code = EXIT_FAIL if failures else EXIT_OK
    sys.stdout.write(f"verdict: {failures} fail, {warnings} warn (exit {exit_code})\n")
    return exit_code


def command_check(root: Path) -> int:
    """Run the checks and print the verdict."""
    return _emit_check(root, run_checks(root))


def command_docs_audit(root: Path) -> int:
    """Print the documentation review state and return the gate's exit code.

    This is the hard gate a scheduler or a maintainer runs: read-only, no lock
    and no journal. Exit ``0`` only when the record is present, its report
    exists and evidences the recorded date, and the next due date has not
    elapsed; exit ``1`` on any of those defects. The shared ``check`` lane
    reports the same facts as warnings so ``ci-config`` never reddens for
    unrelated work.
    """
    result = planning_docs.docs_audit_result(root)
    review = result.review
    sys.stdout.write(f"roadmap docs-audit ({root})\n")
    if review is not None:
        state = "present" if review.present else "missing"
        cadence = (
            f"{review.cadence_days} days"
            if review.cadence_days is not None
            else "<unknown>"
        )
        last_review = (
            review.last_review.isoformat()
            if review.last_review is not None
            else "<unknown>"
        )
        next_due = (
            review.next_due.isoformat()
            if review.next_due is not None
            else "<unknown>"
        )
        sys.stdout.write(f"  record: {review.record_path} ({state})\n")
        sys.stdout.write(f"  owner: {review.owner or '<unknown>'}\n")
        sys.stdout.write(f"  cadence: {cadence}\n")
        sys.stdout.write(f"  last review: {last_review}\n")
        sys.stdout.write(f"  next due: {next_due}\n")
        sys.stdout.write(f"  overdue: {review.overdue_days} day(s)\n")
        sys.stdout.write(f"  scope: {review.scope or '<unknown>'}\n")
        sys.stdout.write(f"  report: {review.report or '<unknown>'}\n")
    for finding in result.findings:
        sys.stdout.write(f"  [FAIL] {finding.check}: {finding.detail}\n")
    verdict = "current" if result.current else f"{len(result.findings)} problem(s)"
    sys.stdout.write(f"verdict: {verdict} (exit {result.exit_code})\n")
    return result.exit_code


def command_render(root: Path) -> int:
    """Regenerate both generated regions; write nothing else, only when changed.

    The Now block is produced by this module; the milestone tree is produced by
    :mod:`planning_render`. The tree region is inserted immediately below the
    Now block when its markers are absent and refused when a marker pair is
    repeated or unbalanced, so the generator never guesses where its region
    belongs. Each diagram is structurally validated before the write; a pass is
    "structurally valid, render unverified".
    """
    doc = root / ROADMAP_DOC
    if not doc.is_file():
        logger.error("%s is missing; refusing to write", ROADMAP_DOC.as_posix())
        return EXIT_FAIL
    try:
        registry = load_registry(root)
    except RegistryError as exc:
        logger.error("%s; refusing to write", exc)
        return EXIT_FAIL
    lines, newline, trailing = read_document(doc)
    region = marker_region(lines)
    if region is None:
        logger.error(
            "%s has no unique %s / %s region; refusing to write",
            ROADMAP_DOC.as_posix(),
            BEGIN_MARKER,
            END_MARKER,
        )
        return EXIT_FAIL
    corpus = planning_state.load_corpus(root)
    graph = planning_graph.build_graph(corpus)
    rendered_now = render_region(
        registry,
        load_tasks(root, corpus.tasks),
        graph,
    )
    try:
        rendered_tree = planning_render.render_regions(corpus, graph)
    except planning_render.RenderError as exc:
        logger.error("%s; refusing to write", exc)
        return EXIT_FAIL

    with_now = [*lines[: region.start], *rendered_now, *lines[region.stop :]]
    tree_region = region_between(with_now, TREE_BEGIN_MARKER, TREE_END_MARKER)
    tree_marker_present = any(
        line.strip() in {TREE_BEGIN_MARKER, TREE_END_MARKER} for line in with_now
    )
    if tree_region is not None:
        candidate = [
            *with_now[: tree_region.start],
            *rendered_tree,
            *with_now[tree_region.stop :],
        ]
    elif tree_marker_present:
        logger.error(
            "%s has a repeated or unbalanced %s / %s marker pair; refusing to write",
            ROADMAP_DOC.as_posix(),
            TREE_BEGIN_MARKER,
            TREE_END_MARKER,
        )
        return EXIT_FAIL
    else:
        end_index = next(
            index
            for index, line in enumerate(with_now)
            if line.strip() == END_MARKER
        )
        insert_at = end_index + 1
        separator: list[str] = []
        if insert_at >= len(with_now) or with_now[insert_at].strip():
            separator = [""]
        candidate = [
            *with_now[:insert_at],
            *separator,
            *rendered_tree,
            *with_now[insert_at:],
        ]

    if [line.rstrip() for line in candidate] == [
        line.rstrip() for line in lines
    ]:
        sys.stdout.write(
            "roadmap render: Now block and milestone tree already current "
            f"({planning_render.STRUCTURAL_VERDICT})\n"
        )
        return EXIT_OK
    write_document(doc, candidate, newline, trailing)
    sys.stdout.write(
        "roadmap render: generated regions updated "
        f"({planning_render.STRUCTURAL_VERDICT})\n"
    )
    return EXIT_OK


# ---------------------------------------------------------------------------
# Milestone acceptance
# ---------------------------------------------------------------------------

#: The verbs ``roadmap.py milestone`` accepts and the one-line help each carries.
MILESTONE_VERB_HELP = (
    (
        "accept-check",
        "Answer whether a milestone may be accepted; it never accepts.",
    ),
    (
        "accept-apply",
        "Perform the archive append, receipts and retention of an accepted milestone.",
    ),
)


def command_milestone(root: Path, options: argparse.Namespace) -> int:
    """Print the acceptance answer for one milestone and return its exit code.

    ``accept-check`` is read-only: :func:`planning_acceptance.milestone_accept_check`
    acquires no lock, writes no journal and mutates no file. It prints one line
    per blocker, the evidence table and a verdict; exit ``0`` only when nothing
    blocks. It never accepts the milestone and never edits the registry.

    ``accept-apply`` consumes that gate and performs its consequences through
    :mod:`planning_retention`: a dry run prints the diff and writes nothing, and
    ``--apply`` appends the archive row and receipts, preflights the deletion set,
    purges exactly the disposable artifacts and recovers an interrupted cleanup.
    It never writes a milestone ``status``.
    """
    verb = options.verb
    if verb == "accept-apply":
        return _command_accept_apply(root, options)
    if verb != "accept-check":
        raise RoadmapError(f"unknown milestone verb {verb!r}")
    result = planning_acceptance.milestone_accept_check(root, options.milestone_id)
    sys.stdout.write(f"roadmap milestone {verb} ({root})\n")
    for line in result.report():
        _write_stdout(f"  {line}\n")
    exit_code = EXIT_OK if result.permitted else EXIT_FAIL
    verdict = "permitted" if result.permitted else "refused"
    sys.stdout.write(f"verdict: {verdict} (exit {exit_code})\n")
    return exit_code


def _command_accept_apply(root: Path, options: argparse.Namespace) -> int:
    """Perform or print the acceptance apply and return its exit code."""
    try:
        report = planning_retention.accept_apply(
            root,
            options.milestone_id,
            accepted_by=options.accepted_by,
            revision=options.revision,
            apply=options.apply,
            accepted_at=options.date,
        )
    except planning_retention.ApplyUsageError as exc:
        _write_stdout(f"roadmap milestone accept-apply: {exc}\n")
        return EXIT_USAGE
    except planning_write.WriterLockTimeout as exc:
        _write_stdout(f"roadmap milestone accept-apply: {exc.code}: {exc.detail}\n")
        return EXIT_USAGE
    except planning_write.WriteConflict as exc:
        _write_stdout(
            f"roadmap milestone accept-apply: refused [{exc.code}] {exc.detail}\n"
        )
        return EXIT_FAIL
    _write_stdout(f"roadmap milestone accept-apply ({root})\n")
    for line in report.lines():
        _write_stdout(f"  {line}\n")
    if report.diff:
        _write_stdout(report.diff)
    if report.dry_run:
        verdict, exit_code = "dry run", EXIT_OK
    elif not report.permitted:
        verdict, exit_code = "refused", EXIT_FAIL
    elif report.idempotent:
        verdict, exit_code = "already applied", EXIT_OK
    else:
        verdict, exit_code = "applied", EXIT_OK
    _write_stdout(f"verdict: {verdict} (exit {exit_code})\n")
    return exit_code


# ---------------------------------------------------------------------------
# Objective lifecycle
# ---------------------------------------------------------------------------

#: The verbs ``roadmap.py objective`` accepts and the one-line help each carries.
OBJECTIVE_VERB_HELP = (
    ("admit", "Admit a new objective before any finding exists."),
    ("achieve", "Record achievement with pinned evidence per mandatory criterion."),
    ("defer", "Defer an objective with a re-entry condition and a review date."),
    ("reject", "Reject an objective with an authorised decider and a reason."),
    ("supersede", "Supersede an objective with an existing successor."),
    (
        "reopen",
        "Return a deferred, rejected or achieved objective to active.",
    ),
    (
        "amend",
        "Append an amendment, or propose/approve a criterion replacement.",
    ),
)


def _add_root_switch(parser: argparse.ArgumentParser) -> None:
    """Add the root switch to one subcommand verb.

    The default is suppressed so an explicit ``--root`` given before the verb is
    not overwritten by the verb's own default.
    """
    parser.add_argument(
        "-Root",
        "--root",
        dest="root",
        type=Path,
        default=argparse.SUPPRESS,
        help="Repository root to use (default: the checkout holding this tool).",
    )


def _add_objective_arguments(parser: argparse.ArgumentParser, verb: str) -> None:
    """Add the switches one objective verb accepts."""
    _add_root_switch(parser)
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Write the transition through the journal; without it the exact diff "
        "is printed and nothing is written.",
    )
    parser.add_argument(
        "--date",
        default=None,
        help="The decision date as ISO YYYY-MM-DD (default: today).",
    )
    if verb == "admit":
        parser.add_argument("--statement", required=True, help="The problem, verbatim.")
        parser.add_argument("--owner", required=True, help="The accountable role.")
        parser.add_argument(
            "--kind",
            required=True,
            help="'product' or 'maintenance'.",
        )
        parser.add_argument("--scope", required=True, help="What the objective covers.")
        parser.add_argument("--milestone", default=None, help="The milestone it serves.")
        parser.add_argument(
            "--milestone-authorisation",
            dest="milestone_authorisation",
            default=None,
            help="The note authorising an objective with no milestone.",
        )
        parser.add_argument(
            "--maintenance-justification",
            dest="maintenance_justification",
            default=None,
            help="The routine a 'maintenance' objective preserves.",
        )
        parser.add_argument(
            "--id",
            dest="identifier",
            default=None,
            help="An explicit OBJ-NNN; the default is the next free id.",
        )
        parser.add_argument(
            "--criterion",
            action="append",
            default=[],
            metavar="ID=STATEMENT",
            help="A mandatory acceptance criterion (repeatable).",
        )
        parser.add_argument(
            "--optional-criterion",
            dest="optional_criterion",
            action="append",
            default=[],
            metavar="ID=STATEMENT",
            help="An optional acceptance criterion (repeatable).",
        )
        parser.add_argument(
            "--discovery-criterion",
            dest="discovery_criterion",
            action="append",
            default=[],
            metavar="ID=STATEMENT::ACTION",
            help="A criterion whose resolution is itself discovery (repeatable).",
        )
        parser.add_argument(
            "--source",
            action="append",
            default=[],
            metavar="SOURCE::SECTION",
            help="A source entry, with the section that states the problem.",
        )
        parser.add_argument(
            "--finding",
            action="append",
            default=[],
            metavar="SOURCE=FINDING",
            help="A finding already known at admission (repeatable).",
        )
        return
    if verb != "amend":
        parser.add_argument("objective", help="The OBJ-NNN the transition acts on.")
    if verb == "achieve":
        parser.add_argument("--decided-by", dest="decided_by", required=True)
        parser.add_argument("--summary", required=True)
        parser.add_argument("--rationale", required=True)
        parser.add_argument(
            "--evidence",
            action="append",
            default=[],
            metavar="CRITERION|PATH|REVISION|OBSERVED[|FINGERPRINT]",
            help="One pinned proof per mandatory criterion (repeatable); the "
            "optional fingerprint must be the effective criterion's.",
        )
    elif verb == "defer":
        parser.add_argument("--decided-by", dest="decided_by", required=True)
        parser.add_argument("--rationale", required=True)
        parser.add_argument("--reentry-when", dest="reentry_when", required=True)
        parser.add_argument("--review-by", dest="review_by", required=True)
    elif verb == "reject":
        parser.add_argument("--decided-by", dest="decided_by", required=True)
        parser.add_argument("--rationale", required=True)
    elif verb == "supersede":
        parser.add_argument("--decided-by", dest="decided_by", required=True)
        parser.add_argument("--successor", required=True)
        parser.add_argument("--rationale", required=True)
    elif verb == "reopen":
        parser.add_argument("--actor", required=True)
        parser.add_argument("--rationale", required=True)
    elif verb == "amend":
        parser.add_argument(
            "--id",
            dest="identifier",
            required=True,
            help="The OBJ-NNN the amendment acts on.",
        )
        parser.add_argument("--actor", required=True)
        parser.add_argument(
            "--rationale",
            default=None,
            help="Why the amendment is made; required to propose or to record a "
            "scope amendment.",
        )
        parser.add_argument(
            "--field",
            default=None,
            help="The field a scope amendment authorises; refused beside "
            "--replacement.",
        )
        parser.add_argument(
            "--finding",
            action="append",
            default=[],
            metavar="SOURCE=FINDING",
            help="Attach a discovered finding to an admitted source (repeatable).",
        )
        parser.add_argument(
            "--criterion",
            default=None,
            help="The Cn the replacement targets.",
        )
        parser.add_argument(
            "--replacement",
            default=None,
            help="The complete new text the criterion becomes.",
        )
        parser.add_argument(
            "--classification",
            default=None,
            help="'clarifies', 'strengthens' or 'weakens'.",
        )
        parser.add_argument(
            "--change-class",
            dest="change_class",
            default=None,
            help="The class the amendment records: 'inside-approved-scope', "
            "'product-intent', 'mandatory-scope-expansion' or "
            "'obligation-removal'. It is not the --field authorisation.",
        )
        parser.add_argument(
            "--authority",
            default=None,
            help="The instrument that authorises the change, such as a decision "
            "register row.",
        )
        parser.add_argument(
            "--approved-by",
            dest="approved_by",
            default=None,
            help="The approving role (default: --actor).",
        )
        decision = parser.add_mutually_exclusive_group()
        decision.add_argument(
            "--propose",
            action="store_true",
            help="Record the replacement without approving it.",
        )
        decision.add_argument(
            "--approve",
            action="store_true",
            help="Approve an existing proposal under the authority policy.",
        )


def _pair(raw: str, label: str) -> tuple[str, str]:
    """Return ``NAME=VALUE``, refusing a malformed pair."""
    name, separator, value = raw.partition("=")
    if not separator or not name.strip() or not value.strip():
        raise RoadmapError(f"--{label} expects NAME=VALUE, got {raw!r}")
    return name.strip(), value.strip()


def _section_pair(raw: str) -> tuple[str, str]:
    """Return ``SOURCE::SECTION``, refusing a malformed pair."""
    source, separator, section = raw.partition("::")
    if not separator or not source.strip() or not section.strip():
        raise RoadmapError(f"--source expects SOURCE::SECTION, got {raw!r}")
    return source.strip(), section.strip()


def _criterion_drafts(
    options: argparse.Namespace,
) -> tuple[planning_lifecycle.CriterionDraft, ...]:
    """Return the criteria one admission request names."""
    drafts: list[planning_lifecycle.CriterionDraft] = []
    for raw in options.criterion:
        identifier, statement = _pair(raw, "criterion")
        drafts.append(
            planning_lifecycle.CriterionDraft(id=identifier, statement=statement)
        )
    for raw in options.optional_criterion:
        identifier, statement = _pair(raw, "optional-criterion")
        drafts.append(
            planning_lifecycle.CriterionDraft(
                id=identifier,
                statement=statement,
                mandatory=False,
            )
        )
    for raw in options.discovery_criterion:
        identifier, remainder = _pair(raw, "discovery-criterion")
        statement, separator, action = remainder.partition("::")
        if not separator or not statement.strip() or not action.strip():
            raise RoadmapError(
                f"--discovery-criterion expects ID=STATEMENT::ACTION, got {raw!r}"
            )
        drafts.append(
            planning_lifecycle.CriterionDraft(
                id=identifier,
                statement=statement.strip(),
                requires_discovery=True,
                resolution_action=action.strip(),
            )
        )
    return tuple(drafts)


def _source_drafts(
    options: argparse.Namespace,
) -> tuple[planning_lifecycle.SourceDraft, ...]:
    """Return the source entries one admission request names."""
    findings: dict[str, list[str]] = {}
    for raw in options.finding:
        source, finding = _pair(raw, "finding")
        findings.setdefault(source, []).append(finding)
    drafts: list[planning_lifecycle.SourceDraft] = []
    for raw in options.source:
        source, section = _section_pair(raw)
        drafts.append(
            planning_lifecycle.SourceDraft(
                source=source,
                section=section,
                findings=tuple(findings.pop(source, ())),
            )
        )
    if findings:
        raise RoadmapError(
            f"--finding names source {sorted(findings)[0]!r}, which --source does "
            "not declare"
        )
    return tuple(drafts)


def _evidence_drafts(
    values: Sequence[str],
) -> tuple[planning_lifecycle.EvidenceDraft, ...]:
    """Return the pinned evidence entries one achievement request names.

    The four-part form is unchanged. A fifth part, when non-empty, is the
    effective criterion's content fingerprint; an empty fifth part is absent, and
    a sixth part is refused so a caller cannot smuggle an extra field past the
    writer.
    """
    drafts: list[planning_lifecycle.EvidenceDraft] = []
    for raw in values:
        parts = [part.strip() for part in raw.split("|")]
        if len(parts) not in (4, 5) or not all(parts[:4]):
            raise RoadmapError(
                "--evidence expects "
                "CRITERION|PATH|REVISION|OBSERVED[|FINGERPRINT], got "
                f"{raw!r}"
            )
        fingerprint = parts[4] if len(parts) == 5 else ""
        drafts.append(
            planning_lifecycle.EvidenceDraft(
                criterion=parts[0],
                path=parts[1],
                revision=parts[2],
                observed=parts[3],
                criterion_fingerprint=fingerprint or None,
            )
        )
    return tuple(drafts)


def _finding_pairs(values: Sequence[str]) -> tuple[tuple[str, str], ...]:
    """Return the ``(source, finding)`` pairs one amendment names."""
    return tuple(_pair(raw, "finding") for raw in values)


def _plan_objective(
    root: Path,
    options: argparse.Namespace,
) -> planning_lifecycle.Transition:
    """Return the validated transition one CLI request describes."""
    verb = options.verb
    if verb == "admit":
        draft = planning_lifecycle.ObjectiveDraft(
            statement=options.statement,
            owner=options.owner,
            kind=options.kind,
            scope=options.scope,
            criteria=_criterion_drafts(options),
            sources=_source_drafts(options),
            milestone=options.milestone,
            milestone_authorisation=options.milestone_authorisation,
            maintenance_justification=options.maintenance_justification,
            identifier=options.identifier,
        )
        return planning_lifecycle.admit_objective(root, draft)
    if verb == "achieve":
        return planning_lifecycle.achieve_objective(
            root,
            options.objective,
            decided_by=options.decided_by,
            summary=options.summary,
            rationale=options.rationale,
            evidence=_evidence_drafts(options.evidence),
            decided_at=options.date,
        )
    if verb == "defer":
        return planning_lifecycle.defer_objective(
            root,
            options.objective,
            decided_by=options.decided_by,
            rationale=options.rationale,
            reentry_when=options.reentry_when,
            review_by=options.review_by,
            decided_at=options.date,
        )
    if verb == "reject":
        return planning_lifecycle.reject_objective(
            root,
            options.objective,
            decided_by=options.decided_by,
            rationale=options.rationale,
            decided_at=options.date,
        )
    if verb == "supersede":
        return planning_lifecycle.supersede_objective(
            root,
            options.objective,
            decided_by=options.decided_by,
            successor=options.successor,
            rationale=options.rationale,
            decided_at=options.date,
        )
    if verb == "reopen":
        return planning_lifecycle.reopen_objective(
            root,
            options.objective,
            actor=options.actor,
            rationale=options.rationale,
            decided_at=options.date,
        )
    if verb == "amend":
        return planning_lifecycle.amend_objective(
            root,
            options.identifier,
            actor=options.actor,
            rationale=options.rationale,
            field=options.field,
            findings=_finding_pairs(options.finding),
            replacement=options.replacement,
            criterion=options.criterion,
            classification=options.classification,
            change_class=options.change_class,
            authority=options.authority,
            approved_by=options.approved_by,
            propose=options.propose,
            approve=options.approve,
            decided_at=options.date,
        )
    raise RoadmapError(f"unknown objective verb {verb!r}")


def _noop_line(verb: str, transition: planning_lifecycle.Transition) -> str:
    """Return the line a no-op transition prints."""
    return (
        f"roadmap objective {verb}: no change; {transition.objective} already "
        "records this outcome\n"
    )


def _refusal_line(verb: str, code: str, detail: str, action: str) -> str:
    """Return the lines a refusal prints: the code, the detail and the next input."""
    line = f"roadmap objective {verb}: refused [{code}] {detail}\n"
    if action:
        line += f"  next: {action}\n"
    return line


def _write_stdout(text: str) -> None:
    """Write to stdout, degrading a glyph the console cannot encode.

    A diff prints the ledger verbatim, and this host's console code page cannot
    encode every character the ledger carries. The write is what must not fail;
    the file itself is always written as UTF-8.
    """
    stream = sys.stdout
    try:
        stream.write(text)
    except UnicodeEncodeError:
        encoding = stream.encoding or "utf-8"
        stream.write(text.encode(encoding, errors="replace").decode(encoding))


def command_objective(root: Path, options: argparse.Namespace) -> int:
    """Plan, print and optionally apply one objective lifecycle transition.

    Without ``--apply`` nothing is written: the exact diff is printed and the
    command exits ``0``. With ``--apply`` the whole request runs under the writer
    lock - recovery of a pending journal first, then a fresh plan against the
    recovered ledger, then the transaction - and the generated views are
    regenerated through the existing renderer. A refusal exits ``1`` with its
    code on stdout; a held lock or an unreadable checkout exits ``2``.
    """
    verb = options.verb
    try:
        if not options.apply:
            transition = _plan_objective(root, options)
            if transition.noop:
                _write_stdout(_noop_line(verb, transition))
                return EXIT_OK
            _write_stdout(transition.diff())
            _write_stdout(
                f"roadmap objective {verb}: dry run; pass --apply to write "
                f"{planning_state.OBJECTIVES_PATH.as_posix()}\n"
            )
            return EXIT_OK
        with planning_write.acquire_writer_lock(root) as lock:
            planning_write.recover_pending(root, lock=lock)
            transition = _plan_objective(root, options)
            if transition.noop:
                _write_stdout(_noop_line(verb, transition))
                return EXIT_OK
            result = planning_lifecycle.apply_transition(
                root,
                transition,
                lock=lock,
            )
    except planning_lifecycle.TransitionRefusal as refusal:
        _write_stdout(
            _refusal_line(verb, refusal.code, refusal.detail, refusal.action)
        )
        return EXIT_FAIL
    except planning_write.WriterLockTimeout as exc:
        _write_stdout(f"roadmap objective {verb}: {exc.code}: {exc.detail}\n")
        return EXIT_USAGE
    except planning_write.WriteConflict as exc:
        _write_stdout(_refusal_line(verb, exc.code, exc.detail, ""))
        return EXIT_FAIL
    _write_stdout(
        f"roadmap objective {verb}: applied {transition.objective} in "
        f"transaction {result.transaction}\n"
    )
    if (root / ROADMAP_DOC).is_file() and command_render(root) != EXIT_OK:
        _write_stdout(
            "roadmap objective: the transition is applied; the generated view "
            "could not be regenerated\n"
        )
    return EXIT_OK


# ---------------------------------------------------------------------------
# Command line
# ---------------------------------------------------------------------------


def _finding_counts(findings: Sequence[Finding]) -> dict[str, int]:
    """Return the ``fail``/``warn`` counts of the check verdict."""
    return {
        "fail": sum(1 for finding in findings if finding.level == LEVEL_FAIL),
        "warn": sum(1 for finding in findings if finding.level == LEVEL_WARN),
    }


def _class_counts(findings: Sequence[Finding]) -> dict[str, int]:
    """Return one count per warning class, for the report's owner table."""
    counts: dict[str, int] = {}
    for finding in findings:
        if finding.level != LEVEL_WARN:
            continue
        counts[finding.check] = counts.get(finding.check, 0) + 1
    return counts


def command_migrate(root: Path, options: argparse.Namespace) -> int:
    """Run the live migration, its report or its rollback.

    Without ``--apply`` the planned actions and their reasons are printed and no
    tracked file is touched. With ``--apply`` the corpus is written as one
    journaled transaction, the generated views are regenerated, the check is
    measured, and the tracked migration report records both verdicts. A rerun on
    a migrated corpus plans no write and leaves the report byte-identical.
    ``--rollback`` restores the pre-migration bytes from the pinned revision.
    """
    try:
        if options.rollback:
            result = planning_migrate.rollback(root, options.rollback)
            _write_stdout(
                f"roadmap migrate: rolled back {len(result.applied)} file(s) from "
                f"{options.rollback[:8]}\n"
            )
            return EXIT_OK
        before = run_checks(root)
        plan = planning_migrate.plan_migration(root)
        if not options.apply:
            _write_stdout(
                planning_migrate.render_dry_run(plan, _finding_counts(before))
            )
            return EXIT_OK
        result = planning_migrate.apply_migration(root, plan)
        if result.noop:
            after = before
            idempotent = True
        else:
            if (root / ROADMAP_DOC).is_file() and command_render(root) != EXIT_OK:
                _write_stdout(
                    "roadmap migrate: the corpus is migrated; the generated view "
                    "could not be regenerated\n"
                )
            after = run_checks(root)
            idempotent = not planning_migrate.plan_migration(root).writes
        written = planning_migrate.write_report(
            root,
            plan,
            transaction=result.transaction,
            before=_finding_counts(before),
            after=_finding_counts(after),
            after_classes=_class_counts(after),
            findings=[(f.level, f.check, f.detail) for f in after],
            idempotent=idempotent,
        )
    except planning_migrate.MigrationRefused as exc:
        _write_stdout(f"roadmap migrate: refused: {exc.detail}\n")
        return EXIT_FAIL
    except planning_write.WriterLockTimeout as exc:
        _write_stdout(f"roadmap migrate: {exc.code}: {exc.detail}\n")
        return EXIT_USAGE
    except planning_write.WriteConflict as exc:
        _write_stdout(f"roadmap migrate: {exc.code}: {exc.detail}\n")
        return EXIT_FAIL
    _write_stdout(
        f"roadmap migrate: {len(result.applied)} file(s) in transaction "
        f"{result.transaction or '<no-op>'}; check "
        f"{_finding_counts(after)['fail']} fail, "
        f"{_finding_counts(after)['warn']} warn\n"
    )
    _write_stdout(
        "roadmap migrate: report "
        f"{written or planning_migrate.REPORT_PATH} "
        f"({'written' if written else 'unchanged'})\n"
    )
    return EXIT_FAIL if _finding_counts(after)["fail"] else EXIT_OK


def _build_parser() -> argparse.ArgumentParser:
    """Return the CLI parser, accepting both PowerShell and POSIX spellings."""
    parser = argparse.ArgumentParser(
        prog="roadmap.py",
        description="Check the roadmap registry and regenerate the Now block.",
        allow_abbrev=False,
    )
    commands = parser.add_subparsers(dest="command", required=True)
    for name, help_text in (
        ("check", "Verify the registry, the task queue and the roadmap documents."),
        ("render", "Regenerate the Now block and the milestone tree in docs/ROADMAP.md."),
        (
            "docs-audit",
            "Report the documentation review state; --due is the read-only gate.",
        ),
    ):
        subparser = commands.add_parser(name, help=help_text, allow_abbrev=False)
        subparser.add_argument(
            "-Root",
            "--root",
            dest="root",
            type=Path,
            default=None,
            help="Repository root to use (default: the checkout holding this tool).",
        )
        if name == "docs-audit":
            subparser.add_argument(
                "--due",
                action="store_true",
                help="Report the due state; the command mutates nothing either way.",
            )
    objective = commands.add_parser(
        "objective",
        help="Plan, print and apply one objective lifecycle transition.",
        allow_abbrev=False,
    )
    objective.add_argument(
        "-Root",
        "--root",
        dest="root",
        type=Path,
        default=None,
        help="Repository root to use (default: the checkout holding this tool).",
    )
    verbs = objective.add_subparsers(dest="verb", required=True)
    for name, help_text in OBJECTIVE_VERB_HELP:
        verb = verbs.add_parser(name, help=help_text, allow_abbrev=False)
        _add_objective_arguments(verb, name)
    milestone = commands.add_parser(
        "milestone",
        help="Answer whether a milestone may be accepted; it never accepts.",
        allow_abbrev=False,
    )
    milestone.add_argument(
        "-Root",
        "--root",
        dest="root",
        type=Path,
        default=None,
        help="Repository root to use (default: the checkout holding this tool).",
    )
    milestone_verbs = milestone.add_subparsers(dest="verb", required=True)
    for name, help_text in MILESTONE_VERB_HELP:
        verb = milestone_verbs.add_parser(name, help=help_text, allow_abbrev=False)
        _add_root_switch(verb)
        verb.add_argument(
            "milestone_id",
            help="The milestone id the gate answers for.",
        )
        if name == "accept-apply":
            verb.add_argument(
                "--accepted-by",
                dest="accepted_by",
                required=True,
                help="The actor performing the acceptance decision.",
            )
            verb.add_argument(
                "--revision",
                required=True,
                help="The pinned pre-deletion revision that proves acceptance.",
            )
            verb.add_argument(
                "--apply",
                action="store_true",
                help="Write the append and perform the deletions; without it the "
                "exact diff and inventory are printed and nothing is written.",
            )
            verb.add_argument(
                "--date",
                default=None,
                help="The acceptance date as ISO YYYY-MM-DD (default: today).",
            )
    migrate = commands.add_parser(
        "migrate",
        help="Plan, apply or roll back the live planning migration.",
        allow_abbrev=False,
    )
    migrate.add_argument(
        "-Root",
        "--root",
        dest="root",
        type=Path,
        default=None,
        help="Repository root to use (default: the checkout holding this tool).",
    )
    migrate.add_argument(
        "--apply",
        action="store_true",
        help="Write the planned state transition; without it nothing is written.",
    )
    migrate.add_argument(
        "--rollback",
        default=None,
        metavar="REVISION",
        help="Restore the pre-migration bytes recorded at REVISION.",
    )
    return parser


def main(argv: Sequence[str] | None = None, *, root: Path | None = None) -> int:
    """Run the roadmap CLI and return its exit code."""
    try:
        options = _build_parser().parse_args(argv)
    except SystemExit as exc:  # argparse already reported the usage problem
        return EXIT_USAGE if exc.code else EXIT_OK
    try:
        base = root if root is not None else options.root
        if base is not None:
            resolved = Path(base).resolve()
            if not resolved.is_dir():
                logger.error("root %s is not a directory", resolved)
                return EXIT_USAGE
        else:
            resolved = find_repo_root(Path(__file__).resolve().parent)
        if options.command == "render":
            return command_render(resolved)
        if options.command == "objective":
            return command_objective(resolved, options)
        if options.command == "milestone":
            return command_milestone(resolved, options)
        if options.command == "migrate":
            return command_migrate(resolved, options)
        if options.command == "docs-audit":
            return command_docs_audit(resolved)
        return command_check(resolved)
    except RoadmapError as exc:
        logger.error("%s", exc)
        return EXIT_USAGE
    except Exception:  # noqa: BLE001 - the CLI must never crash into "clean"
        logger.exception("roadmap command failed unexpectedly")
        return EXIT_USAGE


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format="%(levelname)s %(message)s",
        stream=sys.stderr,
    )
    raise SystemExit(main())
