"""Contract tests for the documentation drift controls.

The module under test is ``.ai/tools/planning_docs.py``. ``.ai/tools`` is put on
``sys.path`` and every module is registered in ``sys.modules`` before
``exec_module``, the loader rule ``tests/test_planning_state.py`` records. Each
fixture is a miniature documentation tree under ``tmp_path``: documents with
frontmatter, a Markdown inventory table and a review record, plus the smallest
planning repository ``roadmap.py check`` needs.

The assertions are semantic and the negative cases are the deliverable: the
GitHub slug table, an injected broken link and anchor, the declared baseline
that warns and the stale exemption that fails, a missing frontmatter field, a
duplicate document id, an injected malformed record, a malformed Mermaid block,
a tampered generated region, every review-cadence exit code and a read-only
proof.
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
STATE_PATH = _TOOLS / "planning_state.py"
GRAPH_PATH = _TOOLS / "planning_graph.py"
RENDER_PATH = _TOOLS / "planning_render.py"
LIFECYCLE_PATH = _TOOLS / "planning_lifecycle.py"
WRITE_PATH = _TOOLS / "planning_write.py"
DOCS_PATH = _TOOLS / "planning_docs.py"
ROADMAP_PATH = _TOOLS / "roadmap.py"

REGISTRY_PATH = ".ai/roadmap.yaml"
OBJECTIVES_PATH = ".ai/objectives.yaml"
ROADMAP_DOC = "docs/ROADMAP.md"
TRACK_DOC = "docs/roadmap/r-pwf.md"
INVENTORY_PATH = "docs/00-overview/doc-maintenance-rules.md"
REPORT_PATH = "docs/00-overview/doc-review-2026-12.md"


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
def planning_state() -> types.ModuleType:
    """Return the canonical planning model."""
    return _load("planning_state", STATE_PATH)


@pytest.fixture(scope="module")
def planning_graph(
    planning_state: types.ModuleType,
) -> types.ModuleType:
    """Return the shared readiness and integrity engine."""
    return _load("planning_graph", GRAPH_PATH)


@pytest.fixture(scope="module")
def planning_render(
    planning_state: types.ModuleType,
    planning_graph: types.ModuleType,
) -> types.ModuleType:
    """Return the renderer whose Mermaid grammar this module consumes."""
    return _load("planning_render", RENDER_PATH)


@pytest.fixture(scope="module")
def planning_docs(
    planning_state: types.ModuleType,
    planning_render: types.ModuleType,
) -> types.ModuleType:
    """Return the documentation drift controls under test."""
    return _load("planning_docs", DOCS_PATH)


@pytest.fixture(scope="module")
def roadmap(
    planning_state: types.ModuleType,
    planning_graph: types.ModuleType,
    planning_render: types.ModuleType,
    planning_docs: types.ModuleType,
) -> types.ModuleType:
    """Return the roadmap CLI, sharing the loaded planning modules."""
    _load("planning_lifecycle", LIFECYCLE_PATH)
    _load("planning_write", WRITE_PATH)
    return _load("roadmap", ROADMAP_PATH)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


def _write(root: Path, relative: str, text: str) -> Path:
    """Write ``text`` at ``relative`` under ``root`` and return the path."""
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(textwrap.dedent(text).lstrip("\n"), encoding="utf-8")
    return path


def _document(identifier: str, body: str, *, related: tuple[str, ...] = ()) -> str:
    """Return one domain document with complete frontmatter."""
    entry = "".join(f"  - {item}\n" for item in related)
    related_block = (
        "related:\n" + entry if entry else "related: []\n"
    )
    return (
        "---\n"
        f"id: {identifier}\n"
        "domain: overview\n"
        "tags:\n"
        "  - testing\n"
        f"{related_block}"
        "---\n\n"
        f"# {identifier}\n\n"
        f"{body}\n"
    )


def _docs_tree(root: Path) -> Path:
    """Return the smallest documentation tree the classes read."""
    _write(root, "docs/00-overview/alpha.md", _document("alpha", "Alpha body."))
    _write(
        root,
        "docs/00-overview/beta.md",
        _document("beta", "## Present\n\n## Repeated\n\n## Repeated\n"),
    )
    _write(
        root,
        INVENTORY_PATH,
        _document("doc-maintenance-rules", "## Purpose\n\nProse.\n"),
    )
    return root


def _findings_by(
    findings: list[Any],
    check: str,
    level: str | None = None,
) -> list[Any]:
    """Return the findings of one class, optionally at one level."""
    return [
        finding
        for finding in findings
        if finding.check == check
        and (level is None or finding.level == level)
    ]


def _digest(path: Path) -> str:
    """Return the SHA-256 digest of one file."""
    return hashlib.sha256(path.read_bytes()).hexdigest()


# ---------------------------------------------------------------------------
# The slug table
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("heading", "slug"),
    [
        ("4. `idx_aggregated_data_dims_gin`", "4-idx_aggregated_data_dims_gin"),
        (
            "`CORS_ORIGINS` Is Required in Practice",
            "cors_origins-is-required-in-practice",
        ),
        (
            "`FORWARDED_ALLOW_IPS` (trusted proxy address)",
            "forwarded_allow_ips-trusted-proxy-address",
        ),
        (
            "2.1 The `stale_processing_reconciler` component",
            "21-the-stale_processing_reconciler-component",
        ),
        (
            "2.2 The `reconciler_heartbeat` Aggregate",
            "22-the-reconciler_heartbeat-aggregate",
        ),
        ("API: responsibilities (FastAPI)", "api-responsibilities-fastapi"),
    ],
)
def test_slug_keeps_the_underscore_and_drops_punctuation(
    planning_docs: types.ModuleType,
    heading: str,
    slug: str,
) -> None:
    """The five real anchors and a punctuation case resolve under GitHub's rule."""
    assert planning_docs.slugify(heading) == slug


def test_duplicate_headings_are_numbered_in_document_order(
    planning_docs: types.ModuleType,
) -> None:
    """A repeated heading gets ``-1`` and ``-2``, not a silent collision."""
    text = "# Notes\n\n## Notes\n\n## Notes\n"
    assert planning_docs.heading_slugs(text) == ("notes", "notes-1", "notes-2")


def test_duplicate_heading_collision_skips_a_taken_suffix(
    planning_docs: types.ModuleType,
) -> None:
    """A real ``notes-1`` heading pushes the second ``notes`` to ``notes-2``."""
    text = "# Notes\n\n## Notes-1\n\n## Notes\n"
    assert planning_docs.heading_slugs(text) == ("notes", "notes-1", "notes-2")


# ---------------------------------------------------------------------------
# Links and anchors
# ---------------------------------------------------------------------------


def test_injected_broken_link_fails(
    planning_docs: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A link to a missing file is a ``FAIL`` with its path and reason."""
    root = _docs_tree(tmp_path / "repo")
    _write(
        root,
        "docs/00-overview/alpha.md",
        _document("alpha", "See [missing](nope.md)."),
    )
    findings: list[Any] = []
    planning_docs.check_docs_links(root, findings, baseline=())
    failures = _findings_by(findings, planning_docs.CHECK_DOCS_LINK, "FAIL")
    assert any("docs/00-overview/alpha.md" in finding.detail for finding in failures)
    assert any("nope.md" in finding.detail for finding in failures)


def test_injected_broken_anchor_fails(
    planning_docs: types.ModuleType,
    tmp_path: Path,
) -> None:
    """An unknown anchor is a ``FAIL``; the duplicate-heading anchor resolves."""
    root = _docs_tree(tmp_path / "repo")
    _write(
        root,
        "docs/00-overview/alpha.md",
        _document(
            "alpha",
            "See [one](beta.md#present) and [two](beta.md#repeated-1) "
            "and [bad](beta.md#absent).",
        ),
    )
    findings: list[Any] = []
    planning_docs.check_docs_links(root, findings, baseline=())
    failures = _findings_by(findings, planning_docs.CHECK_DOCS_LINK, "FAIL")
    assert len(failures) == 1
    assert "#absent" in failures[0].detail


def test_declared_baseline_warns_and_a_stale_entry_fails(
    planning_docs: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A declared broken anchor warns; an entry that resolves is stale."""
    root = _docs_tree(tmp_path / "repo")
    _write(
        root,
        "docs/00-overview/alpha.md",
        _document(
            "alpha",
            "See [one](beta.md#present) and [bad](beta.md#absent).",
        ),
    )
    declared = (
        planning_docs.Baseline(
            "docs/00-overview/alpha.md",
            "beta.md#absent",
            "394",
        ),
    )
    findings: list[Any] = []
    planning_docs.check_docs_links(root, findings, baseline=declared)
    warnings = _findings_by(findings, planning_docs.CHECK_DOCS_LINK, "WARN")
    assert len(warnings) == 1
    assert "owner 394" in warnings[0].detail
    assert not _findings_by(findings, planning_docs.CHECK_DOCS_LINK, "FAIL")

    stale = (
        planning_docs.Baseline(
            "docs/00-overview/alpha.md",
            "beta.md#present",
            "394",
        ),
    )
    findings.clear()
    planning_docs.check_docs_links(root, findings, baseline=stale)
    failures = _findings_by(findings, planning_docs.CHECK_DOCS_LINK, "FAIL")
    assert any("stale baseline" in finding.detail for finding in failures)


def test_the_roadmap_documents_are_excluded_from_the_docs_wide_class(
    planning_docs: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A document another class owns is not reported twice."""
    root = _docs_tree(tmp_path / "repo")
    roadmap_doc = _write(
        root,
        ROADMAP_DOC,
        _document("roadmap", "See [missing](nope.md)."),
    )
    findings: list[Any] = []
    planning_docs.check_docs_links(
        root,
        findings,
        exclude=[roadmap_doc],
        baseline=(),
    )
    assert not [
        finding
        for finding in findings
        if finding.check == planning_docs.CHECK_DOCS_LINK
    ]


# ---------------------------------------------------------------------------
# Frontmatter and id integrity
# ---------------------------------------------------------------------------


def test_missing_frontmatter_field_fails(
    planning_docs: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A domain document without ``related`` is a ``FAIL`` naming the field."""
    root = _docs_tree(tmp_path / "repo")
    _write(
        root,
        "docs/00-overview/gamma.md",
        "---\nid: gamma\ndomain: overview\ntags:\n  - testing\n---\n\n# gamma\n",
    )
    findings: list[Any] = []
    planning_docs.check_frontmatter(root, findings, baseline=())
    failures = _findings_by(findings, planning_docs.CHECK_FRONTMATTER, "FAIL")
    assert any("gamma.md" in finding.detail for finding in failures)
    assert any("related" in finding.detail for finding in failures)


def test_duplicate_document_id_fails(
    planning_docs: types.ModuleType,
    tmp_path: Path,
) -> None:
    """Two documents claiming one id are a ``FAIL`` naming both."""
    root = _docs_tree(tmp_path / "repo")
    _write(
        root,
        "docs/00-overview/gamma.md",
        _document("alpha", "Gamma body."),
    )
    findings: list[Any] = []
    planning_docs.check_frontmatter(root, findings, baseline=())
    failures = _findings_by(findings, planning_docs.CHECK_FRONTMATTER, "FAIL")
    assert any("repeats document id 'alpha'" in finding.detail for finding in failures)


def test_root_entry_points_are_the_documented_exemption(
    planning_docs: types.ModuleType,
    tmp_path: Path,
) -> None:
    """``docs/README.md`` and ``docs/SPEC.md`` need no frontmatter block."""
    root = _docs_tree(tmp_path / "repo")
    _write(root, "docs/README.md", "# Documentation\n\nIndex.\n")
    _write(root, "docs/SPEC.md", "# Specification\n\nBody.\n")
    findings: list[Any] = []
    planning_docs.check_frontmatter(root, findings, baseline=())
    assert not [
        finding
        for finding in findings
        if finding.check == planning_docs.CHECK_FRONTMATTER
    ]


def test_dangling_related_entry_warns_on_the_baseline_and_fails_outside_it(
    planning_docs: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A declared dangling entry warns; the same defect outside fails."""
    root = _docs_tree(tmp_path / "repo")
    _write(
        root,
        "docs/00-overview/gamma.md",
        _document("gamma", "Gamma body.", related=("nope",)),
    )
    findings: list[Any] = []
    planning_docs.check_frontmatter(root, findings, baseline=())
    assert any(
        "nope" in finding.detail
        for finding in _findings_by(findings, planning_docs.CHECK_FRONTMATTER, "FAIL")
    )

    declared = (
        planning_docs.Baseline("docs/00-overview/gamma.md", "nope", "394"),
    )
    findings.clear()
    planning_docs.check_frontmatter(root, findings, baseline=declared)
    warnings = _findings_by(findings, planning_docs.CHECK_FRONTMATTER, "WARN")
    assert len(warnings) == 1
    assert "owner 394" in warnings[0].detail

    findings.clear()
    planning_docs.check_frontmatter(
        root,
        findings,
        baseline=(planning_docs.Baseline("docs/00-overview/beta.md", "nope", "394"),),
    )
    assert any(
        "stale baseline" in finding.detail
        for finding in _findings_by(findings, planning_docs.CHECK_FRONTMATTER, "FAIL")
    )


# ---------------------------------------------------------------------------
# Inventory and review record
# ---------------------------------------------------------------------------


def test_unclassified_document_warns_on_the_baseline_and_fails_outside_it(
    planning_docs: types.ModuleType,
    tmp_path: Path,
) -> None:
    """The absent inventory makes every document a declared ``WARN``."""
    root = _docs_tree(tmp_path / "repo")
    findings: list[Any] = []
    planning_docs.check_inventory(root, findings, baseline=())
    failures = _findings_by(findings, planning_docs.CHECK_INVENTORY, "FAIL")
    assert any("alpha.md" in finding.detail for finding in failures)

    declared = (
        planning_docs.Baseline("docs/00-overview/alpha.md", "", "394"),
        planning_docs.Baseline("docs/00-overview/beta.md", "", "394"),
        planning_docs.Baseline(INVENTORY_PATH, "", "394"),
    )
    findings.clear()
    planning_docs.check_inventory(root, findings, baseline=declared)
    warnings = _findings_by(findings, planning_docs.CHECK_INVENTORY, "WARN")
    assert len(warnings) == 3
    assert all("owner 394" in finding.detail for finding in warnings)
    assert not _findings_by(findings, planning_docs.CHECK_INVENTORY, "FAIL")


def test_inventory_classifies_documents_and_a_source_must_exist(
    planning_docs: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A covered document is clean; an entry naming no source warns."""
    root = _docs_tree(tmp_path / "repo")
    _write(
        root,
        INVENTORY_PATH,
        """# Documentation rules

## Documentation inventory

| category | owner | source | check | cadence |
| --- | --- | --- | --- | --- |
| overview | tech-lead | docs/00-overview/ | docs-link | monthly |
| missing | tech-lead | docs/99-absent/ | docs-link | monthly |
""",
    )
    findings: list[Any] = []
    planning_docs.check_inventory(root, findings, baseline=())
    failures = _findings_by(findings, planning_docs.CHECK_INVENTORY, "FAIL")
    # docs/README.md and docs/SPEC.md do not exist in this fixture; every
    # document under 00-overview is classified.
    assert not any("00-overview" in finding.detail for finding in failures)
    warnings = _findings_by(findings, planning_docs.CHECK_INVENTORY, "WARN")
    assert any("docs/99-absent/" in finding.detail for finding in warnings)
    assert not _findings_by(
        findings,
        planning_docs.CHECK_INVENTORY_SHAPE,
        "FAIL",
    )


def test_malformed_inventory_header_is_a_shape_failure(
    planning_docs: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A table with the wrong header is refused, not read as absent."""
    root = _docs_tree(tmp_path / "repo")
    _write(
        root,
        INVENTORY_PATH,
        """# Documentation rules

## Documentation inventory

| area | owner |
| --- | --- |
| overview | tech-lead |
""",
    )
    findings: list[Any] = []
    planning_docs.check_inventory(root, findings, baseline=())
    failures = _findings_by(findings, planning_docs.CHECK_INVENTORY_SHAPE, "FAIL")
    assert failures
    assert "published header" in failures[0].detail


# ---------------------------------------------------------------------------
# Review cadence and the docs-audit gate
# ---------------------------------------------------------------------------


def _record_document(
    *,
    last_review: str = "2026-12-11",
    next_due: str = "2030-01-11",
    report: str = REPORT_PATH,
) -> str:
    """Return the inventory document with one review record row."""
    return f"""# Documentation rules

## Documentation inventory

| category | owner | source | check | cadence |
| --- | --- | --- | --- | --- |
| overview | tech-lead | docs/00-overview/ | docs-link | monthly |

## Ownership and review cadence

| owner | cadence_days | last_review | next_due | scope | report |
| --- | --- | --- | --- | --- | --- |
| tech-lead | 31 | {last_review} | {next_due} | key documents | {report} |
"""


def _audit_tree(tmp_path: Path, name: str = "repo") -> Path:
    """Return a documentation tree with a current review record and its report."""
    root = _docs_tree(tmp_path / name)
    _write(root, INVENTORY_PATH, _record_document())
    _write(
        root,
        REPORT_PATH,
        "# Review 2026-12\n\nSwept 2026-12-11. One routed finding.\n",
    )
    return root


def test_docs_audit_is_current_on_a_complete_record(
    planning_docs: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A record whose report evidences the date and whose due date is ahead exits 0."""
    root = _audit_tree(tmp_path)
    result = planning_docs.docs_audit_result(root, today=date(2027, 1, 1))
    assert result.current
    assert result.exit_code == 0
    assert result.review is not None
    assert result.review.owner == "tech-lead"
    assert result.review.next_due == date(2030, 1, 11)


def test_docs_audit_fails_when_the_due_date_elapsed(
    planning_docs: types.ModuleType,
    tmp_path: Path,
) -> None:
    """An elapsed due date exits 1 and names the reviewer and the days."""
    root = _audit_tree(tmp_path)
    result = planning_docs.docs_audit_result(root, today=date(2030, 2, 10))
    assert result.exit_code == 1
    assert result.review is not None
    assert result.review.overdue_days == 30
    assert "tech-lead" in result.findings[0].detail


def test_docs_audit_fails_when_the_record_is_missing(
    planning_docs: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A missing record exits 1 and names the owner, the policy and the gate."""
    root = _docs_tree(tmp_path / "repo")
    result = planning_docs.docs_audit_result(root, today=date(2027, 1, 1))
    assert result.exit_code == 1
    assert any(
        "no documentation review record" in finding.detail
        for finding in result.findings
    )
    assert any("roadmap.py docs-audit --due" in finding.detail for finding in result.findings)


def test_docs_audit_fails_when_the_report_is_missing(
    planning_docs: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A record naming an absent report exits 1."""
    root = _docs_tree(tmp_path / "repo")
    _write(root, INVENTORY_PATH, _record_document())
    result = planning_docs.docs_audit_result(root, today=date(2027, 1, 1))
    assert result.exit_code == 1
    assert any("does not exist" in finding.detail for finding in result.findings)


def test_docs_audit_fails_on_a_date_only_bump(
    planning_docs: types.ModuleType,
    tmp_path: Path,
) -> None:
    """Moving the date without a report that evidences it exits 1."""
    root = _audit_tree(tmp_path)
    _write(
        root,
        REPORT_PATH,
        "# Review\n\nSwept 2026-01-01. Then the date moved.\n",
    )
    result = planning_docs.docs_audit_result(root, today=date(2027, 1, 1))
    assert result.exit_code == 1
    assert any(
        "not evidenced in report" in finding.detail for finding in result.findings
    )


def test_malformed_review_record_is_a_shape_failure(
    planning_docs: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A review row whose date is not ISO is refused, not read as current."""
    root = _docs_tree(tmp_path / "repo")
    _write(root, INVENTORY_PATH, _record_document(last_review="yesterday"))
    result = planning_docs.docs_audit_result(root, today=date(2027, 1, 1))
    assert result.exit_code == 1
    assert any(
        finding.check == planning_docs.CHECK_REVIEW_SHAPE
        for finding in result.findings
    )


def test_review_cadence_warns_and_never_fails_the_shared_lane(
    planning_docs: types.ModuleType,
    tmp_path: Path,
) -> None:
    """The check lane keeps the same fact as a warning with owner and due date."""
    root = _docs_tree(tmp_path / "repo")
    findings = planning_docs.review_cadence_findings(root)
    assert findings
    assert all(finding.level == "WARN" for finding in findings)
    assert any("next due 2027-01-11" in finding.detail for finding in findings)
    assert all("owner 394" in finding.detail for finding in findings)


# ---------------------------------------------------------------------------
# Generated regions, Mermaid and the record schema
# ---------------------------------------------------------------------------


def test_structurally_invalid_mermaid_fails_and_never_claims_a_render(
    planning_docs: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A bad construct fails through the renderer's validator, not a second one."""
    root = _docs_tree(tmp_path / "repo")
    _write(
        root,
        "docs/00-overview/diagram.md",
        _document(
            "diagram",
            # `---` is a plain link, outside ALLOWED_EDGE_FORMS; `==>` is an allowed orchestration arrow since 410.
            "```mermaid\nflowchart TD\n    A[\"x\"]\n    A --- B\n```\n",
        ),
    )
    findings: list[Any] = []
    planning_docs.check_generated_freshness(root, findings)
    failures = _findings_by(findings, planning_docs.planning_render.CHECK_MERMAID)
    assert failures
    assert all(finding.level == "FAIL" for finding in failures)
    assert "render unverified" in failures[0].detail


def test_a_valid_generated_diagram_passes(
    planning_docs: types.ModuleType,
    tmp_path: Path,
) -> None:
    """The emitted subset is accepted and reports nothing."""
    root = _docs_tree(tmp_path / "repo")
    _write(
        root,
        "docs/00-overview/diagram.md",
        _document(
            "diagram",
            '```mermaid\nflowchart TD\n    A["x"]\n    B["y"]\n    A --> B\n```\n',
        ),
    )
    findings: list[Any] = []
    planning_docs.check_generated_freshness(root, findings)
    assert not _findings_by(findings, planning_docs.planning_render.CHECK_MERMAID)


def test_an_injected_malformed_record_fails_while_the_live_corpus_is_clean(
    planning_state: types.ModuleType,
    planning_docs: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A duplicate key is a ``FAIL``; the live corpus carries none."""
    live = planning_state.check_corpus(_REPO_ROOT)
    assert [finding for finding in live if finding.level == "FAIL"] == []

    root = tmp_path / "repo"
    _write(
        root,
        REGISTRY_PATH,
        """version: 1
version: 2
milestones: []
""",
    )
    corpus = planning_state.load_corpus(root)
    findings: list[Any] = []
    planning_docs.check_records(corpus, findings)
    assert any(
        finding.check == planning_state.CHECK_DUPLICATE_KEY
        and finding.level == "FAIL"
        for finding in findings
    )


def test_a_malformed_documentation_impact_is_refused(
    planning_state: types.ModuleType,
    planning_docs: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A28: a malformed impact declaration never enters the corpus.

    The refusal is the record's own shape finding (a ``WARN`` for the life of
    the compatibility window); completeness of the obligation is task 391's
    acceptance gate, not a bulk warning here.
    """
    root = tmp_path / "repo"
    _write(
        root,
        REGISTRY_PATH,
        yaml.safe_dump(
            {"version": 1, "tracks": {}, "milestones": []},
            sort_keys=False,
        ),
    )
    _write(
        root,
        ".ai/tasks/todo/001-task.yaml",
        yaml.safe_dump(
            {
                "id": "001",
                "title": "Task one",
                "type": "implementation",
                "status": "pending",
                "priority": "high",
                "documentation_impact": 42,
            },
            sort_keys=False,
        ),
    )
    corpus = planning_state.load_corpus(root)
    assert [record.id for record in corpus.tasks] == []
    findings: list[Any] = []
    planning_docs.check_records(corpus, findings)
    assert any(
        finding.check == planning_state.CHECK_RECORD_SHAPE
        and finding.level == "WARN"
        and "documentation_impact" in finding.detail
        for finding in findings
    )


# ---------------------------------------------------------------------------
# The check lane and the CLI
# ---------------------------------------------------------------------------


def _milestone(**overrides: Any) -> dict[str, Any]:
    """Return one registry milestone row."""
    record: dict[str, Any] = {
        "id": "M1",
        "track": "pwf",
        "title": "Milestone one",
        "status": "in-progress",
        "owner": "tech-lead",
        "review_by": date(2027, 6, 1),
        "accepts_when": ["One claim"],
    }
    record.update(overrides)
    return record


def _repository(tmp_path: Path) -> Path:
    """Return the smallest repository ``roadmap.py check`` accepts."""
    root = tmp_path / "repo"
    _write(
        root,
        REGISTRY_PATH,
        yaml.safe_dump(
            {
                "version": 1,
                "updated": date(2026, 12, 12),
                "tracks": {"pwf": TRACK_DOC},
                "milestones": [_milestone()],
            },
            sort_keys=False,
        ),
    )
    _write(
        root,
        OBJECTIVES_PATH,
        yaml.safe_dump({"version": 1, "objectives": []}, sort_keys=False),
    )
    _write(
        root,
        ".ai/tasks/todo/001-task.yaml",
        yaml.safe_dump(
            {
                "id": "001",
                "title": "Task one",
                "type": "implementation",
                "status": "pending",
                "priority": "high",
                "roadmap_milestone": "M1",
            },
            sort_keys=False,
        ),
    )
    _write(root, TRACK_DOC, "# Planning workflow\n\n## M1\n")
    _write(
        root,
        ROADMAP_DOC,
        "# Roadmap\n\n<!-- BEGIN:now -->\n<!-- END:now -->\n",
    )
    return root


def test_tampered_generated_region_fails_through_the_entry_point(
    roadmap: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A hand-edited generated region is a ``FAIL`` from ``run_checks``."""
    root = _repository(tmp_path)
    assert roadmap.command_render(root) == 0
    text = (root / ROADMAP_DOC).read_text(encoding="utf-8")
    assert "<!-- BEGIN:roadmap-tree -->" in text
    tampered = text.replace('["', '["tampered ', 1)
    (root / ROADMAP_DOC).write_text(tampered, encoding="utf-8")
    findings = roadmap.run_checks(root)
    assert any(finding.check == "roadmap-tree" for finding in findings)
    assert any(
        finding.level == "FAIL"
        for finding in findings
        if finding.check == "roadmap-tree"
    )


def test_docs_audit_command_exit_codes(
    roadmap: types.ModuleType,
    planning_docs: types.ModuleType,
    tmp_path: Path,
) -> None:
    """The CLI exits 0 on a current record and 1 on each defective one."""
    current = _audit_tree(tmp_path, name="current")
    _write(
        current,
        INVENTORY_PATH,
        _record_document(next_due="2030-01-11"),
    )
    assert roadmap.command_docs_audit(current) == 0

    overdue = _audit_tree(tmp_path, name="overdue")
    _write(
        overdue,
        INVENTORY_PATH,
        _record_document(next_due="2020-01-11"),
    )
    assert roadmap.command_docs_audit(overdue) == 1


def test_check_and_docs_audit_are_read_only(
    roadmap: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A check and an audit leave every planning and documentation file unchanged."""
    root = _repository(tmp_path)
    assert roadmap.command_render(root) == 0
    _write(root, INVENTORY_PATH, _record_document())
    _write(root, REPORT_PATH, "# Review\n\nSwept 2026-12-11.\n")
    watched = [
        root / REGISTRY_PATH,
        root / OBJECTIVES_PATH,
        root / ROADMAP_DOC,
        root / INVENTORY_PATH,
        root / REPORT_PATH,
        *sorted((root / ".ai/tasks").rglob("*.yaml")),
    ]
    before = {path: _digest(path) for path in watched}
    roadmap.run_checks(root)
    roadmap.command_docs_audit(root)
    after = {path: _digest(path) for path in watched}
    assert before == after
