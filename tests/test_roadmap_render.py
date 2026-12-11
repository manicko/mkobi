"""Contract tests for the generated living roadmap region.

The module under test is ``.ai/tools/planning_render.py``. ``.ai/tools`` is put
on ``sys.path`` and every module is registered in ``sys.modules`` before
``exec_module``, the loader rule ``tests/test_planning_state.py`` records. Each
fixture is a miniature repository under ``tmp_path``: a registry, an objective
ledger, a task queue with retained ``done`` and cancelled records, and a
roadmap document whose hand prose must survive every render.

The assertions are semantic. A hierarchy test compares the *node and edge sets*
of the emitted diagram with the fixture, not its text, so a cosmetic rewrite
cannot hide a missing milestone or a duplicated task. The negative cases are
the deliverable: a stale and a tampered region must fail ``check``, every
injected Mermaid defect must be rejected, and a second render must be
byte-identical.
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
ROADMAP_PATH = _TOOLS / "roadmap.py"

REGISTRY_PATH = ".ai/roadmap.yaml"
OBJECTIVES_PATH = ".ai/objectives.yaml"
ROADMAP_DOC = "docs/ROADMAP.md"
TRACK_DOC = "docs/roadmap/r-pwf.md"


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
    """Return the renderer under test, loaded over the shared modules."""
    return _load("planning_render", RENDER_PATH)


@pytest.fixture(scope="module")
def roadmap(
    planning_state: types.ModuleType,
    planning_graph: types.ModuleType,
    planning_render: types.ModuleType,
) -> types.ModuleType:
    """Return the roadmap CLI, sharing the loaded planning modules."""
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


def _dump(document: Any) -> str:
    """Return one YAML document, preserving the author's key order."""
    return yaml.safe_dump(document, sort_keys=False, allow_unicode=True)


def _milestone(**overrides: Any) -> dict[str, Any]:
    """Return one registry milestone row."""
    record: dict[str, Any] = {
        "id": "M1",
        "track": "pwf",
        "title": "Milestone one",
        "status": "in-progress",
        "owner": "tech-lead",
        "review_by": date(2027, 6, 1),
        "accepts_when": ["One claim the milestone is accepted against"],
    }
    record.update(overrides)
    return record


def _objective(**overrides: Any) -> dict[str, Any]:
    """Return one objective in the canonical shape."""
    record: dict[str, Any] = {
        "id": "OBJ-001",
        "statement": "One durable objective.",
        "owner": "tech-lead",
        "milestone": "M1",
        "kind": "product",
        "scope": "The planning tooling.",
        "state": "active",
        "criteria": [
            {
                "id": "C1",
                "statement": "One criterion.",
                "mandatory": True,
                "requires_discovery": False,
            }
        ],
        "sources": [],
        "amendments": [],
    }
    record.update(overrides)
    return record


def _task(identifier: str, **overrides: Any) -> dict[str, Any]:
    """Return one task record in the live shape."""
    record: dict[str, Any] = {
        "id": identifier,
        "title": f"Task {identifier}",
        "type": "implementation",
        "status": "pending",
        "priority": "high",
        "roadmap_milestone": "M1",
    }
    record.update(overrides)
    return record


def _repository(
    tmp_path: Path,
    *,
    milestones: list[dict[str, Any]] | None = None,
    objectives: list[dict[str, Any]] | None = None,
    tasks: list[tuple[str, dict[str, Any]]] | None = None,
    roadmap_doc: bool = True,
    prose: str = "",
) -> Path:
    """Build a miniature repository and return its root."""
    root = tmp_path / "repo"
    _write(
        root,
        REGISTRY_PATH,
        _dump({
            "version": 1,
            "updated": date(2026, 12, 12),
            "tracks": {"pwf": TRACK_DOC},
            "milestones": milestones if milestones is not None else [_milestone()],
        }),
    )
    _write(
        root,
        OBJECTIVES_PATH,
        _dump({
            "version": 1,
            "objectives": objectives if objectives is not None else [],
        }),
    )
    for queue, record in tasks or [("todo", _task("001"))]:
        _write(
            root,
            f".ai/tasks/{queue}/{record['id']}-task.yaml",
            _dump(record),
        )
    _write(
        root,
        TRACK_DOC,
        "# Planning workflow\n\n## M1\n\n## M2\n\n## M3\n",
    )
    if roadmap_doc:
        _write(
            root,
            ROADMAP_DOC,
            f"""# Roadmap

{prose}Intro prose before the generated view.

## Now

<!-- BEGIN:now -->
<!-- END:now -->

{prose}Tail prose after the generated view.
""",
        )
    return root


def _corpus(
    planning_state: types.ModuleType,
    root: Path,
) -> Any:
    """Return the loaded corpus of one fixture repository."""
    return planning_state.load_corpus(root)


def _graph(
    planning_state: types.ModuleType,
    planning_graph: types.ModuleType,
    root: Path,
) -> Any:
    """Return the built graph of one fixture repository."""
    return planning_graph.build_graph(_corpus(planning_state, root))


def _composite_repository(tmp_path: Path, *, prose: str = "") -> Path:
    """Return the composite fixture: three current milestones and shared work."""
    milestones = [
        _milestone(id="M1", status="in-progress"),
        _milestone(id="M2", status="planned", owner="planner"),
        _milestone(
            id="M3",
            status="blocked",
            owner="maintainer",
            blocked_by="External approval",
        ),
    ]
    objectives = [
        _objective(id="OBJ-001", milestone="M1"),
        _objective(
            id="OBJ-002",
            milestone="M1",
            continuation={
                "kind": "acceptance_gate",
                "title": "Accept the composite",
                "owner": "validator",
            },
        ),
        _objective(
            id="OBJ-003",
            milestone="M2",
            state="deferred",
            continuation={
                "kind": "pending_decision",
                "title": "Adopt the second option",
                "owner": "planner",
                "decision_request": "Choose the option",
            },
            disposition={
                "decided_by": "maintainer",
                "decided_at": date(2026, 12, 1),
                "rationale": "The trigger has not arrived.",
                "reentry_when": "The dependency lands",
                "review_by": date(2027, 6, 1),
            },
        ),
        _objective(
            id="OBJ-004",
            milestone=None,
            milestone_authorisation="The maintainer admitted it outside a milestone",
            statement="An admitted non-milestone objective.",
        ),
    ]
    tasks = [
        ("todo", _task("001", objective="OBJ-001")),
        ("todo", _task("002", objective="OBJ-002", depends_on=["001"])),
        ("done", _task("003", objective="OBJ-001")),
        ("todo", _task("004", objective="OBJ-001", status="cancelled")),
        ("todo", _task("005", objective=["OBJ-001", "OBJ-002"])),
        ("todo", _task("007", roadmap_milestone="M1")),
        ("done", _task("008", roadmap_milestone="M2", objective="OBJ-003")),
        ("todo", _task("009", objective="OBJ-001", depends_on=["004"])),
        (
            "todo",
            _task(
                "010",
                roadmap_milestone="M2",
                objective="OBJ-003",
                depends_on=["001"],
            ),
        ),
        (
            "todo",
            _task(
                "011",
                objective="OBJ-001",
                title='Arrow --> inside a `tick` and a "quote"',
            ),
        ),
        (
            "todo",
            _task("006", roadmap_milestone="M3", blocked_by=["External approval"]),
        ),
    ]
    return _repository(
        tmp_path,
        milestones=milestones,
        objectives=objectives,
        tasks=tasks,
        prose=prose,
    )


# ---------------------------------------------------------------------------
# Semantic assertions
# ---------------------------------------------------------------------------


def _hierarchy(
    planning_state: types.ModuleType,
    planning_graph: types.ModuleType,
    planning_render: types.ModuleType,
    root: Path,
    milestone_id: str,
) -> Any:
    """Return the semantic view of one milestone's first hierarchy diagram."""
    graph = _graph(planning_state, planning_graph, root)
    milestone = graph.milestones[milestone_id]
    lines = planning_render.render_milestone_hierarchy(graph, milestone)
    diagrams = planning_render.mermaid_diagrams(lines)
    assert diagrams, "the hierarchy must contain a diagram"
    return planning_render.diagram_view(diagrams[0])


def test_composite_hierarchy_node_and_edge_sets(
    planning_state: types.ModuleType,
    planning_graph: types.ModuleType,
    planning_render: types.ModuleType,
    tmp_path: Path,
) -> None:
    """M1 renders exactly its objectives, tasks and backed gate nodes."""
    root = _composite_repository(tmp_path)
    view = _hierarchy(
        planning_state, planning_graph, planning_render, root, "M1"
    )
    expected_nodes = {
        "m_M1",
        "o_OBJ_001",
        "o_OBJ_002",
        "t_001",
        "t_002",
        "t_003",
        "t_004",
        "t_005",
        "t_007",
        "t_009",
        "t_011",
        "g_acceptance_OBJ_002",
        "g_blocker_009",
    }
    expected_edges = {
        ("m_M1", "-->", "o_OBJ_001"),
        ("m_M1", "-->", "o_OBJ_002"),
        ("m_M1", "-->", "t_007"),
        ("o_OBJ_001", "-->", "t_001"),
        ("o_OBJ_001", "-->", "t_003"),
        ("o_OBJ_001", "-->", "t_004"),
        ("o_OBJ_001", "-->", "t_005"),
        ("o_OBJ_001", "-->", "t_009"),
        ("o_OBJ_001", "-->", "t_011"),
        ("o_OBJ_002", "-->", "t_002"),
        ("o_OBJ_002", "-->", "t_005"),
        ("g_acceptance_OBJ_002", "-.->", "o_OBJ_002"),
        ("g_blocker_009", "-.->", "t_009"),
    }
    assert set(view.nodes) == expected_nodes
    assert len(view.nodes) == len(set(view.nodes)), "a node is defined twice"
    assert set(view.edges) == expected_edges
    # The shared task is one node with two membership edges, never two executions.
    assert view.nodes.count("t_005") == 1


def test_global_map_shows_every_current_milestone_and_unattached_objective(
    planning_state: types.ModuleType,
    planning_graph: types.ModuleType,
    planning_render: types.ModuleType,
    tmp_path: Path,
) -> None:
    """Every current milestone, plus the non-milestone objective, is a node."""
    root = _composite_repository(tmp_path)
    corpus = _corpus(planning_state, root)
    graph = planning_graph.build_graph(corpus)
    lines = planning_render.render_global_map(corpus, graph)
    view = planning_render.diagram_view(
        planning_render.mermaid_diagrams(lines)[0]
    )
    assert set(view.nodes) == {
        "m_M1",
        "m_M2",
        "m_M3",
        "o_OBJ_001",
        "o_OBJ_002",
        "o_OBJ_003",
        "o_OBJ_004",
    }
    assert set(view.edges) == {
        ("m_M1", "-->", "o_OBJ_001"),
        ("m_M1", "-->", "o_OBJ_002"),
        ("m_M2", "-->", "o_OBJ_003"),
    }
    # The non-milestone objective has no membership edge but is not omitted.
    assert not any(edge[2] == "o_OBJ_004" for edge in view.edges)


def test_dependency_graph_uses_scheduling_edges_only(
    planning_state: types.ModuleType,
    planning_graph: types.ModuleType,
    planning_render: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A cross-milestone edge is solid; a cancelled prerequisite is dashed."""
    root = _composite_repository(tmp_path)
    corpus = _corpus(planning_state, root)
    graph = planning_graph.build_graph(corpus)
    lines = planning_render.render_dependency_graphs(corpus, graph)
    view = planning_render.diagram_view(
        planning_render.mermaid_diagrams(lines)[0]
    )
    assert ("t_001", "-->", "t_002") in view.edges
    assert ("t_001", "-->", "t_010") in view.edges, "cross-milestone edge"
    assert ("t_004", "-.->", "t_009") in view.edges
    assert ("t_004", "-->", "t_009") not in view.edges, (
        "a cancelled prerequisite never satisfies a dependent"
    )
    assert ("g_external_006_0", "-.->", "t_006") in view.edges
    assert ("g_milestone_M3", "-.->", "t_006") in view.edges
    assert not any(
        node.startswith(("m_", "o_")) for node in view.nodes
    ), "membership nodes never enter the dependency graph"


def test_m2_decision_node_is_backed_by_the_stored_continuation(
    planning_state: types.ModuleType,
    planning_graph: types.ModuleType,
    planning_render: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A pending decision renders as a decision node, not as decoration."""
    root = _composite_repository(tmp_path)
    view = _hierarchy(
        planning_state, planning_graph, planning_render, root, "M2"
    )
    assert set(view.nodes) == {
        "m_M2",
        "o_OBJ_003",
        "t_008",
        "t_010",
        "d_OBJ_003",
    }
    assert ("d_OBJ_003", "-.->", "o_OBJ_003") in view.edges


def test_integrity_section_publishes_a_missing_continuation(
    planning_state: types.ModuleType,
    planning_graph: types.ModuleType,
    planning_render: types.ModuleType,
    tmp_path: Path,
) -> None:
    """An active objective with no continuation is rendered, never hidden."""
    root = _composite_repository(tmp_path)
    corpus = _corpus(planning_state, root)
    graph = planning_graph.build_graph(corpus)
    lines = planning_render.render_integrity_findings(corpus, graph)
    text = "\n".join(lines)
    assert "**continuity**" in text
    assert "`OBJ-004`" in text
    assert "no continuation" in text


def test_summary_names_a_real_next_action_for_every_milestone(
    planning_state: types.ModuleType,
    planning_graph: types.ModuleType,
    planning_render: types.ModuleType,
    tmp_path: Path,
) -> None:
    """No current milestone renders a bare ``-`` next action."""
    root = _composite_repository(tmp_path)
    corpus = _corpus(planning_state, root)
    graph = planning_graph.build_graph(corpus)
    lines = planning_render.render_summary(corpus, graph)
    rows = [line for line in lines if line.startswith("| [")]
    assert len(rows) == 3
    for row in rows:
        cells = [cell.strip() for cell in row.strip("|").split(" | ")]
        assert cells[-1] not in {"", "-"}, row
    assert any("Non-milestone and deferred work" in line for line in lines)


# ---------------------------------------------------------------------------
# Adversarial labels
# ---------------------------------------------------------------------------


def test_adversarial_titles_do_not_break_or_collide(
    planning_state: types.ModuleType,
    planning_graph: types.ModuleType,
    planning_render: types.ModuleType,
    tmp_path: Path,
) -> None:
    """Quotes, Unicode, an emoji and duplicate titles stay valid and distinct."""
    title = 'Quote " here \u2014 Unicode \u00e9 and \U0001f680 done'
    milestones = [
        _milestone(id="M1", title=title),
        _milestone(id="M2", title=title, status="planned", owner="planner"),
    ]
    objectives = [
        _objective(id="OBJ-001", milestone="M1", statement="Same title"),
        _objective(id="OBJ-002", milestone="M1", statement="Same title"),
    ]
    tasks = [
        (
            "todo",
            _task(
                "001",
                objective="OBJ-001",
                title="Arrow --> and a `backtick`",
            ),
        )
    ]
    root = _repository(
        tmp_path,
        milestones=milestones,
        objectives=objectives,
        tasks=tasks,
    )
    corpus = _corpus(planning_state, root)
    graph = planning_graph.build_graph(corpus)
    lines = planning_render.render_regions(corpus, graph)
    body = "\n".join(lines)
    assert title.split('"')[0] in body
    assert planning_render.validate_region(lines) == ()
    view = planning_render.diagram_view(
        planning_render.mermaid_diagrams(
            planning_render.render_milestone_hierarchy(
                graph, graph.milestones["M1"]
            )
        )[0]
    )
    assert "o_OBJ_001" in view.nodes and "o_OBJ_002" in view.nodes
    assert len(view.nodes) == len(set(view.nodes))
    task_node = next(
        line
        for line in planning_render.render_milestone_hierarchy(
            graph, graph.milestones["M1"]
        )
        if line.strip().startswith("t_001[")
    )
    assert "-->" not in task_node and "`" not in task_node


def test_escape_label_neutralises_the_label_breakers(
    planning_render: types.ModuleType,
) -> None:
    """A quote, a newline and an HTML tag cannot break a quoted label."""
    text = planning_render.escape_label(
        'line one\nline "two" <b>bold</b>\tend'
    )
    assert "\n" not in text
    assert '"' not in text
    assert "<b>" not in text
    assert "#quot;" in text


# ---------------------------------------------------------------------------
# Large milestone split
# ---------------------------------------------------------------------------


def test_large_milestone_splits_without_dropping_a_node(
    planning_state: types.ModuleType,
    planning_graph: types.ModuleType,
    planning_render: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A 62-task milestone renders panels whose task union is the whole set."""
    tasks = [
        ("todo", _task(f"{index:03d}", objective="OBJ-001", priority="normal"))
        for index in range(1, 63)
    ]
    root = _repository(
        tmp_path,
        objectives=[_objective(id="OBJ-001", milestone="M1")],
        tasks=tasks,
    )
    graph = _graph(planning_state, planning_graph, root)
    lines = planning_render.render_milestone_hierarchy(
        graph, graph.milestones["M1"]
    )
    headings = [line for line in lines if line.startswith("#### ")]
    assert any(line.startswith("#### OBJ-001") for line in headings)
    assert "#### Unassigned to an objective" in headings
    diagrams = planning_render.mermaid_diagrams(lines)
    assert len(diagrams) == 2
    seen: set[str] = set()
    for diagram in diagrams:
        seen.update(
            node
            for node in planning_render.diagram_view(diagram).nodes
            if node.startswith("t_")
        )
    assert seen == {f"t_{index:03d}" for index in range(1, 63)}


# ---------------------------------------------------------------------------
# Structural validator
# ---------------------------------------------------------------------------


def _diagram_of(
    planning_state: types.ModuleType,
    planning_graph: types.ModuleType,
    planning_render: types.ModuleType,
    tmp_path: Path,
) -> str:
    """Return one real emitted diagram for the validator smoke test."""
    root = _composite_repository(tmp_path)
    corpus = _corpus(planning_state, root)
    graph = planning_graph.build_graph(corpus)
    return planning_render.mermaid_diagrams(
        planning_render.render_regions(corpus, graph)
    )[0]


def test_validator_accepts_the_emitted_subset(
    planning_state: types.ModuleType,
    planning_graph: types.ModuleType,
    planning_render: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A real emitted diagram passes and the verdict never claims a render."""
    diagram = _diagram_of(
        planning_state, planning_graph, planning_render, tmp_path
    )
    assert planning_render.validate_mermaid_structure(diagram) == ()
    assert "render unverified" in planning_render.__doc__


@pytest.mark.parametrize(
    ("diagram", "expected"),
    [
        ('flowchart TD\n    A["x"', "unbalanced"),
        ('flowchart TD\n    A["x]', "unbalanced"),
        ("flowchart TD\n    A ==> B", "unknown arrow"),
        ('flowchart TD\n    A["x"]\n    A["y"]', "duplicate node id"),
        (
            'flowchart TD\n    A["x"]\n    classDef a fill:#fff\n    class A b',
            "undefined classDef",
        ),
        ('flowchart TD\n    A["one\n    two"]', "unbalanced"),
        ("flowchart TD\n    subgraph one\n    end", "subgraphs"),
        ('flowchart TD\n    A["<b>html</b>"]', "HTML"),
    ],
)
def test_validator_rejects_each_injected_defect(
    planning_render: types.ModuleType,
    diagram: str,
    expected: str,
) -> None:
    """Each structural defect is refused with its reason."""
    findings = planning_render.validate_mermaid_structure(diagram)
    assert findings, diagram
    assert all(finding.level == "FAIL" for finding in findings)
    assert any(expected in finding.detail for finding in findings), findings


# ---------------------------------------------------------------------------
# Region lifecycle in the CLI
# ---------------------------------------------------------------------------


def _render(roadmap: types.ModuleType, root: Path) -> int:
    """Run ``render`` and return its exit code."""
    return roadmap.command_render(root)


def _document_text(root: Path) -> str:
    """Return ``docs/ROADMAP.md`` as text."""
    return (root / ROADMAP_DOC).read_text(encoding="utf-8")


def _digest(path: Path) -> str:
    """Return the SHA-256 digest of one file."""
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_render_inserts_the_tree_and_preserves_hand_prose(
    planning_state: types.ModuleType,
    planning_graph: types.ModuleType,
    planning_render: types.ModuleType,
    roadmap: types.ModuleType,
    tmp_path: Path,
) -> None:
    """The region is inserted below the Now block; prose outside is untouched."""
    root = _composite_repository(tmp_path, prose="Hand prose line.\n\n")
    before = _document_text(root)
    assert planning_render.BEGIN_MARKER not in before
    assert _render(roadmap, root) == 0
    after = _document_text(root)
    assert "Hand prose line." in after
    assert "Intro prose before the generated view." in after
    assert "Tail prose after the generated view." in after
    region = roadmap.region_between(
        after.splitlines(),
        planning_render.BEGIN_MARKER,
        planning_render.END_MARKER,
    )
    assert region is not None
    now_end = after.splitlines().index("<!-- END:now -->")
    assert region.start > now_end
    assert after.splitlines()[region.start - 1] == "<!-- END:now -->"


def test_stale_region_fails_check(
    planning_state: types.ModuleType,
    planning_graph: types.ModuleType,
    planning_render: types.ModuleType,
    roadmap: types.ModuleType,
    tmp_path: Path,
) -> None:
    """State mutated without a render makes ``check`` name the tree region."""
    root = _composite_repository(tmp_path)
    assert _render(roadmap, root) == 0
    _write(
        root,
        ".ai/tasks/todo/012-extra.yaml",
        _dump(_task("012", objective="OBJ-001")),
    )
    findings = roadmap.run_checks(root)
    assert any(finding.check == "roadmap-tree" for finding in findings)
    assert any(finding.level == "FAIL" for finding in findings)


def test_tampered_region_fails_check(
    planning_state: types.ModuleType,
    planning_graph: types.ModuleType,
    planning_render: types.ModuleType,
    roadmap: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A hand-edited or structurally broken region fails ``check``."""
    root = _composite_repository(tmp_path)
    assert _render(roadmap, root) == 0
    lines, newline, trailing = roadmap.read_document(root / ROADMAP_DOC)
    region = roadmap.region_between(
        lines, planning_render.BEGIN_MARKER, planning_render.END_MARKER
    )
    assert region is not None
    target = next(
        index
        for index in range(region.start, region.stop)
        if '["' in lines[index]
    )
    lines[target] = '    t_001["broken label'
    roadmap.write_document(root / ROADMAP_DOC, lines, newline, trailing)
    findings = roadmap.run_checks(root)
    checks = {finding.check for finding in findings}
    assert "roadmap-tree" in checks
    assert planning_render.CHECK_MERMAID in checks
    assert all(
        finding.level == "FAIL"
        for finding in findings
        if finding.check in {"roadmap-tree", planning_render.CHECK_MERMAID}
    )


def test_second_render_is_byte_identical_and_check_is_read_only(
    planning_state: types.ModuleType,
    planning_graph: types.ModuleType,
    planning_render: types.ModuleType,
    roadmap: types.ModuleType,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Two renders are equal; a full check changes no planning file."""
    root = _composite_repository(tmp_path)
    assert _render(roadmap, root) == 0
    first = _digest(root / ROADMAP_DOC)
    capsys.readouterr()
    assert _render(roadmap, root) == 0
    assert _digest(root / ROADMAP_DOC) == first
    assert "already current" in capsys.readouterr().out
    watched = [
        root / REGISTRY_PATH,
        root / OBJECTIVES_PATH,
        root / ROADMAP_DOC,
        *sorted((root / ".ai/tasks").rglob("*.yaml")),
    ]
    before = {path: _digest(path) for path in watched}
    roadmap.run_checks(root)
    after = {path: _digest(path) for path in watched}
    assert before == after


def test_render_refuses_a_duplicated_tree_marker(
    planning_state: types.ModuleType,
    planning_graph: types.ModuleType,
    planning_render: types.ModuleType,
    roadmap: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A repeated marker pair is refused instead of guessed at."""
    root = _composite_repository(tmp_path)
    lines, newline, trailing = roadmap.read_document(root / ROADMAP_DOC)
    end = lines.index("<!-- END:now -->")
    lines[end + 1 : end + 1] = [
        planning_render.BEGIN_MARKER,
        planning_render.BEGIN_MARKER,
        planning_render.END_MARKER,
    ]
    roadmap.write_document(root / ROADMAP_DOC, lines, newline, trailing)
    before = _digest(root / ROADMAP_DOC)
    assert _render(roadmap, root) == roadmap.EXIT_FAIL
    assert _digest(root / ROADMAP_DOC) == before


# ---------------------------------------------------------------------------
# The live corpus
# ---------------------------------------------------------------------------


def test_live_region_is_current_and_idempotent(
    planning_state: types.ModuleType,
    planning_graph: types.ModuleType,
    planning_render: types.ModuleType,
    roadmap: types.ModuleType,
) -> None:
    """The committed region equals a fresh render, and a second is identical."""
    corpus = planning_state.load_corpus(_REPO_ROOT)
    graph = planning_graph.build_graph(corpus)
    first = planning_render.render_regions(corpus, graph)
    second = planning_render.render_regions(corpus, graph)
    assert first == second
    lines, _newline, _trailing = roadmap.read_document(
        _REPO_ROOT / ROADMAP_DOC
    )
    region = roadmap.region_between(
        lines, planning_render.BEGIN_MARKER, planning_render.END_MARKER
    )
    assert region is not None, "the live document must carry the generated region"
    assert lines[region.start : region.stop] == first
    assert planning_render.validate_region(first) == ()


def test_live_check_reports_no_tree_failure(
    roadmap: types.ModuleType,
    planning_render: types.ModuleType,
) -> None:
    """The live verdict has no tree or structural failure."""
    findings = roadmap.run_checks(_REPO_ROOT)
    assert [
        finding
        for finding in findings
        if finding.check in {"roadmap-tree", planning_render.CHECK_MERMAID}
    ] == []
