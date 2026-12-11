"""Documentation drift controls for the planning lane.

This module is the one implementation behind the documentation classes of
``roadmap.py check`` and behind the read-only ``roadmap.py docs-audit --due``
gate. It owns the GitHub anchor rule, the docs-wide link and anchor reader,
frontmatter and id integrity, the documentation inventory and review-record
shape, the generated-region structural gate and the record-schema surface. It
consumes :mod:`planning_state` for the typed records and
:mod:`planning_render` for the Mermaid grammar; it never re-implements either,
and it never imports :mod:`roadmap` (the import direction is one-way).

Classes and verdicts
====================

``FAIL`` (exit ``1`` through the check lane)
    * ``docs-link`` - a relative link whose target file or heading anchor does
      not resolve under the GitHub slug rule, in any ``*.md`` under ``docs/``
      that the roadmap link class does not already own.
    * ``frontmatter`` - a domain document without the required block or field,
      a duplicate document id, a ``related`` entry that resolves to neither a
      document id nor a path, and a declared frontmatter exemption that has
      gone stale.
    * ``docs-inventory-shape`` / ``docs-review-shape`` - an inventory or review
      record whose shape violates its published schema. The review-record shape
      is a ``FAIL`` in ``docs-audit --due`` and a ``WARN`` in the shared
      ``check`` lane, because the review class is never promoted there.
    * ``mermaid-structure`` - a fenced Mermaid diagram outside the subset the
      renderer emits. A structural pass is "structurally valid, render
      unverified"; it is never reported as a render.
    * ``generated-parity`` - the delegated ``config-check --offline`` lane
      reports drift in a generated artifact it owns.
    * the record-schema classes of :mod:`planning_state` (a duplicate key, a
      multi-document record, an unknown version, a duplicate id, a retired-id
      reuse, an objective-shape violation, a malformed receipts block).

``WARN`` (printed, exit stays ``0``)
    * ``docs-link`` - a broken anchor on the declared
      :data:`KNOWN_BROKEN_ANCHORS` baseline, and a frontmatter ``related``
      entry on the declared :data:`KNOWN_FRONTMATTER_GAPS` baseline. Every row
      names its promotion owner (task ``394``, the task that corrects the
      text). A broken anchor outside the list is a ``FAIL`` immediately, and a
      declared row that now resolves is a ``FAIL`` too: a stale exemption may
      not outlive its defect.
    * ``docs-inventory`` - a document the inventory does not classify and an
      inventory entry whose source does not exist, each naming owner ``394``.
      The current gap set is the declared :data:`KNOWN_INVENTORY_GAPS`
      baseline; a document outside it is a ``FAIL`` immediately.
    * ``docs-review`` - a missing review record, a report the record names that
      does not exist, an elapsed ``next_due`` or a ``last_review`` the report
      does not evidence. The reviewer, the next due date and the gate command
      are always in the finding text. This class is never promoted to ``FAIL``
      in ``check``: the shared CI lane must not redden for unrelated work, and
      the hard failure lives in ``roadmap.py docs-audit --due`` and in task
      ``391``'s acceptance gate.
    * the loader's declared legacy tolerances (an absent ``type`` or
      ``priority``, a status outside the vocabulary), reported unchanged with
      their promotion owner ``395``.

The compatibility rule
======================

A record the new schema owns is a ``FAIL``; a legacy shape the compatibility
window still tolerates is a ``WARN`` with an enumerable finding. A class is
promoted in the commit that removes its findings, never later.

The declared baselines
======================

Three tuples carry every live defect this module finds today, each row with a
promotion owner:

* :data:`KNOWN_BROKEN_ANCHORS` - ``(path, anchor, owner)`` for the seven
  anchors no algorithm resolves; task ``394`` corrects the links and the
  targets.
* :data:`KNOWN_FRONTMATTER_GAPS` - ``(path, related-entry, owner)`` for the
  eight ``related`` entries that name neither an id nor a path.
* :data:`KNOWN_INVENTORY_GAPS` - ``(path, "", owner)`` for every document the
  absent inventory does not classify yet; task ``394`` writes the inventory.

A row that no longer describes a live defect is itself a ``FAIL`` so the list
can only shrink by removal, never by silence.

The anchor rule
===============

GitHub lower-cases a heading, drops punctuation except ``-`` and ``_``, and
turns each space into one ``-``. ``_`` is a word character and survives: that
is why ``#4-idx_aggregated_data_dims_gin`` resolves. A repeated heading gets
``-1`` and ``-2`` in document order. The old reader stripped ``_`` and modelled
no duplicates, which produced ten false failures under ``docs/``; the same
reader is now used by the roadmap links, the skill links and this class so the
three cannot disagree.

Generated artifacts
===================

``check`` already byte-compares the two generated regions of
``docs/ROADMAP.md`` (the Now block here and the milestone tree in
:mod:`planning_render`). This module adds the structural gate over every
generated Mermaid diagram and delegates the generated-artifact parity it does
not own: ``config-check --offline`` (the configuration catalog, the OpenAPI
artifact and the generated modules) is invoked, never re-implemented, and its
``[fail]`` lines become ``generated-parity`` findings. The lanes that need a
container - ``config-check --contracts`` (OpenAPI to TypeScript) and the
``api-inventory`` generator - stay with their existing owners and are not
invoked here. ``--offline`` is skipped when the checkout is not the product
repository (for example a documentation-only fixture), so a test never spawns
it.

Review cadence
==============

The review record is a table in ``docs/00-overview/doc-maintenance-rules.md``
whose header is :data:`REVIEW_RECORD_SCHEMA`; the documentation inventory is
the table under that document's ``Documentation inventory`` heading whose
header is :data:`INVENTORY_SCHEMA`. Both are validated only when present, so
task ``394`` supplies the content rather than this task inventing it.

``docs_audit_result`` is the gate: it prints the state (owner, cadence, last
review, next due, overdue days, record path, report path, covered scope) and
exits non-zero when the record is missing, when the report it names is absent,
when the date moved without the report, or when the due date has elapsed. It
acquires no lock, writes no journal and mutates nothing. The check lane keeps
the same facts as warnings and prints the next due date through the same
reader, so the shared lane and the dedicated gate cannot disagree.
"""

from __future__ import annotations

import logging
import re
import subprocess
import sys
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any
from urllib.parse import unquote

import planning_render
import planning_state
import yaml

logger = logging.getLogger(__name__)

LEVEL_FAIL = planning_state.LEVEL_FAIL
LEVEL_WARN = planning_state.LEVEL_WARN
Finding = planning_state.Finding

# ---------------------------------------------------------------------------
# Paths, classes and schemas
# ---------------------------------------------------------------------------

DOCS_DIR = Path("docs")
SKILLS_DIR = Path(".agents/skills")
#: The one document that carries the inventory table and the review record.
INVENTORY_DOC = Path("docs/00-overview/doc-maintenance-rules.md")
#: The section headings task 394 fills. The reader locates the tables by these
#: headings rather than by line number, so prose may move around them.
INVENTORY_HEADING = "Documentation inventory"
REVIEW_HEADING = "Ownership and review cadence"

CHECK_DOCS_LINK = "docs-link"
CHECK_FRONTMATTER = "frontmatter"
CHECK_INVENTORY = "docs-inventory"
CHECK_INVENTORY_SHAPE = "docs-inventory-shape"
CHECK_REVIEW = "docs-review"
CHECK_REVIEW_SHAPE = "docs-review-shape"
CHECK_GENERATED = "generated-freshness"
CHECK_PARITY = "generated-parity"

#: The task that corrects the text; every baseline row names it.
PROMOTION_OWNER = "394"
#: The task that classifies the legacy records and promotes the record classes.
LEGACY_RECORD_OWNER = "395"

#: ``docs/README.md`` is the index and ``docs/SPEC.md`` the cross-cutting root
#: entry point; ``doc-maintenance-rules.md`` requires frontmatter of every
#: *domain* document and exempts the root entry points. The exemption is stated
#: here once and nowhere else.
FRONTMATTER_EXEMPTIONS = frozenset({
    "docs/README.md",
    "docs/SPEC.md",
})
FRONTMATTER_FIELDS = ("id", "domain", "tags", "related")

#: The published inventory schema: one row per category, one row per document
#: classified by that category's authoritative source.
INVENTORY_SCHEMA = ("category", "owner", "source", "check", "cadence")
#: The published review-record schema: one row holding the whole record.
REVIEW_RECORD_SCHEMA = (
    "owner",
    "cadence_days",
    "last_review",
    "next_due",
    "scope",
    "report",
)
#: The policy task 394 records; it is named when the record is missing so the
#: warning is actionable before the content exists.
REVIEW_POLICY_OWNER = "tech-lead"
REVIEW_POLICY_CADENCE_DAYS = 31
REVIEW_POLICY_FIRST_EVIDENCE = "2026-12-11"
REVIEW_POLICY_FIRST_DUE = "2027-01-11"

#: The offline parity lane this module invokes. The lanes that need a container
#: (``config-check --contracts`` and the ``api-inventory`` generator) are not
#: invoked from here; their owners keep them.
CONFIG_CHECK_TOOL = Path(".ai/tools/config_check.py")
PARITY_LANE = "config-check --offline"
CONFIG_CHECK_TIMEOUT_SECONDS = 180

_HEADING = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")
_SLUG_DROP = re.compile(r"[^\w\s-]")
_MARKDOWN_LINK = re.compile(
    r"\[[^\]]*\]\(\s*(<[^>]+>|[^()\s]+)(?:\s+[\"'][^\"']*[\"'])?\s*\)"
)
_INLINE_CODE = re.compile(r"`[^`\n]*`")
_URL_SCHEME = re.compile(r"^[A-Za-z][A-Za-z0-9+.\-]*:")
_TABLE_ROW = re.compile(r"^\s*\|.*\|\s*$")
_TABLE_DIVIDER = re.compile(r"^\s*\|(?:\s*:?-{2,}:?\s*\|)+\s*$")
_PARITY_LINE = re.compile(r"^\s*\[(?P<level>fail|warn)\]\s+(?P<detail>.+)$")
_ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

READ_ERRORS = (OSError, UnicodeDecodeError)


# ---------------------------------------------------------------------------
# Findings, baselines and observed state
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Violation:
    """One documentation defect, before it is classified against a baseline."""

    path: str
    target: str
    detail: str


@dataclass(frozen=True)
class Baseline:
    """One declared, owner-attributed defect this class reports as ``WARN``.

    ``path`` names the document, ``key`` the offending target (a link target, a
    ``related`` entry) or the empty string when the whole document is the
    defect (the inventory gap).
    """

    path: str
    key: str
    owner: str


@dataclass(frozen=True)
class ReviewState:
    """The observed review state, printed even when it does not warn."""

    record_path: str
    present: bool
    owner: str
    cadence_days: int | None
    last_review: date | None
    next_due: date | None
    scope: str
    report: str
    overdue_days: int

    @property
    def overdue(self) -> bool:
        """Return whether the due date has elapsed."""
        return self.overdue_days > 0


@dataclass(frozen=True)
class DocsAuditResult:
    """The read-only review-cadence gate's answer.

    ``findings`` is the gate's problem set; ``exit_code`` is ``0`` only when it
    is empty. Task ``391`` consumes this object directly, so the acceptance
    gate and the CLI cannot disagree about whether the review is current.
    """

    review: ReviewState | None
    findings: tuple[Finding, ...]

    @property
    def current(self) -> bool:
        """Return whether the review record satisfies the gate."""
        return not self.findings

    @property
    def exit_code(self) -> int:
        """Return the gate's exit code."""
        return 0 if self.current else 1


# ---------------------------------------------------------------------------
# The declared baselines
# ---------------------------------------------------------------------------

#: The seven anchors no algorithm resolves, corrected by task 394. Each row is
#: the source document, the exact link target that fails, and the owner.
KNOWN_BROKEN_ANCHORS: tuple[Baseline, ...] = (
    Baseline(
        "docs/00-overview/overview.md",
        "../SPEC.md#14-api-responsibilities-fastapi",
        PROMOTION_OWNER,
    ),
    Baseline(
        "docs/01-auth/auth-api.md",
        "../SPEC.md#14-api-responsibilities-fastapi",
        PROMOTION_OWNER,
    ),
    Baseline(
        "docs/03-processing/processing-api.md",
        "#data-models",
        PROMOTION_OWNER,
    ),
    Baseline(
        "docs/03-processing/processing-api.md",
        "../10-deployment/deployment.md"
        "#queue-telemetry-collected-internally-alerting-operator-gated",
        PROMOTION_OWNER,
    ),
    Baseline(
        "docs/05-health/health-api.md",
        "../SPEC.md#14-api-responsibilities-fastapi",
        PROMOTION_OWNER,
    ),
    Baseline(
        "docs/06-backend/architecture.md",
        "../SPEC.md#14-api-responsibilities-fastapi",
        PROMOTION_OWNER,
    ),
    Baseline(
        "docs/09-database/schema-processing.md",
        "../02-dashboards/dashboards-api.md#filter-value-source",
        PROMOTION_OWNER,
    ),
)

#: The eight ``related`` entries that name neither a document id nor a path.
KNOWN_FRONTMATTER_GAPS: tuple[Baseline, ...] = (
    Baseline("docs/07-frontend/architecture.md", "auth-flow", PROMOTION_OWNER),
    Baseline("docs/07-frontend/architecture.md", "pages", PROMOTION_OWNER),
    Baseline("docs/07-frontend/auth-flow.md", "pages", PROMOTION_OWNER),
    Baseline("docs/07-frontend/frontend-security.md", "auth-flow", PROMOTION_OWNER),
    Baseline("docs/07-frontend/fsd-structure.md", "auth-flow", PROMOTION_OWNER),
    Baseline("docs/07-frontend/fsd-structure.md", "pages", PROMOTION_OWNER),
    Baseline("docs/07-frontend/pages.md", "auth-flow", PROMOTION_OWNER),
    Baseline("docs/07-frontend/upload-ui.md", "pages", PROMOTION_OWNER),
)

#: Every document the absent inventory does not classify. Task 394 writes the
#: inventory; 395 promotes the class. A document added without a row here is a
#: ``FAIL`` immediately, so the set cannot grow silently while it is pending.
KNOWN_INVENTORY_GAPS: tuple[Baseline, ...] = (
    Baseline("docs/00-overview/data-flow.md", "", PROMOTION_OWNER),
    Baseline("docs/00-overview/decision-register.md", "", PROMOTION_OWNER),
    Baseline("docs/00-overview/development-process.md", "", PROMOTION_OWNER),
    Baseline("docs/00-overview/doc-maintenance-rules.md", "", PROMOTION_OWNER),
    Baseline("docs/00-overview/overview.md", "", PROMOTION_OWNER),
    Baseline("docs/01-auth/auth-api.md", "", PROMOTION_OWNER),
    Baseline("docs/02-dashboards/dashboard-configuration-api.md", "", PROMOTION_OWNER),
    Baseline("docs/02-dashboards/dashboards-api.md", "", PROMOTION_OWNER),
    Baseline(
        "docs/02-dashboards/dashboards-managed-query-api.md", "", PROMOTION_OWNER
    ),
    Baseline("docs/03-processing/file-cleanup.md", "", PROMOTION_OWNER),
    Baseline("docs/03-processing/processing-api.md", "", PROMOTION_OWNER),
    Baseline("docs/03-processing/task-queue.md", "", PROMOTION_OWNER),
    Baseline("docs/04-admin/admin-api.md", "", PROMOTION_OWNER),
    Baseline("docs/05-health/health-api.md", "", PROMOTION_OWNER),
    Baseline("docs/06-backend/architecture.md", "", PROMOTION_OWNER),
    Baseline(
        "docs/06-backend/configuration-management-standard.md",
        "",
        PROMOTION_OWNER,
    ),
    Baseline("docs/06-backend/configuration.md", "", PROMOTION_OWNER),
    Baseline("docs/06-backend/logging.md", "", PROMOTION_OWNER),
    Baseline("docs/06-backend/testing.md", "", PROMOTION_OWNER),
    Baseline("docs/07-frontend/architecture.md", "", PROMOTION_OWNER),
    Baseline("docs/07-frontend/auth-flow.md", "", PROMOTION_OWNER),
    Baseline("docs/07-frontend/frontend-security.md", "", PROMOTION_OWNER),
    Baseline("docs/07-frontend/fsd-structure.md", "", PROMOTION_OWNER),
    Baseline("docs/07-frontend/pages.md", "", PROMOTION_OWNER),
    Baseline("docs/07-frontend/upload-ui.md", "", PROMOTION_OWNER),
    Baseline("docs/08-security/access-control.md", "", PROMOTION_OWNER),
    Baseline("docs/08-security/client-error-reporting.md", "", PROMOTION_OWNER),
    Baseline("docs/08-security/error-format.md", "", PROMOTION_OWNER),
    Baseline("docs/08-security/security-overview.md", "", PROMOTION_OWNER),
    Baseline("docs/09-database/enums.md", "", PROMOTION_OWNER),
    Baseline("docs/09-database/indexes.md", "", PROMOTION_OWNER),
    Baseline("docs/09-database/migration-index-policy.md", "", PROMOTION_OWNER),
    Baseline("docs/09-database/schema-access.md", "", PROMOTION_OWNER),
    Baseline("docs/09-database/schema-core.md", "", PROMOTION_OWNER),
    Baseline("docs/09-database/schema-processing.md", "", PROMOTION_OWNER),
    Baseline("docs/10-deployment/dependency-maintenance.md", "", PROMOTION_OWNER),
    Baseline("docs/10-deployment/deployment.md", "", PROMOTION_OWNER),
    Baseline("docs/10-deployment/security-checklist.md", "", PROMOTION_OWNER),
    Baseline("docs/11-guides/create-dashboard.md", "", PROMOTION_OWNER),
    Baseline("docs/11-guides/docker-capacity.md", "", PROMOTION_OWNER),
    Baseline("docs/11-guides/docker.md", "", PROMOTION_OWNER),
    Baseline("docs/11-guides/extend-filters.md", "", PROMOTION_OWNER),
    Baseline("docs/11-guides/extend-graphs.md", "", PROMOTION_OWNER),
    Baseline("docs/11-guides/task-queue-migration.md", "", PROMOTION_OWNER),
    Baseline("docs/11-guides/worktree-development.md", "", PROMOTION_OWNER),
    Baseline("docs/90-adr/adr-004-cookie-refresh-tokens.md", "", PROMOTION_OWNER),
    Baseline(
        "docs/90-adr/adr-005-session-lifetime-and-withdrawal.md",
        "",
        PROMOTION_OWNER,
    ),
    Baseline(
        "docs/90-adr/adr-006-graph-identity-and-shared-host-graphs.md",
        "",
        PROMOTION_OWNER,
    ),
    Baseline(
        "docs/90-adr/adr-007-mergeable-generic-aggregate-states.md",
        "",
        PROMOTION_OWNER,
    ),
    Baseline(
        "docs/90-adr/adr-008-theiss-row-reduction-grain-and-collapse.md",
        "",
        PROMOTION_OWNER,
    ),
    Baseline("docs/99-reference/agent-verification-playbook.md", "", PROMOTION_OWNER),
    Baseline("docs/99-reference/api-capability-inventory.md", "", PROMOTION_OWNER),
    Baseline("docs/99-reference/browser-evidence-guide.md", "", PROMOTION_OWNER),
    Baseline("docs/99-reference/configuration-reference.md", "", PROMOTION_OWNER),
    Baseline("docs/99-reference/error-handling-guide.md", "", PROMOTION_OWNER),
    Baseline("docs/99-reference/run-guide.md", "", PROMOTION_OWNER),
    Baseline("docs/99-reference/swagger.md", "", PROMOTION_OWNER),
    Baseline("docs/README.md", "", PROMOTION_OWNER),
    Baseline("docs/ROADMAP.md", "", PROMOTION_OWNER),
    Baseline("docs/roadmap/archive/2026.md", "", PROMOTION_OWNER),
    Baseline("docs/roadmap/r-01-pa-ingestion.md", "", PROMOTION_OWNER),
    Baseline("docs/roadmap/r-02-m03-release.md", "", PROMOTION_OWNER),
    Baseline("docs/roadmap/r-03-identity-access.md", "", PROMOTION_OWNER),
    Baseline("docs/roadmap/r-04-theiss-row-reduction.md", "", PROMOTION_OWNER),
    Baseline("docs/roadmap/r-05-dashboard-interaction-architecture.md", "", PROMOTION_OWNER),
    Baseline("docs/roadmap/r-06-planning-workflow.md", "", PROMOTION_OWNER),
    Baseline("docs/SPEC.md", "", PROMOTION_OWNER),
)


# ---------------------------------------------------------------------------
# Reading documents
# ---------------------------------------------------------------------------


def docs_documents(root: Path) -> list[Path]:
    """Return every Markdown document under ``docs/``, in stable order.

    Scratch under ``docs/.tmp`` is not a domain document and is skipped; every
    other ``*.md`` participates, so a new document is visible to the frontmatter
    and inventory classes the moment it exists.
    """
    directory = root / DOCS_DIR
    if not directory.is_dir():
        return []
    documents: list[Path] = []
    for path in sorted(directory.rglob("*.md")):
        if not path.is_file():
            continue
        if ".tmp" in path.relative_to(directory).parts:
            continue
        documents.append(path)
    return documents


def _relative(path: Path, root: Path) -> str:
    """Return ``path`` as a repository-relative POSIX string."""
    return path.relative_to(root).as_posix()


def _non_fenced_lines(text: str) -> list[str]:
    """Return the document's lines with fenced code blocks removed."""
    kept: list[str] = []
    fenced = False
    for line in text.splitlines():
        stripped = line.lstrip()
        if stripped.startswith("```") or stripped.startswith("~~~"):
            fenced = not fenced
            continue
        if not fenced:
            kept.append(line)
    return kept


def _without_code(text: str) -> str:
    """Return ``text`` without fenced blocks and inline code spans."""
    return _INLINE_CODE.sub("", "\n".join(_non_fenced_lines(text)))


def link_targets(text: str) -> list[str]:
    """Return the Markdown link targets of a document, in source order."""
    return [
        match.group(1).strip().strip("<>").strip()
        for match in _MARKDOWN_LINK.finditer(_without_code(text))
    ]


def slugify(heading: str) -> str:
    """Return GitHub's anchor slug for one heading.

    Lower-case, drop punctuation except ``-`` and ``_``, one ``-`` per space.
    ``_`` survives because it is a word character, which is what makes
    ``#4-idx_aggregated_data_dims_gin`` resolve.
    """
    text = _SLUG_DROP.sub("", heading.strip().lower())
    return re.sub(r"\s", "-", text)


def heading_slugs(text: str) -> tuple[str, ...]:
    """Return the anchors a document defines, in order, duplicates numbered.

    GitHub numbers a repeated heading ``-1``, ``-2`` … in document order; a
    reader that models no duplicate rejects a link to the second occurrence.
    """
    occurrences: dict[str, int] = {}
    slugs: list[str] = []
    for line in _non_fenced_lines(text):
        match = _HEADING.match(line)
        if match is None:
            continue
        original = slugify(match.group(2))
        slug = original
        count = occurrences.get(original, 0)
        while slug in occurrences:
            count += 1
            slug = f"{original}-{count}"
        occurrences[slug] = 0
        slugs.append(slug)
    return tuple(slugs)


def relative_target(source: Path, target: str) -> tuple[Path, str] | None:
    """Return ``(path, anchor)`` for a relative link, or ``None`` to skip it."""
    if not target or _URL_SCHEME.match(target) or target.startswith("/"):
        return None
    path_part, _, anchor = target.partition("#")
    path_part = unquote(path_part)
    resolved = (source.parent / path_part).resolve() if path_part else source.resolve()
    return resolved, anchor


def document_violations(source: Path, root: Path) -> list[Violation]:
    """Return every broken link and anchor in ``source``, deduplicated."""
    relative = _relative(source, root)
    try:
        text = source.read_text(encoding="utf-8")
    except READ_ERRORS as exc:
        return [Violation(relative, "", f"{relative} cannot be read: {exc}")]
    slugs: dict[Path, set[str]] = {}
    seen: set[str] = set()
    violations: list[Violation] = []
    for target in link_targets(text):
        if target in seen:
            continue
        seen.add(target)
        pair = relative_target(source, target)
        if pair is None:
            continue
        resolved, anchor = pair
        if not resolved.exists():
            violations.append(
                Violation(relative, target, f"{relative} links to missing {target!r}")
            )
            continue
        if not anchor:
            continue
        if resolved not in slugs:
            try:
                slugs[resolved] = (
                    set(heading_slugs(resolved.read_text(encoding="utf-8")))
                    if resolved.is_file()
                    else set()
                )
            except READ_ERRORS as exc:
                logger.warning("cannot read %s: %s", resolved, exc)
                slugs[resolved] = set()
        if anchor not in slugs[resolved]:
            violations.append(
                Violation(
                    relative,
                    target,
                    f"{relative} links to unknown anchor {target!r}",
                )
            )
    return violations


def check_document_links(
    source: Path,
    root: Path,
    check: str,
    findings: list[Finding],
) -> None:
    """Append one ``FAIL`` per relative link in ``source`` that does not resolve.

    The check name is a parameter so the roadmap documents and the skill
    documents report under their own class while sharing the reader, the
    resolver and the anchor rule. This surface is strict; the docs-wide class
    adds the declared baseline on top of it.
    """
    for violation in document_violations(source, root):
        findings.append(Finding(LEVEL_FAIL, check, violation.detail))


# ---------------------------------------------------------------------------
# Docs-wide links and anchors
# ---------------------------------------------------------------------------


def _baseline_by_target(
    baseline: Sequence[Baseline],
) -> dict[tuple[str, str], Baseline]:
    """Return the baseline keyed by ``(document, target)``."""
    return {(row.path, row.key): row for row in baseline}


def check_docs_links(
    root: Path,
    findings: list[Finding],
    *,
    exclude: Iterable[Path] = (),
    baseline: Sequence[Baseline] | None = None,
) -> None:
    """Check every ``docs/**`` document against the declared anchor baseline.

    ``exclude`` names documents another class already owns - the roadmap link
    class covers ``docs/ROADMAP.md`` and ``docs/roadmap/**`` - so a defect is
    reported once, under one class. A broken target on the declared baseline is
    a ``WARN`` naming its owner; anything else is a ``FAIL``; a baseline row
    that now resolves is a ``FAIL`` because the exemption outlived its defect.
    """
    rows = KNOWN_BROKEN_ANCHORS if baseline is None else baseline
    known = _baseline_by_target(rows)
    skipped = {path.resolve() for path in exclude}
    used: set[tuple[str, str]] = set()
    scanned: set[str] = set()
    for source in docs_documents(root):
        if source.resolve() in skipped:
            continue
        relative = _relative(source, root)
        scanned.add(relative)
        for violation in document_violations(source, root):
            row = known.get((violation.path, violation.target))
            if row is None:
                findings.append(Finding(LEVEL_FAIL, CHECK_DOCS_LINK, violation.detail))
                continue
            used.add((row.path, row.key))
            findings.append(
                Finding(
                    LEVEL_WARN,
                    CHECK_DOCS_LINK,
                    f"{violation.detail} - declared baseline, owner {row.owner}",
                )
            )
    for row in rows:
        if (row.path, row.key) in used:
            continue
        if row.path not in scanned:
            stale = f"{row.path} is no longer a scanned document"
        else:
            stale = f"{row.path} now resolves {row.key!r}"
        findings.append(
            Finding(
                LEVEL_FAIL,
                CHECK_DOCS_LINK,
                f"stale baseline: {stale}; remove the entry (owner {row.owner})",
            )
        )


# ---------------------------------------------------------------------------
# Frontmatter and id integrity
# ---------------------------------------------------------------------------


def _frontmatter(text: str) -> tuple[Mapping[str, Any] | None, str | None]:
    """Return ``(frontmatter, error)`` for one Markdown document.

    ``None`` with no error means the document carries no block at all; a
    malformed block returns the reason instead of raising.
    """
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return None, None
    for index in range(1, len(lines)):
        if lines[index].strip() != "---":
            continue
        body = "\n".join(lines[1:index])
        try:
            document = yaml.load(body, Loader=planning_state.StrictLoader)
        except yaml.YAMLError as exc:
            return None, f"frontmatter is not readable YAML: {exc}"
        if document is None:
            return {}, None
        if not isinstance(document, Mapping):
            return None, "frontmatter must be a mapping"
        return document, None
    return None, "frontmatter block is not closed with '---'"


def _text(value: object) -> str:
    """Return one frontmatter scalar as stripped text."""
    return "" if value is None else str(value).strip()


def _related_list(value: object) -> tuple[list[str], str | None]:
    """Return the ``related`` entries and a shape error when it is not a list."""
    if not isinstance(value, list):
        return [], "'related' must be a list of document ids or paths"
    entries = [_text(entry) for entry in value]
    if any(not entry for entry in entries):
        return entries, "'related' carries an empty entry"
    return entries, None


def _related_resolves(
    entry: str,
    document: str,
    root: Path,
    identifiers: Mapping[str, str],
) -> bool:
    """Return whether a ``related`` entry names an id or an existing path."""
    if entry in identifiers:
        return True
    if (root / entry).exists():
        return True
    return ((root / document).parent / entry).exists()


def check_frontmatter(
    root: Path,
    findings: list[Finding],
    *,
    baseline: Sequence[Baseline] | None = None,
) -> None:
    """Check the frontmatter, the id uniqueness and every ``related`` entry.

    A missing block or field, a malformed block, a duplicate id and an
    unresolvable ``related`` entry are ``FAIL``. The two root entry points are
    exempt (see :data:`FRONTMATTER_EXEMPTIONS`). The eight live dangling
    ``related`` entries are the declared baseline and report as ``WARN`` with
    owner ``394``; a row that starts resolving is a stale exemption and fails.
    """
    rows = KNOWN_FRONTMATTER_GAPS if baseline is None else baseline
    documents = docs_documents(root)
    identifiers: dict[str, str] = {}
    parsed: list[tuple[str, Mapping[str, Any]]] = []
    for source in documents:
        relative = _relative(source, root)
        if relative in FRONTMATTER_EXEMPTIONS:
            continue
        try:
            text = source.read_text(encoding="utf-8")
        except READ_ERRORS as exc:
            findings.append(
                Finding(LEVEL_FAIL, CHECK_FRONTMATTER, f"{relative} cannot be read: {exc}")
            )
            continue
        document, error = _frontmatter(text)
        if error is not None:
            findings.append(
                Finding(LEVEL_FAIL, CHECK_FRONTMATTER, f"{relative}: {error}")
            )
            continue
        if document is None:
            findings.append(
                Finding(
                    LEVEL_FAIL,
                    CHECK_FRONTMATTER,
                    f"{relative} has no YAML frontmatter block; the required "
                    f"fields are {', '.join(FRONTMATTER_FIELDS)}",
                )
            )
            continue
        missing = [field for field in FRONTMATTER_FIELDS if field not in document]
        if missing:
            findings.append(
                Finding(
                    LEVEL_FAIL,
                    CHECK_FRONTMATTER,
                    f"{relative} is missing frontmatter field(s) {', '.join(missing)}",
                )
            )
        identifier = _text(document.get("id"))
        if "id" in document and not identifier:
            findings.append(
                Finding(LEVEL_FAIL, CHECK_FRONTMATTER, f"{relative} has an empty 'id'")
            )
        if "domain" in document and not _text(document.get("domain")):
            findings.append(
                Finding(
                    LEVEL_FAIL,
                    CHECK_FRONTMATTER,
                    f"{relative} has an empty 'domain'",
                )
            )
        if "tags" in document and not isinstance(document.get("tags"), list):
            findings.append(
                Finding(
                    LEVEL_FAIL,
                    CHECK_FRONTMATTER,
                    f"{relative} has a non-list 'tags'",
                )
            )
        if identifier:
            if identifier in identifiers:
                findings.append(
                    Finding(
                        LEVEL_FAIL,
                        CHECK_FRONTMATTER,
                        f"{relative} repeats document id {identifier!r}, already "
                        f"declared by {identifiers[identifier]}",
                    )
                )
            else:
                identifiers[identifier] = relative
        parsed.append((relative, document))

    known = _baseline_by_target(rows)
    used: set[tuple[str, str]] = set()
    for relative, document in parsed:
        entries, shape_error = _related_list(document.get("related"))
        if shape_error is not None:
            if "related" in document:
                findings.append(
                    Finding(
                        LEVEL_FAIL,
                        CHECK_FRONTMATTER,
                        f"{relative} {shape_error}",
                    )
                )
            continue
        for entry in entries:
            if _related_resolves(entry, relative, root, identifiers):
                continue
            row = known.get((relative, entry))
            if row is None:
                findings.append(
                    Finding(
                        LEVEL_FAIL,
                        CHECK_FRONTMATTER,
                        f"{relative} has related entry {entry!r}, which names "
                        "neither a document id nor an existing path",
                    )
                )
                continue
            used.add((row.path, row.key))
            findings.append(
                Finding(
                    LEVEL_WARN,
                    CHECK_FRONTMATTER,
                    f"{relative} has related entry {entry!r}, which names neither "
                    f"a document id nor a path - declared baseline, owner {row.owner}",
                )
            )
    for row in rows:
        if (row.path, row.key) in used:
            continue
        findings.append(
            Finding(
                LEVEL_FAIL,
                CHECK_FRONTMATTER,
                f"stale baseline: {row.path} now resolves related entry "
                f"{row.key!r}; remove the entry (owner {row.owner})",
            )
        )


# ---------------------------------------------------------------------------
# Inventory and review-record shape
# ---------------------------------------------------------------------------


def _text_lines(root: Path, path: Path) -> list[str]:
    """Return one document's lines, or an empty list when it is absent."""
    if not (root / path).is_file():
        return []
    try:
        return (root / path).read_text(encoding="utf-8").splitlines()
    except READ_ERRORS as exc:
        logger.warning("cannot read %s: %s", path, exc)
        return []


def _section_lines(lines: Sequence[str], heading: str) -> list[str] | None:
    """Return the body of ``## <heading>``, or ``None`` when absent."""
    wanted = heading.strip().lower()
    start: int | None = None
    level = 0
    for index, line in enumerate(lines):
        match = _HEADING.match(line)
        if match is None:
            continue
        if start is None and match.group(2).strip().lower() == wanted:
            start = index + 1
            level = len(match.group(1))
            continue
        if start is not None and len(match.group(1)) <= level:
            return list(lines[start:index])
    return None if start is None else list(lines[start:])


def _table_cells(line: str) -> list[str]:
    """Return the cells of one Markdown table row."""
    return [cell.strip() for cell in line.strip().strip("|").split("|")]


def _table_with_header(
    lines: Sequence[str],
    header: Sequence[str],
) -> tuple[list[list[str]], str | None]:
    """Return the table rows whose header matches, and a shape error.

    The error distinguishes "the section exists but carries no table with the
    published header" from "the table's rows are ragged", because both are
    shape violations the owner must see.
    """
    wanted = tuple(cell.lower() for cell in header)
    for index, line in enumerate(lines):
        if not _TABLE_ROW.match(line):
            continue
        cells = tuple(cell.lower() for cell in _table_cells(line))
        if cells != wanted:
            continue
        rows: list[list[str]] = []
        for row in lines[index + 1 :]:
            if not _TABLE_ROW.match(row):
                break
            if _TABLE_DIVIDER.match(row):
                continue
            cells = _table_cells(row)
            if len(cells) != len(header):
                return rows, (
                    f"a table row has {len(cells)} cells; the published header "
                    f"'{' | '.join(header)}' has {len(header)}"
                )
            rows.append(cells)
        return rows, None
    return [], (
        "no table with the published header "
        f"'{' | '.join(header)}' exists under this section"
    )


def _inventory_rows(root: Path) -> tuple[list[dict[str, str]], str | None]:
    """Return the inventory rows and a shape error, or ``([], None)`` if absent."""
    lines = _text_lines(root, INVENTORY_DOC)
    if not lines:
        return [], None
    section = _section_lines(lines, INVENTORY_HEADING)
    if section is None:
        return [], None
    rows, error = _table_with_header(section, INVENTORY_SCHEMA)
    if error is not None:
        return [], error
    entries: list[dict[str, str]] = []
    for cells in rows:
        entries.append(dict(zip(INVENTORY_SCHEMA, cells, strict=True)))
    return entries, None


def _review_row(root: Path) -> tuple[dict[str, str] | None, str | None]:
    """Return the review record and a shape error, or ``(None, None)`` if absent."""
    lines = _text_lines(root, INVENTORY_DOC)
    if not lines:
        return None, None
    section = _section_lines(lines, REVIEW_HEADING)
    if section is None:
        return None, None
    rows, error = _table_with_header(section, REVIEW_RECORD_SCHEMA)
    if error is not None:
        return None, error
    if not rows:
        return None, "the review record table carries no data row"
    if len(rows) > 1:
        return None, (
            f"the review record table carries {len(rows)} rows; it records "
            "exactly one review"
        )
    return dict(zip(REVIEW_RECORD_SCHEMA, rows[0], strict=True)), None


def _covers(source: str, document: str) -> bool:
    """Return whether one inventory source classifies ``document``.

    A source is a repository-relative file, a directory written with a
    trailing ``/`` or a ``/**`` suffix; it classifies itself and, for a
    directory, everything below it.
    """
    path = source.strip().replace("\\", "/").rstrip("/")
    if path.endswith("/**"):
        path = path[:-3].rstrip("/")
    if not path:
        return False
    return document == path or document.startswith(path + "/")


def check_inventory(
    root: Path,
    findings: list[Finding],
    *,
    baseline: Sequence[Baseline] | None = None,
) -> None:
    """Validate the inventory shape and classify every ``docs/**`` document.

    An absent inventory is not a shape violation: every document is a declared
    gap and reports as ``WARN`` with owner ``394``. A present inventory whose
    header or rows are malformed is a ``FAIL``. A document the inventory does
    not classify is a ``WARN`` while it is on the declared baseline and a
    ``FAIL`` otherwise; an inventory entry whose source does not exist is a
    ``WARN`` naming its owner, because the content is 394's to correct.
    """
    rows = KNOWN_INVENTORY_GAPS if baseline is None else baseline
    entries, error = _inventory_rows(root)
    if error is not None:
        findings.append(
            Finding(
                LEVEL_FAIL,
                CHECK_INVENTORY_SHAPE,
                f"{INVENTORY_DOC.as_posix()} inventory table: {error}",
            )
        )
        return
    for entry in entries:
        source = entry.get("source", "")
        if source and not (root / source).exists():
            findings.append(
                Finding(
                    LEVEL_WARN,
                    CHECK_INVENTORY,
                    f"inventory category {entry.get('category', '')!r} names source "
                    f"{source!r}, which does not exist (owner {PROMOTION_OWNER})",
                )
            )
    known = {row.path: row for row in rows}
    used: set[str] = set()
    documents = [_relative(path, root) for path in docs_documents(root)]
    for document in documents:
        if any(_covers(entry.get("source", ""), document) for entry in entries):
            continue
        row = known.get(document)
        if row is None:
            findings.append(
                Finding(
                    LEVEL_FAIL,
                    CHECK_INVENTORY,
                    f"{document} is not classified by the documentation inventory",
                )
            )
            continue
        used.add(row.path)
        findings.append(
            Finding(
                LEVEL_WARN,
                CHECK_INVENTORY,
                f"{document} is not classified by the documentation inventory - "
                f"declared gap, owner {row.owner}",
            )
        )
    for row in rows:
        if row.path in used:
            continue
        findings.append(
            Finding(
                LEVEL_FAIL,
                CHECK_INVENTORY,
                f"stale baseline: {row.path} is classified or absent; remove the "
                f"entry (owner {row.owner})",
            )
        )


# ---------------------------------------------------------------------------
# Generated-region structure and delegated parity
# ---------------------------------------------------------------------------


def _parity_findings(root: Path, findings: list[Finding]) -> None:
    """Delegate the generated-artifact parity the module does not own.

    ``config-check --offline`` is host-only and covers the configuration
    catalog, the OpenAPI artifact and the generated modules. The lanes that
    need a container are not invoked. The lane is skipped when the checkout is
    not the product repository, so a documentation fixture never spawns it, and
    an unavailable lane is a ``WARN`` rather than a silent pass.
    """
    tool = root / CONFIG_CHECK_TOOL
    if not tool.is_file() or not (root / "src").is_dir():
        return
    try:
        completed = subprocess.run(
            [sys.executable, str(tool), "--offline"],
            cwd=root,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=CONFIG_CHECK_TIMEOUT_SECONDS,
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        findings.append(
            Finding(
                LEVEL_WARN,
                CHECK_PARITY,
                f"{PARITY_LANE} could not run: {exc}",
            )
        )
        return
    reported = False
    for line in completed.stdout.splitlines():
        match = _PARITY_LINE.match(line)
        if match is None:
            continue
        reported = True
        level = LEVEL_FAIL if match.group("level") == "fail" else LEVEL_WARN
        findings.append(
            Finding(level, CHECK_PARITY, f"{PARITY_LANE}: {match.group('detail')}")
        )
    if completed.returncode == 2:
        findings.append(
            Finding(LEVEL_WARN, CHECK_PARITY, f"{PARITY_LANE} is unavailable (exit 2)")
        )
    elif completed.returncode != 0 and not reported:
        findings.append(
            Finding(
                LEVEL_WARN,
                CHECK_PARITY,
                f"{PARITY_LANE} exited {completed.returncode} without a finding",
            )
        )


def check_generated_freshness(root: Path, findings: list[Finding]) -> None:
    """Validate every generated Mermaid diagram and delegate artifact parity.

    The two generated regions of ``docs/ROADMAP.md`` are already byte-compared
    by ``check``; this class adds the structural gate over every fenced Mermaid
    diagram under ``docs/`` through the renderer's own validator, so a checker
    cannot accept a construct the renderer never emits. A pass means
    "structurally valid, render unverified" and is never reported as a render.
    """
    for source in docs_documents(root):
        relative = _relative(source, root)
        try:
            lines = source.read_text(encoding="utf-8").splitlines()
        except READ_ERRORS as exc:
            findings.append(
                Finding(
                    LEVEL_FAIL,
                    CHECK_GENERATED,
                    f"{relative} cannot be read: {exc}",
                )
            )
            continue
        for number, diagram in enumerate(
            planning_render.mermaid_diagrams(lines),
            start=1,
        ):
            for structural in planning_render.validate_mermaid_structure(diagram):
                findings.append(
                    Finding(
                        LEVEL_FAIL,
                        planning_render.CHECK_MERMAID,
                        f"{relative} Mermaid block #{number}: {structural.detail}; "
                        "this lane checks structure only, so a pass would be "
                        f"'{planning_render.STRUCTURAL_VERDICT}'",
                    )
                )
    _parity_findings(root, findings)


# ---------------------------------------------------------------------------
# Record schema
# ---------------------------------------------------------------------------


def check_records(
    corpus: planning_state.Corpus,
    findings: list[Finding],
) -> None:
    """Surface the typed loader's findings through the same check.

    A record the new schema owns arrives as ``FAIL``; the loader's declared
    legacy tolerances stay ``WARN`` and gain their promotion owner. The live
    corpus is ``0 FAIL`` at this revision (task 384 proves it).
    """
    for finding in corpus.findings:
        if finding.level == LEVEL_WARN:
            findings.append(
                Finding(
                    LEVEL_WARN,
                    finding.check,
                    f"{finding.detail} (promotion owner {LEGACY_RECORD_OWNER})",
                )
            )
        else:
            findings.append(finding)


# ---------------------------------------------------------------------------
# Review cadence
# ---------------------------------------------------------------------------


def _parse_date(value: str) -> date | None:
    """Return the ISO date ``value`` names, or ``None``."""
    text = value.strip()
    if not _ISO_DATE.match(text):
        return None
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


def _review_state(
    root: Path,
    today: date,
    findings: list[Finding],
) -> ReviewState:
    """Read the review record and append one finding per defect."""
    record_path = INVENTORY_DOC.as_posix()
    row, error = _review_row(root)
    if error is not None:
        findings.append(
            Finding(
                LEVEL_FAIL,
                CHECK_REVIEW_SHAPE,
                f"{record_path} review record: {error} (owner {PROMOTION_OWNER})",
            )
        )
        return ReviewState(
            record_path=record_path,
            present=True,
            owner=REVIEW_POLICY_OWNER,
            cadence_days=None,
            last_review=None,
            next_due=None,
            scope="",
            report="",
            overdue_days=0,
        )
    if row is None:
        findings.append(
            Finding(
                LEVEL_FAIL,
                CHECK_REVIEW,
                "no documentation review record exists in "
                f"{record_path}; owner {REVIEW_POLICY_OWNER}, cadence monthly "
                f"({REVIEW_POLICY_CADENCE_DAYS} days), first evidence "
                f"{REVIEW_POLICY_FIRST_EVIDENCE}, next due "
                f"{REVIEW_POLICY_FIRST_DUE}; write the record and its report, "
                "then run `roadmap.py docs-audit --due` (owner 394)",
            )
        )
        return ReviewState(
            record_path=record_path,
            present=False,
            owner=REVIEW_POLICY_OWNER,
            cadence_days=REVIEW_POLICY_CADENCE_DAYS,
            last_review=None,
            next_due=None,
            scope="",
            report="",
            overdue_days=0,
        )

    owner = row.get("owner", "").strip()
    scope = row.get("scope", "").strip()
    report = row.get("report", "").strip()
    last_review = _parse_date(row.get("last_review", ""))
    next_due = _parse_date(row.get("next_due", ""))
    cadence_text = row.get("cadence_days", "").strip()
    cadence_days: int | None = None
    if cadence_text.isdigit() and int(cadence_text) > 0:
        cadence_days = int(cadence_text)
    problems: list[str] = []
    if not owner:
        problems.append("'owner' is empty")
    if cadence_days is None:
        problems.append("'cadence_days' is not a positive integer")
    if last_review is None:
        problems.append("'last_review' is not an ISO date")
    if next_due is None:
        problems.append("'next_due' is not an ISO date")
    if not scope:
        problems.append("'scope' is empty")
    if not report:
        problems.append("'report' is empty")
    if problems:
        findings.append(
            Finding(
                LEVEL_FAIL,
                CHECK_REVIEW_SHAPE,
                f"{record_path} review record: {', '.join(problems)} "
                f"(owner {PROMOTION_OWNER})",
            )
        )
    overdue_days = 0
    if next_due is not None and next_due < today:
        overdue_days = (today - next_due).days
        findings.append(
            Finding(
                LEVEL_FAIL,
                CHECK_REVIEW,
                f"documentation review by {owner} was last done "
                f"{last_review.isoformat() if last_review else 'never'}; next due "
                f"{next_due.isoformat()} is overdue by {overdue_days} day(s); "
                f"report {report or '<missing>'}; run "
                "`roadmap.py docs-audit --due` (owner 394)",
            )
        )
    if report:
        report_path = root / report
        if not report_path.is_file():
            findings.append(
                Finding(
                    LEVEL_FAIL,
                    CHECK_REVIEW,
                    f"the review record names report {report!r}, which does not "
                    f"exist; a review that produced no report is not a review "
                    f"(owner {PROMOTION_OWNER})",
                )
            )
        elif last_review is not None:
            try:
                report_text = report_path.read_text(encoding="utf-8")
            except READ_ERRORS as exc:
                report_text = ""
                logger.warning("cannot read %s: %s", report_path, exc)
            if last_review.isoformat() not in report_text:
                findings.append(
                    Finding(
                        LEVEL_FAIL,
                        CHECK_REVIEW,
                        f"the review record's last_review "
                        f"{last_review.isoformat()} is not evidenced in report "
                        f"{report!r}; moving the date without a sweep is not a "
                        f"review (owner {PROMOTION_OWNER})",
                    )
                )
    return ReviewState(
        record_path=record_path,
        present=True,
        owner=owner,
        cadence_days=cadence_days,
        last_review=last_review,
        next_due=next_due,
        scope=scope,
        report=report,
        overdue_days=overdue_days,
    )


def docs_audit_result(
    root: Path,
    today: date | None = None,
) -> DocsAuditResult:
    """Return the read-only review-cadence gate's answer.

    Nothing is acquired and nothing is written; the answer is derived from
    ``docs/00-overview/doc-maintenance-rules.md`` and the report it names. Task
    ``391`` consumes this object, so the acceptance gate and the CLI cannot
    disagree.
    """
    findings: list[Finding] = []
    state = _review_state(root, today or date.today(), findings)
    return DocsAuditResult(review=state, findings=tuple(findings))


def review_cadence_findings(
    root: Path,
    today: date | None = None,
) -> list[Finding]:
    """Return the review-cadence facts as the check lane publishes them.

    Every fact is a ``WARN`` here, including a malformed record: the class is
    never promoted in ``check`` because the shared lane must not redden for
    unrelated work. The hard failure is ``roadmap.py docs-audit --due`` and
    task 391's acceptance gate, which consume ``docs_audit_result`` directly.
    """
    result = docs_audit_result(root, today)
    return [
        Finding(LEVEL_WARN, finding.check, finding.detail)
        for finding in result.findings
    ]
