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
        (
            "done",
            _task(
                "008", roadmap_milestone="M2", objective="OBJ-003", depends_on=["001"]
            ),
        ),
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
        (
            "todo",
            _task(
                "012",
                objective="OBJ-001",
                type="verification",
                verifies=["003"],
                depends_on=["003"],
                blocked_by=["Live test data"],
            ),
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
    view = _hierarchy(planning_state, planning_graph, planning_render, root, "M1")
    expected_nodes = {
        "m_M1",
        "o_OBJ_001",
        "o_OBJ_002",
        "t_001",
        "t_002",
        "t_005",
        "t_007",
        "t_009",
        "t_011",
        "t_012",
        "g_acceptance_OBJ_002",
        "g_blocker_009",
        "g_external_012_0",
    }
    expected_edges = {
        ("m_M1", "-->", "o_OBJ_001"),
        ("m_M1", "-->", "o_OBJ_002"),
        ("m_M1", "-->", "t_007"),
        ("o_OBJ_001", "-->", "t_001"),
        ("o_OBJ_001", "-->", "t_005"),
        ("o_OBJ_001", "-->", "t_009"),
        ("o_OBJ_001", "-->", "t_011"),
        ("o_OBJ_001", "-->", "t_012"),
        ("o_OBJ_002", "-->", "t_002"),
        ("o_OBJ_002", "-->", "t_005"),
        ("g_acceptance_OBJ_002", "-.->", "o_OBJ_002"),
        ("g_blocker_009", "-.->", "t_009"),
        ("g_external_012_0", "-.->", "t_012"),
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
    view = planning_render.diagram_view(planning_render.mermaid_diagrams(lines)[0])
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
    view = planning_render.diagram_view(planning_render.mermaid_diagrams(lines)[0])
    assert ("t_001", "-->", "t_002") in view.edges
    assert ("t_001", "-->", "t_010") in view.edges, "cross-milestone edge"
    assert ("g_prerequisite_009_0", "-.->", "t_009") in view.edges
    assert "prerequisite 004 is cancelled" in "\n".join(lines)
    assert {"t_003", "t_004", "t_008"}.isdisjoint(view.nodes)
    assert ("g_external_012_0", "-.->", "t_012") in view.edges
    assert ("g_external_006_0", "-.->", "t_006") in view.edges
    assert ("g_milestone_M3", "-.->", "t_006") in view.edges
    assert not any(node.startswith(("m_", "o_")) for node in view.nodes), (
        "membership nodes never enter the dependency graph"
    )


def test_m2_decision_node_is_backed_by_the_stored_continuation(
    planning_state: types.ModuleType,
    planning_graph: types.ModuleType,
    planning_render: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A pending decision renders as a decision node, not as decoration."""
    root = _composite_repository(tmp_path)
    view = _hierarchy(planning_state, planning_graph, planning_render, root, "M2")
    assert set(view.nodes) == {
        "m_M2",
        "o_OBJ_003",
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
            planning_render.render_milestone_hierarchy(graph, graph.milestones["M1"])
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
    text = planning_render.escape_label('line one\nline "two" <b>bold</b>\tend')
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
    lines = planning_render.render_milestone_hierarchy(graph, graph.milestones["M1"])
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
    diagram = _diagram_of(planning_state, planning_graph, planning_render, tmp_path)
    assert planning_render.validate_mermaid_structure(diagram) == ()
    assert "render unverified" in planning_render.__doc__


@pytest.mark.parametrize(
    ("diagram", "expected"),
    [
        ('flowchart TD\n    A["x"', "unbalanced"),
        ('flowchart TD\n    A["x]', "unbalanced"),
        ('flowchart TD\n    A["x"]\n    A["y"]', "duplicate node id"),
        (
            'flowchart TD\n    A["x"]\n    classDef a fill:#fff\n    class A b',
            "undefined classDef",
        ),
        ('flowchart TD\n    A["one\n    two"]', "unbalanced"),
        ("flowchart TD\n    subgraph one\n    end", "subgraphs"),
        ('flowchart TD\n    A["<b>html</b>"]', "HTML"),
        ("flowchart TD\n    A --- B", "unknown arrow"),
        (
            'flowchart TD\n    A["x"]\n    B["y"]\n    A ==>|carries| B',
            "outside [A-Za-z0-9_]",
        ),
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
        ".ai/tasks/todo/013-extra.yaml",
        _dump(_task("013", objective="OBJ-001")),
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
        index for index in range(region.start, region.stop) if '["' in lines[index]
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
    lines, _newline, _trailing = roadmap.read_document(_REPO_ROOT / ROADMAP_DOC)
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


# ---------------------------------------------------------------------------
# Execution-batch hierarchy, internal graph and next actions (task 410)
# ---------------------------------------------------------------------------

#: SHA-256 of the live ``roadmap-tree`` region, byte for byte.
#: The pin equals the region at the committed revision: a closure that moves a
#: task between queues re-renders and re-pins in the same commit, and the closure
#: helper refuses a stale pin with ``RENDER-PIN-STALE``. The rule is stated once
#: in the ``Closure`` clause of ``docs/00-overview/development-process.md``; this
#: constant carries the value, not the contract.
LIVE_REGION_SHA256 = "309155f9098bfed032138d984098f83027c343197b55e580dce0c372357c8deb"


def _batch_parent(**overrides: Any) -> dict[str, Any]:
    """Return one batch parent in the shape the schema asks an author for."""
    record = _task(
        "010",
        title="Batch ten",
        type="batch",
        status="in-progress",
        roadmap_milestone="M1",
        objective=["OBJ-001", "OBJ-002"],
        executor="tech-lead",
        acceptance_criteria=["The integrated outcome is accepted once."],
        batch_context={"constraints": ["One implementor at a time."]},
    )
    record.update(overrides)
    return record


def _member(identifier: str, **overrides: Any) -> dict[str, Any]:
    """Return one batch member naming its parent."""
    record = _task(
        identifier,
        title=f"Member {identifier}",
        roadmap_milestone="M1",
        objective="OBJ-001",
        batch_parent="010",
    )
    record.update(overrides)
    return record


def _batch_repository(
    tmp_path: Path,
    *,
    members_done: bool = False,
    independents: bool = True,
) -> Path:
    """Return a milestone with one two-objective batch and two independent tasks.

    The batch has four members: a three-task chain (``011 -> 012 -> 013``) and
    an independent member ``014`` whose only prerequisite is the external
    ``Maintainer input``. The two independent tasks are ``020`` (objective
    ``OBJ-002``) and ``021`` (no objective, so it attaches to the milestone).
    """
    member_status = "done" if members_done else "pending"
    tasks: list[tuple[str, dict[str, Any]]] = [
        ("todo", _batch_parent()),
        (
            "todo",
            _member("011", status=member_status, objective="OBJ-001"),
        ),
        (
            "todo",
            _member(
                "012",
                status=member_status,
                objective="OBJ-001",
                depends_on=["011"],
            ),
        ),
        (
            "todo",
            _member(
                "013",
                status=member_status,
                objective="OBJ-002",
                depends_on=["012"],
            ),
        ),
        (
            "todo",
            _member(
                "014",
                status=member_status,
                objective="OBJ-002",
                blocked_by=["Maintainer input"],
            ),
        ),
    ]
    if independents:
        tasks.extend([
            (
                "todo",
                _task("020", title="Independent two", objective="OBJ-002"),
            ),
            (
                "todo",
                _task("021", title="Independent leftover"),
            ),
        ])
    return _repository(
        tmp_path,
        objectives=[
            _objective(id="OBJ-001", milestone="M1"),
            _objective(id="OBJ-002", milestone="M1"),
        ],
        tasks=tasks,
    )


def _milestone_diagrams(
    planning_state: types.ModuleType,
    planning_graph: types.ModuleType,
    planning_render: types.ModuleType,
    root: Path,
) -> list[Any]:
    """Return the views of one milestone's hierarchy and internal graphs."""
    graph = _graph(planning_state, planning_graph, root)
    lines = planning_render.render_milestone_hierarchy(graph, graph.milestones["M1"])
    return [
        planning_render.diagram_view(diagram)
        for diagram in planning_render.mermaid_diagrams(lines)
    ]


def test_batch_hierarchy_draws_parent_members_and_membership_edges(
    planning_state: types.ModuleType,
    planning_graph: types.ModuleType,
    planning_render: types.ModuleType,
    tmp_path: Path,
) -> None:
    """The hierarchy is ``M1 -> objectives -> batch parent =>> members``."""
    root = _batch_repository(tmp_path)
    views = _milestone_diagrams(planning_state, planning_graph, planning_render, root)
    hierarchy = views[0]
    expected_nodes = {
        "m_M1",
        "o_OBJ_001",
        "o_OBJ_002",
        "b_010",
        "t_011",
        "t_012",
        "t_013",
        "t_014",
        "t_020",
        "t_021",
        "g_external_014_0",
    }
    expected_edges = {
        # Membership: a milestone or objective holds what belongs to it.
        ("m_M1", "-->", "o_OBJ_001"),
        ("m_M1", "-->", "o_OBJ_002"),
        ("o_OBJ_001", "-->", "b_010"),
        ("o_OBJ_002", "-->", "t_020"),
        ("m_M1", "-->", "t_021"),
        # Orchestration: the parent is the dispatch entry for each member.
        ("b_010", "==>", "t_011"),
        ("b_010", "==>", "t_012"),
        ("b_010", "==>", "t_013"),
        ("b_010", "==>", "t_014"),
        # External gate: a member's non-task prerequisite.
        ("g_external_014_0", "-.->", "t_014"),
    }
    assert set(hierarchy.nodes) == expected_nodes
    assert len(hierarchy.nodes) == len(set(hierarchy.nodes)), "a node is defined twice"
    assert set(hierarchy.edges) == expected_edges
    # A member is rendered exactly once, under its parent, never at the
    # objective level.
    assert hierarchy.nodes.count("t_014") == 1
    assert hierarchy.nodes.count("b_010") == 1
    assert not any(edge[2] == "t_014" and edge[1] == "-->" for edge in hierarchy.edges)


def test_the_three_edge_forms_appear_exactly_where_specified(
    planning_state: types.ModuleType,
    planning_graph: types.ModuleType,
    planning_render: types.ModuleType,
    tmp_path: Path,
) -> None:
    """Membership, orchestration and scheduling are each in their own diagram."""
    root = _batch_repository(tmp_path)
    views = _milestone_diagrams(planning_state, planning_graph, planning_render, root)
    hierarchy, internal = views[0], views[1]
    # Orchestration is only a thick edge from a parent to its own members.
    orchestration = {
        (source, target) for source, arrow, target in hierarchy.edges if arrow == "==>"
    }
    assert orchestration == {
        ("b_010", "t_011"),
        ("b_010", "t_012"),
        ("b_010", "t_013"),
        ("b_010", "t_014"),
    }
    assert not any(
        arrow == "==>" and source != "b_010"
        for source, arrow, target in hierarchy.edges
    ), "orchestration never leaves a member or runs between siblings"

    # Membership is only a solid edge; no member is placed at the objective level.
    membership = {
        (source, target) for source, arrow, target in hierarchy.edges if arrow == "-->"
    }
    assert ("o_OBJ_001", "b_010") in membership
    assert ("m_M1", "o_OBJ_001") in membership

    # The independent-member external gate is drawn in the internal graph.
    assert ("g_external_014_0", "-.->", "t_014") in internal.edges
    assert {"t_011", "t_012", "t_013", "t_014"} <= set(internal.nodes)
    assert ("t_011", "-->", "t_012") in internal.edges
    assert ("t_012", "-->", "t_013") in internal.edges
    assert not any(node.startswith(("b_", "m_", "o_")) for node in internal.nodes), (
        "the internal graph uses the dependency convention, not the hierarchy one"
    )
    assert not any(arrow == "==>" for _source, arrow, _target in internal.edges)


def test_dependency_graph_draws_scheduling_only_and_not_member_gates(
    planning_state: types.ModuleType,
    planning_graph: types.ModuleType,
    planning_render: types.ModuleType,
    tmp_path: Path,
) -> None:
    """Scheduling edges only; a member's external gate is not a dependency."""
    root = _batch_repository(tmp_path)
    corpus = _corpus(planning_state, root)
    graph = planning_graph.build_graph(corpus)
    lines = planning_render.render_dependency_graphs(corpus, graph)
    view = planning_render.diagram_view(planning_render.mermaid_diagrams(lines)[0])
    assert ("t_011", "-->", "t_012") in view.edges
    assert ("t_012", "-->", "t_013") in view.edges
    assert not any(node.startswith(("b_", "m_", "o_")) for node in view.nodes), (
        "no membership or orchestration node enters the dependency graph"
    )
    assert not any(arrow == "==>" for _source, arrow, _target in view.edges)
    assert "g_external_014_0" not in view.nodes
    assert ("g_external_014_0", "-.->", "t_014") not in view.edges


def test_a_ready_member_is_the_next_action(
    planning_state: types.ModuleType,
    planning_graph: types.ModuleType,
    planning_render: types.ModuleType,
    tmp_path: Path,
) -> None:
    """An executing batch's next action names its first ready member."""
    root = _batch_repository(tmp_path, independents=False)
    graph = _graph(planning_state, planning_graph, root)
    continuation = planning_graph.milestone_continuation(graph, "M1")
    assert continuation.kind == "task"
    assert "010" in continuation.text
    assert "011" in continuation.text
    rendered = planning_render.render_next_actions(graph, [graph.milestones["M1"]])
    assert rendered == [continuation.text]


def test_all_members_terminal_render_the_acceptance_gate(
    planning_state: types.ModuleType,
    planning_graph: types.ModuleType,
    planning_render: types.ModuleType,
    tmp_path: Path,
) -> None:
    """When every member is delivered, the batch waits on integrated acceptance."""
    root = _batch_repository(tmp_path, members_done=True, independents=False)
    graph = _graph(planning_state, planning_graph, root)
    continuation = planning_graph.milestone_continuation(graph, "M1")
    assert continuation.kind == "acceptance_gate"
    assert "010" in continuation.text
    assert "acceptance" in continuation.text.lower()
    rendered = planning_render.render_next_actions(graph, [graph.milestones["M1"]])
    assert rendered == [continuation.text]
    lines = planning_render.render_milestone_hierarchy(graph, graph.milestones["M1"])
    diagrams = planning_render.mermaid_diagrams(lines)
    assert len(diagrams) == 1
    view = planning_render.diagram_view(diagrams[0])
    assert "b_010" in view.nodes
    assert {"t_011", "t_012", "t_013", "t_014"}.isdisjoint(view.nodes)


def test_batch_legend_states_the_three_edge_classes(
    planning_state: types.ModuleType,
    planning_graph: types.ModuleType,
    planning_render: types.ModuleType,
    tmp_path: Path,
) -> None:
    """The legend names membership, orchestration, scheduling and the batch."""
    root = _batch_repository(tmp_path)
    corpus = _corpus(planning_state, root)
    graph = planning_graph.build_graph(corpus)
    text = "\n".join(planning_render.render_legend(graph))
    for fragment in (
        "Membership (`-->`)",
        "Orchestration (`==>`)",
        "Scheduling (`-->`)",
        "External gate (`-.->`)",
        "`batch`",
        "colour is an entity cue",
    ):
        assert fragment.lower() in text.lower(), fragment


def test_batch_render_is_byte_identical_on_a_second_pass(
    planning_state: types.ModuleType,
    planning_graph: types.ModuleType,
    planning_render: types.ModuleType,
    roadmap: types.ModuleType,
    tmp_path: Path,
) -> None:
    """Two renders of the batch fixture are byte-identical and structurally valid."""
    root = _batch_repository(tmp_path)
    corpus = _corpus(planning_state, root)
    graph = planning_graph.build_graph(corpus)
    first = planning_render.render_regions(corpus, graph)
    second = planning_render.render_regions(corpus, graph)
    assert first == second
    # Every emitted diagram (including each internal batch graph) passes.
    assert planning_render.validate_region(first) == ()
    assert _render(roadmap, root) == 0
    digest = _digest(root / ROADMAP_DOC)
    assert _render(roadmap, root) == 0
    assert _digest(root / ROADMAP_DOC) == digest


def test_large_batch_splits_without_dropping_a_member(
    planning_state: types.ModuleType,
    planning_graph: types.ModuleType,
    planning_render: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A 62-task batch crosses the panel threshold and loses no member."""
    members = [
        ("todo", _member(f"{index:03d}", objective="OBJ-001"))
        for index in range(100, 161)
    ]
    root = _repository(
        tmp_path,
        objectives=[_objective(id="OBJ-001", milestone="M1")],
        tasks=[("todo", _batch_parent(objective="OBJ-001")), *members],
    )
    graph = _graph(planning_state, planning_graph, root)
    lines = planning_render.render_milestone_hierarchy(graph, graph.milestones["M1"])
    raw = planning_render.mermaid_diagrams(lines)
    hierarchy_diagrams = [
        planning_render.diagram_view(diagram)
        for diagram in raw
        if diagram.lstrip().startswith("flowchart TD")
    ]
    member_nodes = {f"t_{index:03d}" for index in range(100, 161)}
    seen: list[str] = []
    for view in hierarchy_diagrams:
        seen.extend(node for node in view.nodes if node.startswith("t_"))
    assert set(seen) == member_nodes
    assert len(seen) == len(set(seen)), "a member appears in more than one panel"
    assert sum(view.nodes.count("b_010") for view in hierarchy_diagrams) == 1


def test_live_region_bytes_are_pinned_to_the_baseline(
    roadmap: types.ModuleType,
    planning_render: types.ModuleType,
) -> None:
    """Pin the live hierarchy, dependency graphs and legend byte for byte."""
    lines, _newline, _trailing = roadmap.read_document(_REPO_ROOT / ROADMAP_DOC)
    region = roadmap.region_between(
        lines, planning_render.BEGIN_MARKER, planning_render.END_MARKER
    )
    assert region is not None, "the live document must carry the generated region"
    body = "\n".join(lines[region.start : region.stop])
    assert hashlib.sha256(body.encode("utf-8")).hexdigest() == LIVE_REGION_SHA256


# ---------------------------------------------------------------------------
# Amended criteria (task 421)
# ---------------------------------------------------------------------------


def _amendment(**overrides: Any) -> dict[str, Any]:
    """Return one approved replacement amendment in the canonical shape."""
    record: dict[str, Any] = {
        "actor": "product-owner",
        "date": date(2026, 12, 12),
        "kind": "replacement",
        "state": "approved",
        "criterion": "C1",
        "replacement": "One criterion, clarified.",
        "classification": "clarifies",
        "authority": "EB-1",
        "approved_by": "product-owner",
        "approved_at": date(2026, 12, 12),
        "rationale": "The Product Owner clarified the criterion.",
    }
    record.update(overrides)
    return record


def _criteria(*pairs: tuple[str, str]) -> list[dict[str, Any]]:
    """Return the canonical criterion list of ``(id, statement)`` pairs."""
    return [
        {
            "id": identifier,
            "statement": statement,
            "mandatory": True,
            "requires_discovery": False,
        }
        for identifier, statement in pairs
    ]


def _region_lines(
    root: Path,
    roadmap: types.ModuleType,
    planning_render: types.ModuleType,
) -> list[str]:
    """Return the committed ``roadmap-tree`` region lines of one repository."""
    lines, _newline, _trailing = roadmap.read_document(root / ROADMAP_DOC)
    region = roadmap.region_between(
        lines, planning_render.BEGIN_MARKER, planning_render.END_MARKER
    )
    assert region is not None, "the document must carry the generated region"
    return lines[region.start : region.stop]


def test_amended_criteria_section_shows_admitted_effective_and_authority(
    planning_state: types.ModuleType,
    planning_graph: types.ModuleType,
    planning_render: types.ModuleType,
    roadmap: types.ModuleType,
    tmp_path: Path,
) -> None:
    """One replacement renders once, with both texts and the authority named."""
    root = _repository(
        tmp_path,
        objectives=[_objective(amendments=[_amendment()])],
    )
    assert _render(roadmap, root) == 0
    region = _region_lines(root, roadmap, planning_render)
    text = "\n".join(region)
    assert text.count("## Amended criteria") == 1
    assert "### OBJ-001/C1" in text
    for expected in (
        "- Classification: clarifies",
        "- Authority: EB-1",
        "- Approved by: product-owner on 2026-12-12",
        "- Admitted: One criterion.",
        "- Effective: One criterion, clarified.",
    ):
        assert expected in text, expected

    # The marker is a label on the objective node: no new node, no claim text.
    graph = _graph(planning_state, planning_graph, root)
    diagram = planning_render.mermaid_diagrams(
        planning_render.render_milestone_hierarchy(graph, graph.milestones["M1"])
    )[0]
    assert 'o_OBJ_001["OBJ-001 \u00b7 active \u00b7 C1 (amended)"]' in diagram
    assert "One criterion, clarified." not in diagram
    assert planning_render.validate_mermaid_structure(diagram) == ()

    # A second render is byte-identical.
    first = _digest(root / ROADMAP_DOC)
    assert _render(roadmap, root) == 0
    assert _digest(root / ROADMAP_DOC) == first


def test_amended_criteria_section_is_absent_without_an_amendment(
    planning_state: types.ModuleType,
    planning_graph: types.ModuleType,
    planning_render: types.ModuleType,
    roadmap: types.ModuleType,
    tmp_path: Path,
) -> None:
    """An unamended corpus renders exactly as before: no section, no marker."""
    root = _repository(tmp_path, objectives=[_objective()])
    assert _render(roadmap, root) == 0
    text = "\n".join(_region_lines(root, roadmap, planning_render))
    assert "## Amended criteria" not in text
    assert "(amended)" not in text
    assert 'o_OBJ_001["OBJ-001 \u00b7 active"]' in text


def test_an_amendment_changes_only_the_section_and_the_objective_label(
    planning_state: types.ModuleType,
    planning_graph: types.ModuleType,
    planning_render: types.ModuleType,
    roadmap: types.ModuleType,
    tmp_path: Path,
) -> None:
    """The section and the objective label are the whole change surface."""
    plain = _repository(tmp_path / "plain", objectives=[_objective()])
    amended = _repository(
        tmp_path / "amended",
        objectives=[_objective(amendments=[_amendment()])],
    )
    assert _render(roadmap, plain) == 0
    assert _render(roadmap, amended) == 0
    baseline = _region_lines(plain, roadmap, planning_render)
    rendered = _region_lines(amended, roadmap, planning_render)

    start = rendered.index("## Amended criteria")
    stop = rendered.index("## Dependency graph")
    without_section = [*rendered[:start], *rendered[stop:]]
    relabelled = [
        line.replace(
            '["OBJ-001 \u00b7 active \u00b7 C1 (amended)"]',
            '["OBJ-001 \u00b7 active"]',
        )
        for line in without_section
    ]
    assert relabelled == baseline


def test_amended_criteria_are_ordered_by_objective_then_criterion(
    planning_state: types.ModuleType,
    planning_graph: types.ModuleType,
    planning_render: types.ModuleType,
    roadmap: types.ModuleType,
    tmp_path: Path,
) -> None:
    """Two objectives and two criteria render in one stable order."""
    objectives = [
        _objective(
            id="OBJ-002",
            criteria=_criteria(("C1", "Second objective criterion.")),
            amendments=[
                _amendment(replacement="Second objective criterion, clarified.")
            ],
        ),
        _objective(
            id="OBJ-001",
            criteria=_criteria(("C2", "Two."), ("C1", "One.")),
            amendments=[
                _amendment(criterion="C1", replacement="One, clarified."),
                _amendment(criterion="C2", replacement="Two, clarified."),
            ],
        ),
    ]
    root = _repository(tmp_path, objectives=objectives)
    assert _render(roadmap, root) == 0
    text = "\n".join(_region_lines(root, roadmap, planning_render))
    positions = [
        text.index(header)
        for header in ("### OBJ-001/C1", "### OBJ-001/C2", "### OBJ-002/C1")
    ]
    assert positions == sorted(positions)


def test_live_roadmap_renders_the_effective_criterion(
    planning_state: types.ModuleType,
    planning_render: types.ModuleType,
    roadmap: types.ModuleType,
) -> None:
    """The live region publishes the amended criterion and both texts."""
    region = _region_lines(_REPO_ROOT, roadmap, planning_render)
    text = "\n".join(region)
    objective = planning_state.load_corpus(_REPO_ROOT).objective("OBJ-001")
    assert objective is not None
    effective = objective.effective_criterion("C8")
    assert effective.amended is True
    replacement = effective.replacements[-1]
    assert "## Amended criteria" in text
    assert f"### {objective.id}/{effective.criterion}" in text
    # The node label carries the objective's own state, never a pinned literal: a
    # lawful transition re-renders and this assertion follows it. The amended
    # marker is drawn only while the objective's milestone is current, so an
    # accepted milestone moves the objective to the global map without the marker;
    # accept either lawful label here and leave the marker's rendering to the
    # fixture tests that pin a current hierarchy.
    node = planning_render.node_id("objective", objective.id)
    state = f"{objective.id} \u00b7 {objective.state}"
    assert (
        f'{node}["{state} \u00b7 {effective.criterion} (amended)"]' in text
        or f'{node}["{state}"]' in text
    )
    collapsed_admitted = " ".join(effective.admitted.split())
    collapsed_effective = " ".join(effective.effective.split())
    assert f"- Admitted: {collapsed_admitted}" in text
    assert f"- Effective: {collapsed_effective}" in text
    assert f"- Classification: {replacement.classification}" in text
    assert f"- Authority: {replacement.authority}" in text
    assert (
        f"- Approved by: {replacement.approved_by} "
        f"on {replacement.approved_at.isoformat()}"
    ) in text
    assert all(
        effective.effective not in diagram
        for diagram in planning_render.mermaid_diagrams(region)
    )


def test_validator_accepts_the_orchestration_arrow(
    planning_render: types.ModuleType,
) -> None:
    """A well-formed ``==>`` edge is inside the emitted subset."""
    diagram = (
        'flowchart TD\n    b_010["010 batch"]\n    t_011["011"]\n    b_010 ==> t_011\n'
    )
    assert planning_render.validate_mermaid_structure(diagram) == ()
