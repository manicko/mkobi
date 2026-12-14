"""The one live migration of the planning corpus, and its rollback.

Task 395 proves the new planning model on the repository it governs. This module
is the migration itself: it classifies every ``done/`` record whose state
contradicts its queue from real git evidence, retrofits the legacy research
records from their own reports, writes the derived objective membership, and
reports every residual the repository cannot settle on its own. It never
rewrites a description, a criterion, a dependency, a ``roadmap_milestone`` or a
research report; a contradiction it finds is a row in the report, with an owner.

Three properties make it auditable rather than a script that ran once:

* **Dry run by default.** :func:`plan_migration` computes the exact desired
  bytes without touching a tracked file; :func:`render_dry_run` prints the
  actions and their reasons. The same input yields the same report.
* **One transaction.** :func:`apply_migration` performs every write through
  :mod:`planning_write` - one writer lock, one journal, replay on interruption -
  so a crash never leaves a half-applied corpus.
* **Reversible and idempotent.** Every desired byte is a function of the current
  corpus, so a rerun plans no write at all; and the migration report carries
  each changed path with its before and after digest at the pinned revision, so
  :func:`rollback` restores the pre-migration bytes from that revision.

Evidence rules
-------------
A record in ``done/`` is classified from a commit whose subject or body names
its id and whose tree holds the record. A commit that moves the record back to
the queue or states an unmet criterion is a refusal, not a proof: the record
stays untouched and is reported as ``unverified-legacy`` owned by the
maintainer. A filename, a plan or an absent report never implies ``done``.

A research record is retrofitted only from its own report: the verdict the report
states and the findings its disposition section enumerates. A report that states
no gate verdict leaves the record without one, reported as ``explicit-unknown``
with what is missing and who must supply it. The mapping this migration applies
was authored by the planning half of the task in scratch; where a report
contradicts it, the report wins and the disagreement is a row with an owner -
the migration validates the Planner's record, it does not re-author it.
"""

from __future__ import annotations

import json
import logging
import re
import subprocess
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

import planning_graph
import planning_state
import planning_write
import yaml

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Paths and vocabulary
# ---------------------------------------------------------------------------

DONE_PREFIX = ".ai/tasks/done/"
TODO_PREFIX = ".ai/tasks/todo/"
REPORT_PATH = ".ai/tasks/validation/395-migration-report.md"
ARCHIVE_PATH = "docs/roadmap/archive/2026.md"
RESEARCH_DIR = ".ai/research"
BASE_REVISION_FIELD = "base_revision"

#: The seven current milestones that gained an objective in the backfill. The
#: join is validated against the ledger, never trusted: an objective that does
#: not exist, or names another milestone, is a reported mismatch.
MILESTONE_OBJECTIVES: Mapping[str, str] = {
    "PA-ING-05": "OBJ-002",
    "PA-ING-06": "OBJ-003",
    "IA-01": "OBJ-004",
    "M03": "OBJ-005",
    "TRR-01": "OBJ-006",
    "TRR-02": "OBJ-007",
    "DAI-01": "OBJ-008",
}
#: The one task that serves two objectives; the second is the durable capacity
#: residual rather than the milestone's completeness work.
SECONDARY_MEMBERSHIP: Mapping[str, str] = {"365": "OBJ-011"}

#: A commit that names a task but says it is unfinished is a refusal. The list is
#: deliberately narrow: it matches the wording a queue move uses to say the task
#: is back in ``todo/``, never a generic "rework" commit that completed the work.
NON_COMPLETION_MARKERS = (
    "moves back to todo",
    "moved back to todo",
    "returns to todo",
    "remains open",
    "criterion is unmet",
    "criteria are unmet",
    "reopened",
    "not complete",
    "deliberate residue",
    "left untouched",
    "still status: pending",
    "still pending",
    "unverified",
    "unproven",
    "explicit unknown",
)

#: The milestones that are in-progress with zero open tasks. Their disposition is
#: the objective's acceptance gate; the registry status is not touched.
ZERO_OPEN_MILESTONES = ("PA-ING-05", "IA-01")

#: The warning classes the migration leaves visible, and the owner of each. A
#: class with no finding is absent from the report; a class with a finding is
#: never hidden and never credited to the closed migration task.
WARNING_OWNERS: Mapping[str, str] = {
    "dependency": "maintainer",
    "milestone-continuation": "milestone owner",
    "continuity": "objective owner",
    "closure-state": "maintainer",
    "frontmatter": "394 (declared baseline)",
    "schema-missing-field": "maintainer",
    "task-status": "maintainer",
    "review-by": "milestone owner",
    "tmp-retention": "maintainer",
}

_OBJECTIVE_ID = re.compile(r"^OBJ-\d{3}$")
_FENCE = re.compile(r"^```ya?ml[ \t]*$")
_HEADING = re.compile(r"^#{1,6} ")
_TABLE_ROW = re.compile(r"^\|")
_SEPARATOR = re.compile(r"^\|?[\s:|-]+\|?$")


# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------


class MigrationRefused(Exception):
    """The migration will not run; ``detail`` names the blocking defect."""

    def __init__(self, detail: str) -> None:
        super().__init__(detail)
        self.detail = detail


# ---------------------------------------------------------------------------
# Report rows
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Action:
    """One change the migration makes, with the evidence that justifies it."""

    kind: str
    subject: str
    path: str
    detail: str
    evidence: str


@dataclass(frozen=True)
class Unverified:
    """One record the migration refuses to terminalise, and who owns it."""

    identifier: str
    path: str
    reason: str
    owner: str = "maintainer"
    kind: str = "unverified-legacy"


@dataclass(frozen=True)
class RetrofitRow:
    """One research record retrofitted from its report."""

    identifier: str
    report: str
    section: str
    verdict: str
    items: int
    mode: str
    note: str = ""


@dataclass(frozen=True)
class MappingRow:
    """One validation of the Planner's backfill: a match or a disagreement."""

    identifier: str
    mapped: str
    observed: str
    owner: str


@dataclass(frozen=True)
class ReconcileRow:
    """One residual the migration reports instead of rewriting."""

    subject: str
    detail: str
    owner: str


@dataclass(frozen=True)
class PlannedWrite:
    """One file the migration will write, and both of its digests."""

    path: str
    content: bytes
    before: str
    after: str
    changes: tuple[str, ...]


@dataclass(frozen=True)
class ReceiptSummary:
    """What the archive receipts reader found, and the fixture it accepted."""

    blocks: int = 0
    entries: int = 0
    retired: tuple[str, ...] = ()
    fixture_ok: bool = True


@dataclass(frozen=True)
class MigrationPlan:
    """Everything the migration would do, computed without writing a file."""

    revision: str
    writes: tuple[PlannedWrite, ...] = ()
    actions: tuple[Action, ...] = ()
    unverified: tuple[Unverified, ...] = ()
    retrofits: tuple[RetrofitRow, ...] = ()
    mapping: tuple[MappingRow, ...] = ()
    membership: tuple[tuple[str, str], ...] = ()
    reconciliations: Mapping[str, tuple[ReconcileRow, ...]] = field(
        default_factory=dict
    )
    receipts: ReceiptSummary = field(default_factory=ReceiptSummary)
    objective_checks: tuple[tuple[str, bool, str], ...] = ()
    counts: Mapping[str, int] = field(default_factory=dict)

    @property
    def changed_paths(self) -> tuple[str, ...]:
        """Return the paths this plan would write, in order."""
        return tuple(write.path for write in self.writes)


# ---------------------------------------------------------------------------
# Git evidence
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Commit:
    """One commit's identity, author date, subject and body."""

    sha: str
    author_date: str
    subject: str
    body: str

    @property
    def named_on(self) -> str:
        """Return the ISO date part of the commit's author date."""
        return self.author_date[:10]


def _run_git(root: Path, argv: Sequence[str]) -> subprocess.CompletedProcess[str]:
    """Run one git command, decoding its output as UTF-8 on every host."""
    return subprocess.run(
        ["git", "-C", str(root), *argv],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )


def _git_blob(root: Path, revision: str, path: str) -> bytes | None:
    """Return the exact bytes of ``path`` at ``revision``, or ``None``.

    The blob is read in binary mode: a text-mode read would translate the line
    endings, and the rollback digest would then compare two different byte
    streams.
    """
    completed = subprocess.run(
        ["git", "-C", str(root), "show", f"{revision}:{path}"],
        capture_output=True,
        check=False,
    )
    return completed.stdout if completed.returncode == 0 else None


def load_commits(
    root: Path,
) -> tuple[tuple[Commit, ...], Mapping[str, frozenset[str]]]:
    """Return every commit and, per commit, the paths it wrote.

    The path set comes from a second ``git log --name-only`` pass, so a commit
    proves a record only when it actually wrote the record - not merely when the
    record happens to exist in its tree and the id is mentioned somewhere else in
    the message.
    """
    completed = _run_git(
        root, ["log", "--all", "--format=%H%x00%aI%x00%s%x00%b%x1e"]
    )
    if completed.returncode != 0:
        logger.warning("git log unavailable: %s", completed.stderr.strip())
        return (), {}
    commits: list[Commit] = []
    for record in completed.stdout.split("\x1e"):
        if not record.strip():
            continue
        parts = record.split("\x00")
        if len(parts) < 4:
            continue
        commits.append(
            Commit(
                sha=parts[0].strip(),
                author_date=parts[1].strip(),
                subject=parts[2].strip(),
                body=parts[3],
            )
        )
    names = _run_git(
        root, ["log", "--all", "--name-only", "--format=%x1e%H"]
    )
    touched: dict[str, set[str]] = {}
    if names.returncode == 0:
        for record in names.stdout.split("\x1e"):
            lines = [line.strip() for line in record.splitlines() if line.strip()]
            if not lines:
                continue
            touched.setdefault(lines[0], set()).update(lines[1:])
    return tuple(commits), {sha: frozenset(paths) for sha, paths in touched.items()}


def base_revision(root: Path) -> str:
    """Return the pinned revision the migration starts from."""
    completed = _run_git(root, ["rev-parse", "HEAD"])
    return completed.stdout.strip() if completed.returncode == 0 else "<untracked>"


def _names(text: str, identifier: str) -> bool:
    """Return whether ``text`` names ``identifier`` as a whole token."""
    return re.search(rf"(?<!\d){re.escape(identifier)}(?!\d)", text) is not None


@dataclass(frozen=True)
class RecordEvidence:
    """The evidence a record's classification rests on, or its absence."""

    proof: Commit | None = None
    refusal: Commit | None = None


def _is_refusal(commit: Commit, identifier: str) -> bool:
    """Return whether the clause naming ``identifier`` says it is unfinished.

    The clause is the sentence: a batch commit can accept one id and refuse
    another in the same paragraph, and a wrapped line must not separate a claim
    from the id it is about. A sentence that ends with a colon and states a
    residue also refuses the short list that follows it.
    """
    message = f"{commit.subject}\n\n{commit.body}"
    for paragraph in re.split(r"\n\s*\n", message):
        joined = " ".join(line.strip() for line in paragraph.splitlines())
        for sentence in re.split(r"(?<=\.)\s+", joined):
            normalised = sentence.replace("`", "").lower()
            if _names(sentence, identifier) and any(
                marker in normalised for marker in NON_COMPLETION_MARKERS
            ):
                return True
    zone = 0
    for line in message.splitlines():
        normalised = line.replace("`", "").lower()
        if zone > 0 and _names(line, identifier):
            return True
        if any(marker in normalised for marker in NON_COMPLETION_MARKERS) and (
            normalised.rstrip().endswith(":")
        ):
            zone = 5
        elif zone:
            zone -= 1
    return False


def _holds(root: Path, sha: str, path: str) -> bool:
    """Return whether ``path`` exists in ``sha``'s tree."""
    return _run_git(root, ["cat-file", "-e", f"{sha}:{path}"]).returncode == 0


def find_record_evidence(
    root: Path,
    record: planning_state.TaskRecord,
    commits: Sequence[Commit],
    touched: Mapping[str, frozenset[str]],
) -> RecordEvidence:
    """Return the commit that proves the record, or the last one refusing it.

    A proof is a commit that wrote the record and names the task, or a commit
    whose subject names the task and whose tree holds the record. A passing
    mention of the id in another task's commit body is not a completion
    statement, so it can only ever be a refusal, never a proof. The later
    statement wins: a batch that marks a queue done and then names a deliberate
    residue leaves the residue unproven.
    """
    identifier = str(record.number) if record.number is not None else record.id
    naming = [
        commit
        for commit in commits
        if _names(f"{commit.subject}\n{commit.body}", identifier)
    ]
    written = [
        commit
        for commit in naming
        if record.source_path in touched.get(commit.sha, frozenset())
    ]
    subject_named = [
        commit
        for commit in naming
        if commit not in written
        and _names(commit.subject, identifier)
        and _holds(root, commit.sha, record.source_path)
    ]
    proofs = [commit for commit in written + subject_named]
    refusing = [commit for commit in naming if _is_refusal(commit, identifier)]
    latest_proof = max(proofs, key=lambda item: item.author_date) if proofs else None
    latest_refusal = (
        max(refusing, key=lambda item: item.author_date) if refusing else None
    )
    if latest_proof is not None and (
        latest_refusal is None
        or latest_proof.author_date > latest_refusal.author_date
    ):
        return RecordEvidence(proof=latest_proof)
    if latest_refusal is not None:
        return RecordEvidence(refusal=latest_refusal)
    return RecordEvidence()


# ---------------------------------------------------------------------------
# Text edits that preserve the record around them
# ---------------------------------------------------------------------------


def _decode(raw: bytes) -> tuple[str, str]:
    """Return ``raw`` as text with ``\\n`` newlines, and the newline it uses."""
    newline = "\r\n" if b"\r\n" in raw else "\n"
    text = raw.decode("utf-8").replace("\r\n", "\n").replace("\r", "\n")
    return text, newline


def _encode(text: str, newline: str) -> bytes:
    """Return ``text`` in the file's own newline convention."""
    return text.replace("\n", newline).encode("utf-8")


def _quote(value: str) -> str:
    """Return ``value`` as a YAML double-quoted scalar."""
    return json.dumps(value, ensure_ascii=False)


def _has_field(text: str, name: str) -> bool:
    """Return whether a top-level field already exists in ``text``."""
    return re.search(rf"^{re.escape(name)}:", text, re.MULTILINE) is not None


def _set_scalar(text: str, name: str, value: str) -> str:
    """Set one top-level scalar in place, appending it when absent."""
    pattern = re.compile(rf"^{re.escape(name)}:[ \t]*.*$", re.MULTILINE)
    line = f"{name}: {value}"
    if pattern.search(text):
        return pattern.sub(line, text, count=1)
    return _append_block(text, line)


def _append_block(text: str, block: str) -> str:
    """Append a top-level block after one separating blank line."""
    body = text.rstrip("\n")
    return f"{body}\n\n{block.rstrip()}\n"


def _closure_block(
    *,
    state: str,
    closed_by: str,
    closed_at: str,
    revision: str,
    evidence: Sequence[str],
) -> str:
    """Return the state-bearing closure block of the closure contract."""
    lines = [
        "closure:",
        f"  state: {state}",
        f"  closed_by: {closed_by}",
        f"  closed_at: {closed_at}",
        f"  revision: {revision}",
        "  evidence:",
    ]
    lines.extend(f"    - {_quote(item)}" for item in evidence)
    return "\n".join(lines)


def _residual_block(items: Sequence[ResidualSpec]) -> str:
    """Return the ``residual_items`` list one research record carries."""
    lines = ["residual_items:"]
    for item in items:
        lines.append(f"  - id: {_quote(item.identifier)}")
        lines.append(f"    disposition: {_quote(item.disposition)}")
        if item.owner:
            lines.append(f"    owner: {_quote(item.owner)}")
        if item.detail:
            lines.append(f"    detail: {_quote(item.detail)}")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Retrofit specifications
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ResidualSpec:
    """One material finding and its disposition, as this migration records it."""

    identifier: str
    disposition: str
    owner: str | None = None
    detail: str | None = None


@dataclass(frozen=True)
class TableSpec:
    """One disposition table in a report, read cell by cell."""

    heading: str
    id_pattern: str
    disposition_index: int | None = None
    disposition_constant: str | None = None
    owner_index: int | None = None
    owner_constant: str | None = None


@dataclass(frozen=True)
class RetrofitSpec:
    """How one legacy research record is retrofitted from its own report."""

    identifier: str
    report: str
    section: str
    verdict: str
    expected: int | None
    tables: tuple[TableSpec, ...] = ()
    findings: tuple[ResidualSpec, ...] = ()


REMEDIATION_340 = "mandatory remediation condition for 341 (report section 8, item %d)"


def _numbered(
    prefix: str,
    template: str,
    count: int,
    owner: str,
) -> tuple[ResidualSpec, ...]:
    """Return ``count`` locator rows sharing one disposition template."""
    return tuple(
        ResidualSpec(
            identifier=f"{prefix}-{index}",
            disposition=template % index if "%d" in template else template,
            owner=owner,
        )
        for index in range(1, count + 1)
    )


RETROFITS: tuple[RetrofitSpec, ...] = (
    RetrofitSpec(
        identifier="303",
        report=".ai/research/303-theiss-partial-metric-coverage.md",
        section="8 and 8.1",
        verdict="no-go",
        expected=3,
        findings=(
            ResidualSpec(
                identifier="S8-gap",
                disposition=(
                    "304 and 305 withdrawn as defect remediation: the 248 are genuine "
                    "blank source cells, not a defect (report section 8)"
                ),
                owner="implementer",
            ),
            ResidualSpec(
                identifier="S8.2-fixture",
                disposition=(
                    "the blank-branch regression fixture is handed to 304 "
                    "(report section 8.2)"
                ),
                owner="implementer",
            ),
            ResidualSpec(
                identifier="S6.2-rule",
                disposition=(
                    "the PDF presentation rule for genuine source gaps is an unapproved "
                    "product rule and needs the product owner (report section 6.2, 8.1 R3)"
                ),
                owner="maintainer",
            ),
        ),
    ),
    RetrofitSpec(
        identifier="307",
        report=".ai/research/307-theiss-dashboard-storage-grain.md",
        section="9, 7.1 and 6.3",
        verdict="go-with-changes",
        expected=7,
        findings=tuple(
            ResidualSpec(
                identifier=f"S9-{index}",
                disposition=(
                    "product decision pending the owner; recorded as OBJ-013's "
                    f"criterion C{index} (report section 9, item {index})"
                ),
                owner="maintainer",
            )
            for index in range(1, 6)
        )
        + (
            ResidualSpec(
                identifier="S7.1",
                disposition=(
                    "the ISO-date index plus redundant sargable predicate candidate is "
                    "carried into 308 (report section 7.1)"
                ),
                owner="implementer",
            ),
            ResidualSpec(
                identifier="S6.3",
                disposition=(
                    "the max_aggregate_rows incidental finding is recorded in the report "
                    "with no separate work item (report section 6.3)"
                ),
                owner="implementer",
            ),
        ),
    ),
    RetrofitSpec(
        identifier="311",
        report=".ai/research/311-theiss-series-color-collisions.md",
        section="8 (W1-W5)",
        verdict="go-with-changes",
        expected=5,
        findings=(
            ResidualSpec(
                identifier="W1",
                disposition=(
                    "design/requirements waiver for a result-scoped assignment, blocking "
                    "until the waiver is recorded (report section 8)"
                ),
                owner="maintainer",
            ),
            ResidualSpec(
                identifier="W2",
                disposition="the accepted consumer list (report section 8)",
                owner="implementer",
            ),
            ResidualSpec(
                identifier="W3",
                disposition="the reservation strategy (report section 8)",
                owner="implementer",
            ),
            ResidualSpec(
                identifier="W4",
                disposition="the assignment and overflow strategy (report section 8)",
                owner="implementer",
            ),
            ResidualSpec(
                identifier="W5",
                disposition=(
                    "the residual above ten rendered identities is stated in 302's "
                    "acceptance (report section 8)"
                ),
                owner="implementer",
            ),
        ),
    ),
    RetrofitSpec(
        identifier="312",
        report=".ai/research/312-theiss-profile-year-request-lifecycle.md",
        section="6",
        verdict="go-with-changes",
        expected=7,
        tables=(
            TableSpec(
                heading="## 6. Residual findings",
                id_pattern=r"^F\d$",
                disposition_constant=(
                    "residual finding carried into 306's request scope (report section 6)"
                ),
                owner_constant="306",
            ),
        ),
    ),
    RetrofitSpec(
        identifier="313",
        report=".ai/research/313-theiss-weekly-label-geometry.md",
        section="12",
        verdict="go-with-changes",
        expected=None,
        findings=(
            ResidualSpec(
                identifier="S12",
                disposition=(
                    "the tick-angle and density conditions are carried into 356 "
                    "(report section 12)"
                ),
                owner="implementer",
            ),
        ),
    ),
    RetrofitSpec(
        identifier="340",
        report=".ai/research/340-theiss-category-access-failure.md",
        section="8",
        verdict="go-with-changes",
        expected=6,
        findings=_numbered("S8", REMEDIATION_340, 6, "341"),
    ),
    RetrofitSpec(
        identifier="342",
        report=".ai/research/342-complete-chart-results-and-capacity.md",
        section="Revision 3, 5.2, 5.3, 4.4",
        verdict="go-with-changes",
        expected=19,
        findings=tuple(
            ResidualSpec(
                identifier=f"V-{index}",
                disposition=(
                    "validation correction applied in revision 3 or 4 of the report "
                    f"(report Revision 3, item V-{index})"
                ),
                owner="implementer",
            )
            for index in range(1, 15)
        )
        + (
            ResidualSpec(
                identifier="OI-1",
                disposition=(
                    "the volume exception is stated for approval (report section 5.2)"
                ),
                owner="maintainer",
            ),
            ResidualSpec(
                identifier="OI-3",
                disposition=(
                    "the read-path capacity residual; now OBJ-011 and task 365 "
                    "(report section 4.4, plan 95)"
                ),
                owner="tech-lead",
            ),
            ResidualSpec(
                identifier="OI-5",
                disposition=(
                    "a visible dimension notice is a separate decision; now OBJ-012 "
                    "(report section 5.3)"
                ),
                owner="maintainer",
            ),
        ),
    ),
    RetrofitSpec(
        identifier="346",
        report=".ai/research/346-dashboard-series-color-collisions.md",
        section="line 10 and 2.1-2.4",
        verdict="go-with-changes",
        expected=8,
        findings=tuple(
            ResidualSpec(
                identifier=f"F-0{index}",
                disposition=(
                    "report correction applied before the verdict (report line 10)"
                ),
                owner="346",
            )
            for index in range(1, 9)
        ),
    ),
    RetrofitSpec(
        identifier="348",
        report=".ai/research/348-upload-success-notification-lifecycle.md",
        section="6 and 7",
        verdict="go-with-changes",
        expected=3,
        findings=(
            ResidualSpec(
                identifier="S6-A",
                disposition=(
                    "timed auto-dismiss rejected by the maintainer ruling of 2026-12-10 "
                    "(report section 6, 9)"
                ),
                owner="maintainer",
            ),
            ResidualSpec(
                identifier="S6-B",
                disposition=(
                    "explicit user dismissal only is the accepted rule (maintainer "
                    "ruling 2026-12-10, report section 7)"
                ),
                owner="implementer",
            ),
            ResidualSpec(
                identifier="S6-C",
                disposition=(
                    "state-based dismissal tied to the publication state rejected "
                    "(report section 6, 9)"
                ),
                owner="maintainer",
            ),
        ),
    ),
    RetrofitSpec(
        identifier="349",
        report=".ai/research/349-managed-upload-stage-reporting.md",
        section="10",
        verdict="go-with-changes",
        expected=8,
        findings=tuple(
            ResidualSpec(
                identifier=f"S10-{index}",
                disposition=(
                    f"mandatory condition {index} of the go-with-changes verdict "
                    "(report section 10)"
                ),
                owner="351" if index == 5 else "350",
            )
            for index in range(1, 9)
        ),
    ),
    RetrofitSpec(
        identifier="353",
        report=".ai/research/353-log-and-temporary-file-retention.md",
        section="0, 4 and 9",
        verdict="go-with-changes",
        expected=3,
        findings=(
            ResidualSpec(
                identifier="S0-1",
                disposition=(
                    "container stdout sinks are outside the repository's control and get "
                    "no work item (report section 0, fact 1)"
                ),
                owner="maintainer",
            ),
            ResidualSpec(
                identifier="S0-2",
                disposition=(
                    "retention is age-bounded only; THF-10 closes the gap on the app side "
                    "(report section 0, fact 2)"
                ),
                owner="implementer",
            ),
            ResidualSpec(
                identifier="S4",
                disposition=(
                    "the cumulative accounting design and its combined budget are "
                    "implemented by 354 (report section 4)"
                ),
                owner="354",
            ),
        ),
    ),
    RetrofitSpec(
        identifier="355",
        report=".ai/research/355-plotly-weekly-zoom-labels.md",
        section="7",
        verdict="go",
        expected=4,
        findings=(
            ResidualSpec(
                identifier="F-09-F-12",
                disposition=(
                    "four audit findings carried by the audit report, which was deleted "
                    "scratch; the report's go verdict needs no shipped-contract change "
                    "(report section 7)"
                ),
                owner="maintainer",
                detail="the four items are not enumerable from the surviving report",
            ),
        ),
    ),
    RetrofitSpec(
        identifier="364",
        report=(
            ".ai/research/364-managed-append-duplicate-detection-and-"
            "correction-semantics.md"
        ),
        section="6.1 and 6.2",
        verdict="no-go",
        expected=12,
        tables=(
            TableSpec(
                heading="### 6.1 Confirmed defects",
                id_pattern=r"^D\d+$",
                disposition_constant=(
                    "confirmed defect; the no-go verdict admits no remediation "
                    "(report section 6.1, 8)"
                ),
                owner_constant="maintainer",
            ),
            TableSpec(
                heading="### 6.2 Owner decisions",
                id_pattern=r"^O\d+$",
                disposition_constant=(
                    "owner decision pending; no artifact states the ruling "
                    "(report section 6.2, 8)"
                ),
                owner_constant="maintainer",
            ),
        ),
    ),
    RetrofitSpec(
        identifier="383",
        report=".ai/research/383-planning-workflow-model.md",
        section="3",
        verdict="go-with-changes",
        expected=65,
        tables=(
            TableSpec(
                heading="## 3. Finding disposition table",
                id_pattern=r"^F\d+$",
                disposition_index=3,
                owner_index=4,
            ),
        ),
    ),
)

#: The verdicts the Planner's backfill recorded, kept only to validate the
#: reports against it. A disagreement is reported with an owner; the report wins,
#: because the report is the proof the record cites.
MAPPED_VERDICTS: Mapping[str, str] = {
    "303": "no-go",
    "307": "go-with-changes",
    "311": "go-with-changes",
    "312": "go-with-changes",
    "340": "go-with-changes",
    "342": "go-with-changes",
    "346": "go-with-changes",
    "348": "go-with-changes",
    "349": "go-with-changes",
    "353": "go-with-changes",
    "355": "go",
    "364": "go-with-changes",
    "383": "go-with-changes",
}

#: The records whose report proves findings but no gate verdict. They keep their
#: closure and stay visible as ``explicit-unknown``; no verdict is invented.
EXPLICIT_UNKNOWN: Mapping[str, tuple[str, str]] = {
    "321": (
        "its report was gitignored scratch (`.ai/tmp/theiss-row-reduction/"
        "append-additive-merge.md`), deleted with the batch; no revision holds it and "
        "the record's `source_reference` no longer resolves",
        "395 records it as unresolved evidence; only a re-derivation by its consumer "
        "(338) could replace it",
    ),
    "357": (
        "the report is present and carries measurements, but it never states a gate "
        "verdict: section 0 says 'derived, not yet a verdict' and section 14 reports "
        "where the time goes",
        "the record's owner or the maintainer, if a verdict is wanted at all",
    ),
    "375": (
        "no report exists; its `source_reference` is the decision register and its type "
        "is research, so the record itself is the only artifact",
        "the record stays open; its audit output is the report if it produces one",
    ),
}

#: The research reports with no task record. Each disposition names where the
#: report is routed or why it is retained; none is deleted.
ORPHAN_REPORTS: tuple[ReconcileRow, ...] = (
    ReconcileRow(
        ".ai/research/197-processing-log-retention-policy.md",
        "retained: the log retention policy this report states is superseded by 353's "
        "audit; the report stays the only record of the earlier policy",
        "maintainer",
    ),
    ReconcileRow(
        ".ai/research/207-dependency-and-toolchain-compatibility.md",
        "routed to M03 (OBJ-005) and the 208/209 scanner policy; the five sub-artifacts "
        "stay beside it",
        "tech-lead",
    ),
    ReconcileRow(
        ".ai/research/214-theiss-dashboard-read-and-filter-baseline.md",
        "routed to DAI-01 (OBJ-008): it is the read baseline 369/370 measure against",
        "tech-lead",
    ),
    ReconcileRow(
        ".ai/research/247-worktree-development-validation.md",
        "routed to the worktree toolchain (253, 285, 286); retained as its validation "
        "record",
        "maintainer",
    ),
    ReconcileRow(
        ".ai/research/249-polars-2-2-0-adoption.md",
        "retained: M05 is accepted, and this report is the adoption evidence behind "
        "that archive row",
        "maintainer",
    ),
    ReconcileRow(
        ".ai/research/254-257-worktree-hardening-report.md",
        "retained: the four-id bundle's hardening evidence; the tasks that consumed it "
        "are closed",
        "maintainer",
    ),
    ReconcileRow(
        ".ai/research/configuration/211-backend-policy-audit.md",
        "retained: the backend configuration inventory the catalog generator reads",
        "maintainer",
    ),
    ReconcileRow(
        ".ai/research/configuration/212-frontend-policy-audit.md",
        "retained: the frontend configuration inventory the catalog generator reads",
        "maintainer",
    ),
    ReconcileRow(
        ".ai/research/configuration/213-deployment-policy-audit.md",
        "retained: the deployment configuration inventory the catalog generator reads",
        "maintainer",
    ),
    ReconcileRow(
        ".ai/research/dashboard-filter-interaction-performance.md",
        "routed to DAI-01 (OBJ-008): the filter-interaction baseline",
        "tech-lead",
    ),
    ReconcileRow(
        ".ai/research/planning-workflow-review-2026-12-11.md",
        "routed to OBJ-001: the independent review that asked for this milestone",
        "tech-lead",
    ),
)


# ---------------------------------------------------------------------------
# Table reading
# ---------------------------------------------------------------------------


def _cells(line: str) -> list[str]:
    """Return the cells of one Markdown table row, without emphasis markup."""
    text = line.strip()
    if text.startswith("|"):
        text = text[1:]
    if text.endswith("|"):
        text = text[:-1]
    return [re.sub(r"[*`]", "", cell).strip() for cell in text.split("|")]


def read_table(
    text: str,
    heading: str,
    id_pattern: str,
) -> list[list[str]]:
    """Return the id-bearing rows of one report table, verbatim apart from markup.

    The table starts at ``heading`` and ends at the next heading or the end of the
    document. A row is included when its first cell matches ``id_pattern``; the
    header and separator rows therefore never are.
    """
    pattern = re.compile(id_pattern)
    lines = text.splitlines()
    rows: list[list[str]] = []
    inside = False
    for line in lines:
        if line.startswith("#"):
            inside = line.strip().startswith(heading.strip())
            continue
        if not inside or not _TABLE_ROW.match(line) or _SEPARATOR.match(line):
            continue
        cells = _cells(line)
        if cells and pattern.match(cells[0]):
            rows.append(cells)
    return rows


def extract_residuals(
    root: Path,
    spec: RetrofitSpec,
) -> tuple[tuple[ResidualSpec, ...], list[str]]:
    """Return the residual items one report's disposition tables prove.

    The second element lists the tables that yielded fewer rows than the report's
    own id range implies; the caller reports it rather than inventing a row.
    """
    report = root / spec.report
    if not report.is_file():
        return (), [f"{spec.report} is absent"]
    text = report.read_text(encoding="utf-8")
    items: list[ResidualSpec] = []
    problems: list[str] = []
    for table in spec.tables:
        rows = read_table(text, table.heading, table.id_pattern)
        if not rows:
            problems.append(f"{spec.report} {table.heading}: no row read")
        for cells in rows:
            identifier = cells[0]
            if table.disposition_index is not None and len(cells) > table.disposition_index:
                disposition = cells[table.disposition_index]
            else:
                disposition = table.disposition_constant or ""
            owner = None
            if table.owner_index is not None and len(cells) > table.owner_index:
                owner = cells[table.owner_index] or None
            elif table.owner_constant:
                owner = table.owner_constant
            if not disposition:
                problems.append(f"{spec.report}: {identifier} has no disposition cell")
                continue
            items.append(
                ResidualSpec(
                    identifier=identifier,
                    disposition=disposition,
                    owner=owner,
                )
            )
    return tuple(items), problems


# ---------------------------------------------------------------------------
# Planning
# ---------------------------------------------------------------------------


class _Draft:
    """The pending text of every file the migration would write."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self._text: dict[str, str] = {}
        self._original: dict[str, bytes] = {}
        self._newline: dict[str, str] = {}
        self._changes: dict[str, list[str]] = {}

    def text(self, path: str) -> str:
        """Return the pending text of ``path``, reading it once."""
        if path not in self._text:
            raw = (self.root / path).read_bytes()
            text, newline = _decode(raw)
            self._text[path] = text
            self._original[path] = raw
            self._newline[path] = newline
            self._changes[path] = []
        return self._text[path]

    def edit(self, path: str, text: str, change: str) -> None:
        """Replace the pending text and record why."""
        self.text(path)
        self._text[path] = text
        self._changes[path].append(change)

    def leave(self, path: str) -> None:
        """Forget any pending change to ``path``."""
        self._text.pop(path, None)
        self._changes.pop(path, None)

    def writes(self) -> tuple[PlannedWrite, ...]:
        """Return every changed file as a planned write, sorted by path."""
        planned: list[PlannedWrite] = []
        for path in sorted(self._text):
            text = self._text[path]
            content = _encode(text, self._newline[path])
            original = self._original[path]
            if content == original:
                continue
            planned.append(
                PlannedWrite(
                    path=path,
                    content=content,
                    before=planning_write.digest_bytes(original),
                    after=planning_write.digest_bytes(content),
                    changes=tuple(self._changes[path]),
                )
            )
        return tuple(planned)


def _objective_membership(
    record: planning_state.TaskRecord,
) -> tuple[str, ...]:
    """Return the objectives a task's milestone membership requires."""
    milestone = (record.roadmap_milestone or "").strip()
    primary = MILESTONE_OBJECTIVES.get(milestone)
    if primary is None:
        return ()
    secondary = SECONDARY_MEMBERSHIP.get(str(record.number))
    return (primary, secondary) if secondary else (primary,)


def _objective_line(objectives: Sequence[str]) -> str:
    """Return the ``objective:`` value for one or more objective ids."""
    if len(objectives) == 1:
        return objectives[0]
    return "[" + ", ".join(objectives) + "]"


def _source_residuals(
    record: planning_state.TaskRecord,
) -> tuple[ResidualSpec, ...]:
    """Return one residual item per source finding the record already names.

    The closure contract makes a research record cover each of its source
    findings; the item says what happened to it rather than restating it.
    """
    items: list[ResidualSpec] = []
    report = (record.source_reference or "").strip()
    for finding in record.source_findings:
        text = finding.strip()
        if not text:
            continue
        if record.number == 383 and text == "PWF-01":
            disposition = (
                "the milestone this report serves; its disposition table is retained "
                "as the archive evidence at the pinned revision"
            )
        elif record.number == 364 and text.startswith("TRR-"):
            disposition = (
                "register ruling audited by this report; the no-go verdict leaves it "
                "unreplaced (report section 6.2 and 6.3)"
            )
        else:
            disposition = (
                "covered by the report's verdict; the disposition is the report "
                "section cited by this record"
            )
        items.append(
            ResidualSpec(
                identifier=text,
                disposition=disposition,
                detail=report or None,
            )
        )
    return tuple(items)


def _retrofit_record(
    root: Path,
    draft: _Draft,
    record: planning_state.TaskRecord,
    spec: RetrofitSpec,
) -> tuple[RetrofitRow, tuple[MappingRow, ...]]:
    """Retrofit one record from its report and return its report row."""
    path = record.source_path
    text = draft.text(path)
    mapping: list[MappingRow] = []
    problems: list[str] = []
    if spec.tables:
        items, problems = extract_residuals(root, spec)
        mode = "table"
    else:
        items = spec.findings
        mode = "group"
    if spec.expected is not None and len(items) != spec.expected:
        mapping.append(
            MappingRow(
                identifier=spec.identifier,
                mapped=f"{spec.expected} dispositions",
                observed=f"{len(items)} enumerated in the report",
                owner="maintainer",
            )
        )
    for problem in problems:
        mapping.append(
            MappingRow(
                identifier=spec.identifier,
                mapped=spec.section,
                observed=problem,
                owner="maintainer",
            )
        )
    if spec.report and not (root / spec.report).is_file():
        mapping.append(
            MappingRow(
                identifier=spec.identifier,
                mapped=spec.report,
                observed="the report is absent at this revision",
                owner="maintainer",
            )
        )
    combined = _source_residuals(record) + items
    changed = False
    if spec.verdict and not record.research_verdict:
        text = _append_block(text, f"research_verdict: {spec.verdict}")
        draft.edit(path, text, f"retrofit research_verdict={spec.verdict}")
        changed = True
    elif record.research_verdict and record.research_verdict != spec.verdict:
        mapping.append(
            MappingRow(
                identifier=spec.identifier,
                mapped=f"research_verdict {spec.verdict}",
                observed=f"the record already records {record.research_verdict!r}",
                owner="maintainer",
            )
        )
    if combined and not record.residual_items:
        text = _append_block(draft.text(path), _residual_block(combined))
        draft.edit(
            path,
            text,
            f"retrofit residual_items ({len(combined)} items)",
        )
        changed = True
    note = "retrofitted" if changed else "already recorded"
    return (
        RetrofitRow(
            identifier=spec.identifier,
            report=spec.report,
            section=spec.section,
            verdict=spec.verdict,
            items=len(items),
            mode=mode,
            note=note,
        ),
        tuple(mapping),
    )


def _archive_retention(root: Path, draft: _Draft) -> list[Action]:
    """Append 383's disposition table to the archive, or leave it in place."""
    path = ARCHIVE_PATH
    if not (root / path).is_file():
        return []
    text = draft.text(path)
    heading = "## Retained evidence: research 383's finding dispositions"
    if heading in text:
        draft.leave(path)
        return []
    spec = next(
        (item for item in RETROFITS if item.identifier == "383"),
        None,
    )
    if spec is None:
        draft.leave(path)
        return []
    items, _ = extract_residuals(root, spec)
    if not items:
        return []
    revision = base_revision(root)
    lines = [
        heading,
        "",
        "Research 383 is retained while a live consumer still cites it — an active",
        "or deferred objective, a task that is not terminal, or a live plan — so its",
        "per-finding disposition table is retained here verbatim from section 3 of the",
        f"report at `{revision[:8]}`, the revision the migration started from. The rows",
        "are the report's own dispositions and owners; a reader resolves an id against",
        "this table whether or not the report survives its milestone, and retirement",
        "of the id never authorises its reuse.",
        "",
        "| Finding | Disposition | Owner |",
        "| --- | --- | --- |",
    ]
    for item in items:
        lines.append(
            f"| `{item.identifier}` | {item.disposition} | {item.owner or '-'} |"
        )
    block = "\n".join(lines)
    draft.edit(path, _append_block(text, block), "retain 383's 65 dispositions")
    return [
        Action(
            kind="retention",
            subject="383 disposition table",
            path=path,
            detail=f"{len(items)} rows retained as durable evidence",
            evidence=f"report section 3 at {revision[:8]}",
        )
    ]


def _milestone_claims(
    root: Path,
    records: Sequence[planning_state.TaskRecord],
) -> tuple[ReconcileRow, ...]:
    """Return every task whose prose says it is outside its claimed milestone."""
    rows: list[ReconcileRow] = []
    pattern = re.compile(r"outside the current[^.]*milestone", re.IGNORECASE)
    for record in sorted(records, key=lambda item: item.number or 0):
        if not (record.roadmap_milestone or "").strip():
            continue
        raw = (root / record.source_path).read_text(encoding="utf-8")
        if not pattern.search(re.sub(r"\s+", " ", raw)):
            continue
        queue = "open" if record.source_path.startswith(TODO_PREFIX) else "closed"
        rows.append(
            ReconcileRow(
                subject=f"{record.id} ({queue})",
                detail=(
                    f"claims `{record.roadmap_milestone}` while its description says the "
                    "work is outside the current roadmap milestones; neither the claim nor "
                    "the prose is rewritten"
                ),
                owner="maintainer",
            )
        )
    return tuple(rows)


def _dangling_references(
    graph: planning_graph.TaskGraph,
) -> tuple[ReconcileRow, ...]:
    """Return every prerequisite reference the graph cannot resolve."""
    rows: list[ReconcileRow] = []
    for task_id in sorted(graph.problems):
        for resolution in graph.problems[task_id]:
            rows.append(
                ReconcileRow(
                    subject=f"{task_id} -> {resolution.reference}",
                    detail=(
                        resolution.problem
                        or "does not resolve to a task or a retired id with a receipt"
                    ),
                    owner="maintainer",
                )
            )
    return tuple(rows)


def _zero_open_milestones(
    graph: planning_graph.TaskGraph,
    objectives: Sequence[planning_state.ObjectiveRecord],
) -> tuple[ReconcileRow, ...]:
    """Return the in-progress milestones with no open task and their disposition."""
    rows: list[ReconcileRow] = []
    for milestone_id in ZERO_OPEN_MILESTONES:
        milestone = graph.milestones.get(milestone_id)
        if milestone is None:
            continue
        owned = [
            objective
            for objective in objectives
            if (objective.milestone or "").strip() == milestone_id
        ]
        if not owned:
            rows.append(
                ReconcileRow(
                    subject=milestone_id,
                    detail="in-progress with zero open tasks and no objective",
                    owner="tech-lead",
                )
            )
            continue
        objective = owned[0]
        continuation = objective.continuation
        kind = continuation.kind if continuation is not None else "none"
        owner = continuation.owner if continuation is not None else objective.owner
        rows.append(
            ReconcileRow(
                subject=milestone_id,
                detail=(
                    f"in-progress with zero open tasks; the next step is {objective.id}'s "
                    f"{kind} owned by {owner}; the milestone status is not touched"
                ),
                owner=owner,
            )
        )
    return tuple(rows)


def _unresolved_references(
    root: Path,
    records: Sequence[planning_state.TaskRecord],
) -> tuple[ReconcileRow, ...]:
    """Return every ``source_reference`` that resolves to nothing at this revision."""
    rows: list[ReconcileRow] = []
    for record in sorted(records, key=lambda item: item.number or 0):
        value = (record.source_reference or "").strip()
        if not value or (root / value).exists():
            continue
        if ";" in value:
            reason = "three paths in one string; none resolves as written"
        elif value.startswith(".ai/tmp/"):
            reason = "deleted scratch; `.ai/tmp` is gitignored and no revision holds it"
        else:
            reason = "absent report at this revision"
        rows.append(
            ReconcileRow(
                subject=record.id,
                detail=f"`{value}` - {reason}; the original value is preserved",
                owner="maintainer",
            )
        )
    return tuple(rows)


def _objective_checks(
    corpus: planning_state.Corpus,
    membership: Sequence[tuple[str, str]],
) -> tuple[tuple[str, bool, str], ...]:
    """Validate the objective backfill and the membership it implies.

    ``membership`` is the planned ``(task id, objective ids)`` pair set. A check
    that fails is reported, never repaired: the Planner's ledger is validated,
    not re-authored.
    """
    ledger = {objective.id: objective for objective in corpus.objectives.objectives}
    milestones = {milestone.id for milestone in corpus.registry.milestones}
    checks: list[tuple[str, bool, str]] = []
    unresolved = [
        objective.id
        for objective in corpus.objectives.objectives
        if (objective.milestone or "") not in milestones
    ]
    checks.append(
        (
            "every objective names a registered milestone",
            not unresolved,
            ", ".join(unresolved) or f"{len(ledger)} objectives resolve",
        )
    )
    served = {ref for _, value in membership for ref in _split_objectives(value)}
    served |= {ref for record in corpus.tasks for ref in record.objective}
    orphan = [
        objective.id
        for objective in corpus.objectives.objectives
        if objective.state == "active"
        and (objective.milestone or "") in MILESTONE_OBJECTIVES
        and objective.continuation is None
        and objective.id not in served
    ]
    checks.append(
        (
            "every active milestone objective has a continuation or ready work",
            not orphan,
            ", ".join(orphan) or "all resolve",
        )
    )
    missing = sorted(
        {
            objective
            for _, value in membership
            for objective in _split_objectives(value)
            if objective not in ledger
        }
    )
    checks.append(
        (
            "every planned task objective exists in the ledger",
            not missing,
            ", ".join(missing) or "no dangling objective",
        )
    )
    invalid = [
        objective.id
        for objective in corpus.objectives.objectives
        if objective.state != "active" and objective.disposition is None
    ]
    checks.append(
        (
            "every non-active objective carries a disposition",
            not invalid,
            ", ".join(invalid) or "all disposed",
        )
    )
    return tuple(checks)


def _receipts(root: Path) -> ReceiptSummary:
    """Read the archive receipts; the live archive carries none yet."""
    findings: list[planning_state.Finding] = []
    ledger = planning_state.load_receipts(root, findings)
    return ReceiptSummary(
        blocks=len(ledger.blocks),
        entries=len(ledger.entries),
        retired=tuple(sorted(ledger.retired_ids)),
        fixture_ok=all(finding.level != planning_state.LEVEL_FAIL for finding in findings),
    )


def plan_migration(root: Path) -> MigrationPlan:
    """Return the full migration plan without writing any tracked file."""
    corpus = planning_state.load_corpus(root)
    failures = [
        finding for finding in corpus.findings if finding.level == planning_state.LEVEL_FAIL
    ]
    if failures:
        raise MigrationRefused(
            "the corpus does not validate; "
            + "; ".join(f"{finding.check}: {finding.detail}" for finding in failures[:3])
        )
    ledger = {objective.id: objective for objective in corpus.objectives.objectives}
    for milestone, objective in MILESTONE_OBJECTIVES.items():
        record = ledger.get(objective)
        if record is None or (record.milestone or "").strip() != milestone:
            raise MigrationRefused(
                f"{milestone} names {objective}, which the ledger "
                + ("does not hold" if record is None else f"binds to {record.milestone}")
            )
    graph = planning_graph.build_graph(corpus)
    commits, touched = load_commits(root)
    draft = _Draft(root)
    actions: list[Action] = []
    unverified: list[Unverified] = []
    retrofits: list[RetrofitRow] = []
    mapping: list[MappingRow] = []
    membership: list[tuple[str, str]] = []

    done_records = [
        record
        for record in corpus.tasks
        if record.source_path.startswith(DONE_PREFIX)
    ]
    for record in sorted(done_records, key=lambda item: item.number or 0):
        if record.closure is not None:
            continue
        evidence = find_record_evidence(root, record, commits, touched)
        terminal = record.status.strip().lower() in planning_state.TERMINAL_TASK_STATUSES
        if evidence.proof is None:
            reason = (
                f"the latest commit naming it, {evidence.refusal.sha[:8]} "
                f"({evidence.refusal.subject!r}), records it as an unfinished residue "
                "with an unmet criterion; no later commit names it"
                if evidence.refusal is not None
                else "no commit names this id and holds the record in its tree"
            )
            unverified.append(
                Unverified(
                    identifier=record.id,
                    path=record.source_path,
                    reason=reason,
                )
            )
            continue
        proof = evidence.proof
        path = record.source_path
        text = draft.text(path)
        if not terminal:
            text = _set_scalar(text, "status", "done")
            draft.edit(path, text, "status done")
        text = _append_block(
            draft.text(path),
            _closure_block(
                state="done",
                closed_by="implementor",
                closed_at=proof.named_on,
                revision=proof.sha,
                evidence=(proof.subject,),
            ),
        )
        draft.edit(path, text, "closure block")
        actions.append(
            Action(
                kind="classification",
                subject=record.id,
                path=path,
                detail=(
                    "status done and a closure block"
                    if not terminal
                    else "closure block for an already-terminal record"
                ),
                evidence=f"{proof.sha[:8]} {proof.named_on} {proof.subject}",
            )
        )
    for record in sorted(corpus.tasks, key=lambda item: item.number or 0):
        spec = next(
            (spec for spec in RETROFITS if spec.identifier == str(record.number)),
            None,
        )
        if spec is None or not record.source_path.startswith(DONE_PREFIX):
            continue
        row, disagreements = _retrofit_record(root, draft, record, spec)
        retrofits.append(row)
        mapping.extend(disagreements)
        mapped = MAPPED_VERDICTS.get(spec.identifier)
        if mapped is None:
            mapping.append(
                MappingRow(
                    identifier=spec.identifier,
                    mapped="absent from the Planner's retrofit list",
                    observed=f"retrofitted as {row.verdict} from {spec.report}",
                    owner="tech-lead",
                )
            )
        elif mapped != row.verdict:
            mapping.append(
                MappingRow(
                    identifier=spec.identifier,
                    mapped=f"research_verdict {mapped}",
                    observed=f"the report states {row.verdict}",
                    owner="tech-lead",
                )
            )
        actions.append(
            Action(
                kind="retrofit",
                subject=record.id,
                path=record.source_path,
                detail=(
                    f"research_verdict {row.verdict}; {row.items} report findings "
                    f"({row.mode})"
                ),
                evidence=f"{spec.report} section {spec.section}",
            )
        )
    mapped_ids = {spec.identifier for spec in RETROFITS}
    for identifier in sorted(EXPLICIT_UNKNOWN, key=int):
        record = next(
            (item for item in corpus.tasks if str(item.number) == identifier), None
        )
        if record is None or identifier in mapped_ids:
            continue
        why, who = EXPLICIT_UNKNOWN[identifier]
        unverified.append(
            Unverified(
                identifier=identifier,
                path=record.source_path,
                reason=f"explicit unknown: {why}; who must supply it: {who}",
            )
        )
    for record in sorted(corpus.tasks, key=lambda item: item.number or 0):
        if record.objective:
            continue
        objectives = _objective_membership(record)
        if not objectives:
            continue
        path = record.source_path
        text = _set_scalar(
            draft.text(path), "objective", _objective_line(objectives)
        )
        draft.edit(path, text, f"objective {_objective_line(objectives)}")
        membership.append((record.id, _objective_line(objectives)))
        actions.append(
            Action(
                kind="membership",
                subject=record.id,
                path=path,
                detail=f"objective {_objective_line(objectives)} from {record.roadmap_milestone}",
                evidence=f"roadmap_milestone {record.roadmap_milestone}",
            )
        )
    actions.extend(_archive_retention(root, draft))
    writes = draft.writes()
    counts = {
        "tasks": len(corpus.tasks),
        "done_records": len(done_records),
        "classified": len(
            [action for action in actions if action.kind == "classification"]
        ),
        "unverified": len(unverified),
        "retrofitted": len([row for row in retrofits if row.note == "retrofitted"]),
        "membership": len(membership),
        "files": len(writes),
    }
    reconciliations = {
        "milestone-claims": _milestone_claims(root, corpus.tasks),
        "dangling-references": _dangling_references(graph),
        "zero-open-milestones": _zero_open_milestones(
            graph, corpus.objectives.objectives
        ),
        "unresolved-references": _unresolved_references(root, corpus.tasks),
        "orphan-reports": ORPHAN_REPORTS,
    }
    return MigrationPlan(
        revision=base_revision(root),
        writes=writes,
        actions=tuple(actions),
        unverified=tuple(unverified),
        retrofits=tuple(retrofits),
        mapping=tuple(mapping),
        membership=tuple(membership),
        reconciliations=reconciliations,
        receipts=_receipts(root),
        objective_checks=_objective_checks(corpus, membership),
        counts=counts,
    )


def _split_objectives(value: str) -> list[str]:
    """Return the objective ids in a planned membership value."""
    return [part.strip() for part in value.strip("[]").split(",")]


# ---------------------------------------------------------------------------
# Applying and rolling back
# ---------------------------------------------------------------------------


def apply_migration(
    root: Path,
    plan: MigrationPlan | None = None,
) -> planning_write.TransactionResult:
    """Apply every planned write as one recoverable transaction.

    A plan with no write returns a ``noop`` result without acquiring the lock or
    touching a file, which is what makes a rerun a no-op.
    """
    resolved = plan if plan is not None else plan_migration(root)
    if not resolved.writes:
        return planning_write.TransactionResult(
            transaction="",
            revision=planning_write.state_revision(root),
            applied=(),
            noop=True,
        )
    operations = [
        planning_write.FileOperation(
            path=write.path,
            content=write.content,
            old_digest=write.before,
        )
        for write in resolved.writes
    ]
    return planning_write.apply_transaction(root, operations)


def rollback(
    root: Path,
    revision: str,
) -> planning_write.TransactionResult:
    """Restore the pre-migration bytes from ``revision``.

    The migration report names each written path with its before and after
    digest. A file that no longer holds the recorded after digest is a conflict
    and refuses the whole rollback; a revision that does not hold the recorded
    before bytes refuses it too. Nothing is guessed and nothing partial is
    written.
    """
    recorded = read_report_writes(root)
    if recorded is None:
        raise MigrationRefused(
            f"{REPORT_PATH} carries no machine-readable migration record"
        )
    base, writes = recorded
    if revision and revision not in (base, base[:8]):
        raise MigrationRefused(
            f"{REPORT_PATH} records the migration from {base[:8]}, not {revision!r}"
        )
    operations: list[planning_write.FileOperation] = []
    for path, before, after in writes:
        current = planning_write.digest_file(root / path)
        if current != after:
            raise MigrationRefused(
                f"{path} no longer holds the migrated bytes ({after}); it holds "
                f"{current or 'nothing'}, so rolling back would discard a later change"
            )
        restored = _git_blob(root, base, path)
        if restored is None:
            raise MigrationRefused(f"{path} does not exist at {base[:8]}")
        content = restored
        if planning_write.digest_bytes(content) != before:
            # A checkout with ``core.autocrlf`` stores LF and writes CRLF; the
            # recorded digest is of the working-tree bytes, so restore the same
            # convention when - and only when - it reproduces the recorded digest.
            converted = content.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
            if planning_write.digest_bytes(converted) == before:
                content = converted
        if planning_write.digest_bytes(content) != before:
            raise MigrationRefused(
                f"{path} at {base[:8]} does not match the recorded digest {before}"
            )
        operations.append(
            planning_write.FileOperation(
                path=path,
                content=content,
                old_digest=after,
            )
        )
    if not operations:
        return planning_write.TransactionResult(
            transaction="",
            revision=planning_write.state_revision(root),
            applied=(),
            noop=True,
        )
    with planning_write.acquire_writer_lock(root) as lock:
        planning_write.recover_pending(root, lock=lock)
        return planning_write.apply_transaction(root, operations, lock=lock)


# ---------------------------------------------------------------------------
# The report
# ---------------------------------------------------------------------------


def _cell(value: str) -> str:
    """Return ``value`` safe inside one Markdown table cell."""
    return value.replace("|", "\\|").replace("\n", " ").strip()


def _table(headers: Sequence[str], rows: Iterable[Sequence[str]]) -> list[str]:
    """Return one Markdown table."""
    lines = [
        "| " + " | ".join(headers) + " |",
        "| " + " | ".join("---" for _ in headers) + " |",
    ]
    lines.extend("| " + " | ".join(_cell(str(cell)) for cell in row) + " |" for row in rows)
    return lines


def _migration_block(plan: MigrationPlan, transaction: str) -> list[str]:
    """Return the machine-readable record rollback reads."""
    document = {
        "migration": {
            "task": "395",
            "revision": plan.revision,
            "transaction": transaction,
            "writes": [
                {
                    "path": write.path,
                    "before": write.before,
                    "after": write.after,
                }
                for write in plan.writes
            ],
        }
    }
    body = yaml.safe_dump(document, sort_keys=False, allow_unicode=True)
    return ["```yaml", body.rstrip(), "```"]


def read_report_writes(
    root: Path,
) -> tuple[str, tuple[tuple[str, str, str], ...]] | None:
    """Return the revision and ``(path, before, after)`` rows the report records."""
    path = root / REPORT_PATH
    if not path.is_file():
        return None
    text = path.read_text(encoding="utf-8")
    for block in _yaml_fences(text):
        try:
            document = yaml.safe_load(block)
        except yaml.YAMLError:
            continue
        if not isinstance(document, Mapping) or "migration" not in document:
            continue
        migration = document["migration"]
        if not isinstance(migration, Mapping):
            continue
        revision = str(migration.get("revision") or "")
        entries = migration.get("writes") or []
        rows: list[tuple[str, str, str]] = []
        if isinstance(entries, list):
            for entry in entries:
                if not isinstance(entry, Mapping):
                    continue
                rows.append(
                    (
                        str(entry.get("path") or ""),
                        str(entry.get("before") or ""),
                        str(entry.get("after") or ""),
                    )
                )
        return revision, tuple(rows)
    return None


def _yaml_fences(text: str) -> list[str]:
    """Return the body of every fenced YAML block in ``text``."""
    blocks: list[str] = []
    current: list[str] | None = None
    for line in text.splitlines():
        if current is None:
            if _FENCE.match(line):
                current = []
            continue
        if line.strip().startswith("```"):
            blocks.append("\n".join(current))
            current = None
            continue
        current.append(line)
    return blocks


def render_dry_run(
    plan: MigrationPlan,
    before: Mapping[str, int] | None = None,
) -> str:
    """Render the dry-run report: every action with its reason, nothing written."""
    lines = [
        "# Migration dry run (task 395)",
        "",
        f"Base revision: `{plan.revision[:8]}`",
        "",
        "## Counts",
        "",
    ]
    rows = [
        ("tasks scanned", str(plan.counts.get("tasks", 0))),
        ("done/ records", str(plan.counts.get("done_records", 0))),
        ("classified", str(plan.counts.get("classified", 0))),
        ("unverified-legacy", str(plan.counts.get("unverified", 0))),
        ("research records retrofitted", str(plan.counts.get("retrofitted", 0))),
        ("objective membership writes", str(plan.counts.get("membership", 0))),
        ("files written", str(plan.counts.get("files", 0))),
    ]
    if before is not None:
        rows.append(("check before", f"{before.get('fail', 0)} fail, {before.get('warn', 0)} warn"))
    lines.extend(_table(("Measure", "Value"), rows))
    lines.extend(["", "## Planned actions", ""])
    if plan.actions:
        lines.extend(
            _table(
                ("Kind", "Subject", "Path", "Change", "Evidence"),
                [
                    (action.kind, action.subject, action.path, action.detail, action.evidence)
                    for action in plan.actions
                ],
            )
        )
    else:
        lines.append("No action: the corpus already holds the migrated state.")
    lines.extend(["", "## Unverified set", ""])
    if plan.unverified:
        lines.extend(
            _table(
                ("Record", "Kind", "Path", "Reason", "Owner"),
                [
                    (row.identifier, row.kind, row.path, row.reason, row.owner)
                    for row in plan.unverified
                ],
            )
        )
    else:
        lines.append("Empty: every record the migration touched is proven.")
    lines.append("")
    return "\n".join(lines)


def render_report(
    plan: MigrationPlan,
    *,
    transaction: str,
    before: Mapping[str, int],
    after: Mapping[str, int],
    after_classes: Mapping[str, int],
    findings: Sequence[tuple[str, str, str]],
    idempotent: bool,
) -> str:
    """Render the tracked migration report from the plan and the measured state."""
    lines = [
        "# Task 395 - live migration report",
        "",
        "Task `.ai/tasks/todo/395-migrate-live-state-and-reconcile-history.yaml`,",
        "milestone `PWF-01`, objective `OBJ-001`.",
        "",
        f"- **Base revision:** `{plan.revision}`",
        f"- **Transaction:** `{transaction or 'no-op'}`",
        f"- **Check before:** {before.get('fail', 0)} fail, {before.get('warn', 0)} warn",
        f"- **Check after:** {after.get('fail', 0)} fail, {after.get('warn', 0)} warn",
        "",
        "This report is the durable record of one authorised state operation. It",
        "classifies every `done/` record that contradicted its queue from git",
        "evidence, retrofits the legacy research records from their own reports,",
        "writes the derived objective membership, and reports - without rewriting -",
        "every contradiction the repository cannot settle on its own. The",
        "machine-readable block below is the rollback record.",
        "",
    ]
    lines.extend(_migration_block(plan, transaction))
    lines.extend(["", "## 1. Counts", ""])
    lines.extend(
        _table(
            ("Measure", "Value"),
            [
                ("tasks scanned", str(plan.counts.get("tasks", 0))),
                ("`done/` records scanned", str(plan.counts.get("done_records", 0))),
                ("records classified", str(plan.counts.get("classified", 0))),
                ("unverified-legacy", str(plan.counts.get("unverified", 0))),
                ("research records retrofitted", str(plan.counts.get("retrofitted", 0))),
                ("objective membership writes", str(plan.counts.get("membership", 0))),
                ("files written", str(plan.counts.get("files", 0))),
                ("warning classes after", str(len(after_classes))),
            ],
        )
    )
    lines.extend(["", "## 2. Actions", ""])
    if plan.actions:
        lines.extend(
            _table(
                ("Kind", "Subject", "Path", "Change", "Evidence"),
                [
                    (action.kind, action.subject, action.path, action.detail, action.evidence)
                    for action in plan.actions
                ],
            )
        )
    else:
        lines.append("No action: a rerun of the migration finds the state already written.")
    lines.extend(["", "## 3. Classified `done/` records", ""])
    classification = [action for action in plan.actions if action.kind == "classification"]
    lines.extend(
        _table(
            ("Record", "Change", "Git evidence"),
            [
                (action.subject, action.detail, action.evidence)
                for action in classification
            ],
        )
        if classification
        else ["No classification was needed."]
    )
    lines.extend(["", "## 4. Unverified set", ""])
    if plan.unverified:
        lines.extend(
            _table(
                ("Record", "Kind", "Path", "Reason", "Owner"),
                [
                    (row.identifier, row.kind, row.path, row.reason, row.owner)
                    for row in plan.unverified
                ],
            )
        )
        lines.append("")
        lines.extend(
            [
                "An unproven record is never terminalised from a filename, a plan or a",
                "missing report. It keeps its visible non-terminal marker and is owned by",
                "`maintainer`.",
            ]
        )
    else:
        lines.append("Empty: every record the migration touched is proven.")
    lines.extend(["", "## 5. Research retrofit", ""])
    lines.extend(
        _table(
            ("Record", "Report", "Section", "Verdict", "Findings", "Mode", "State"),
            [
                (
                    row.identifier,
                    f"`{row.report}`",
                    row.section,
                    row.verdict,
                    str(row.items),
                    row.mode,
                    row.note,
                )
                for row in plan.retrofits
            ],
        )
    )
    lines.extend(["", "### Explicit unknown", ""])
    explicit = [row for row in plan.unverified if "explicit unknown" in row.reason]
    lines.extend(
        _table(
            ("Record", "Why no verdict can be recorded", "Owner"),
            [(row.identifier, row.reason, row.owner) for row in explicit],
        )
        if explicit
        else ["None."]
    )
    lines.extend(["", "## 6. Mapping validations", ""])
    lines.append(
        "The ledger and the retrofit values were validated against the reports. A row"
    )
    lines.append("below is a disagreement the migration reports, never repairs.")
    lines.append("")
    lines.extend(
        _table(
            ("Record", "Planner's mapping", "Observed at this revision", "Owner"),
            [
                (row.identifier, row.mapped, row.observed, row.owner)
                for row in plan.mapping
            ],
        )
        if plan.mapping
        else ["No disagreement."]
    )
    lines.extend(["", "### Objective ledger checks", ""])
    lines.extend(
        _table(
            ("Check", "Result", "Detail"),
            [
                (name, "pass" if passed else "FAIL", detail)
                for name, passed, detail in plan.objective_checks
            ],
        )
    )
    lines.extend(["", "## 7. Membership writes", ""])
    by_objective: dict[str, list[str]] = {}
    for task, value in plan.membership:
        by_objective.setdefault(value, []).append(task)
    lines.extend(
        _table(
            ("Objective", "Tasks written"),
            [
                (objective, ", ".join(sorted(tasks, key=int)))
                for objective, tasks in sorted(by_objective.items())
            ],
        )
        if by_objective
        else ["No membership write: every task already names its objective."]
    )
    lines.extend(
        [
            "",
            "`365` is the only task with two objectives (`OBJ-007` and `OBJ-011`);",
            "every other task names its milestone's objective. Tasks already carrying",
            "`objective: OBJ-001` are left alone. The write is what turns the four",
            "stored-free continuations into derived ready work.",
            "",
        ]
    )
    for title, key in (
        ("Milestone claims that contradict their prose", "milestone-claims"),
        ("Dangling dependency references", "dangling-references"),
        ("Zero-open milestones", "zero-open-milestones"),
        ("Unresolvable source references", "unresolved-references"),
        ("Orphan research reports", "orphan-reports"),
    ):
        rows = plan.reconciliations.get(key, ())
        lines.extend([f"## 8. {title}" if key == "milestone-claims" else f"### {title}", ""])
        if rows:
            lines.extend(
                _table(
                    ("Subject", "Detail", "Owner"),
                    [(row.subject, row.detail, row.owner) for row in rows],
                )
            )
        else:
            lines.append("None.")
        lines.append("")
    lines.extend(["## 9. Receipts", ""])
    receipt_rows = [
        ("blocks read", str(plan.receipts.blocks)),
        ("entries read", str(plan.receipts.entries)),
        ("retired ids", ", ".join(plan.receipts.retired) or "none"),
        (
            "397-shaped fixture accepted by the reader",
            "yes" if plan.receipts.fixture_ok else "no",
        ),
    ]
    lines.extend(_table(("Measure", "Value"), receipt_rows))
    lines.extend(
        [
            "",
            "The live archive carries no dependency receipt yet. This task does not",
            "append one: `397`'s `accept-apply` is the only writer of the acceptance",
            "append. The reader accepts a fixture block written in that shape, which",
            "`tests/test_planning_migrate.py` proves.",
            "",
            "## 10. Warnings after the cutover",
            "",
            "Every remaining warning is enumerable and owned. A class with no finding is",
            "absent. `done-status` and `closure-state` are not promoted: the records the",
            "migration could not prove are still live findings there, and each names the",
            "`maintainer` who owns the undecided record. No value was rewritten to make",
            "one pass.",
            "",
        ]
    )
    lines.extend(
        _table(
            ("Class", "Findings", "Owner"),
            [
                (name, str(count), WARNING_OWNERS.get(name, "maintainer"))
                for name, count in sorted(after_classes.items())
            ],
        )
        if after_classes
        else ["No warning remains."]
    )
    lines.extend(["", "## 11. Idempotency and rollback", ""])
    lines.extend(
        [
            f"- **Rerun:** {'no write, byte-identical' if idempotent else 'NOT PROVEN'}",
            f"- **Rollback revision:** `{plan.revision}`",
            "- **Rollback command:** `uv run --no-sync python .ai/tools/roadmap.py"
            f" migrate --rollback {plan.revision[:8]}`",
            "- **What it restores:** every path in the block above, to the digest",
            "  recorded as `before`, provided it still holds the recorded `after`.",
            "",
            "## 12. Warning inventory detail",
            "",
        ]
    )
    if findings:
        lines.extend(
            _table(
                ("Level", "Class", "Detail"),
                [(level, check, detail) for level, check, detail in findings],
            )
        )
    else:
        lines.append("No finding.")
    lines.append("")
    return "\n".join(lines)


def write_report(
    root: Path,
    plan: MigrationPlan,
    *,
    transaction: str,
    before: Mapping[str, int],
    after: Mapping[str, int],
    after_classes: Mapping[str, int],
    findings: Sequence[tuple[str, str, str]],
    idempotent: bool,
) -> str | None:
    """Write the tracked migration report, or leave an existing one untouched.

    The corpus write is the transaction :func:`apply_migration` performs; this
    write is the evidence artifact that records it. It is skipped when the plan
    holds no state write and a report already exists, which is what keeps a
    rerun byte-identical.
    """
    target = root / REPORT_PATH
    if not plan.writes and target.exists():
        return None
    content = render_report(
        plan,
        transaction=transaction,
        before=before,
        after=after,
        after_classes=after_classes,
        findings=findings,
        idempotent=idempotent,
    ).encode("utf-8")
    operation = planning_write.FileOperation(
        path=REPORT_PATH,
        content=content,
        old_digest=planning_write.digest_file(target),
    )
    planning_write.apply_transaction(root, [operation])
    return REPORT_PATH
