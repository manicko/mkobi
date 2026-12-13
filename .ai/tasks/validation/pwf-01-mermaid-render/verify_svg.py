"""Prove a rendered SVG carries every node and edge the structural validator sees.

For one ``.mmd`` input and its rendered ``.svg``, this compares the node ids and
the prerequisite-to-dependent pairs parsed from the source with the node groups
and edge paths present in the rendered SVG. A node or edge in the source with no
counterpart in the SVG is a dropped element and fails the check.

Run from the repository root:

    uv run --no-sync python \
        .ai/tasks/validation/pwf-01-mermaid-render/verify_svg.py
"""

from __future__ import annotations

import argparse
import re
import sys
from dataclasses import dataclass
from pathlib import Path

_REPOSITORY = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(_REPOSITORY / ".ai" / "tools"))

import planning_render  # noqa: E402  - path set above

_EDGE = re.compile(
    r"^(?P<source>[A-Za-z0-9_]+)\s*(?:-->|==>|-\.->)\s*(?P<dependent>[A-Za-z0-9_]+)$"
)
_SVG_NODE = re.compile(
    r'<g class="node [^"]*" id="[^"]*?flowchart-(?P<id>[A-Za-z0-9_]+)-\d+"'
)
_SVG_EDGE = re.compile(r'<path [^>]*id="[^"]*?L_(?P<key>[A-Za-z0-9_]+)_\d+"')

#: The two diagrams this task renders, paired by file stem.
DIAGRAMS = ("hierarchy", "dependency")


@dataclass(frozen=True)
class Source:
    """The nodes and edges of one ``.mmd`` file, per the structural parser."""

    nodes: frozenset[str]
    edges: frozenset[str]


@dataclass(frozen=True)
class Render:
    """The nodes and edges one rendered SVG actually carries."""

    nodes: frozenset[str]
    edges: frozenset[str]


def _source(path: Path) -> Source:
    nodes: set[str] = set()
    edges: set[str] = set()
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line:
            continue
        node = planning_render._NODE_DEFINITION.match(line)
        if node:
            nodes.add(node.group("id"))
            continue
        edge = _EDGE.match(line)
        if edge:
            edges.add(f"{edge.group('source')}_{edge.group('dependent')}")
    return Source(frozenset(nodes), frozenset(edges))


def _render(path: Path) -> Render:
    svg = path.read_text(encoding="utf-8")
    nodes = {match.group("id") for match in _SVG_NODE.finditer(svg)}
    edges = {match.group("key") for match in _SVG_EDGE.finditer(svg)}
    return Render(frozenset(nodes), frozenset(edges))


def _report(stem: str, source: Source, render: Render, svg: Path) -> bool:
    missing_nodes = source.nodes - render.nodes
    extra_nodes = render.nodes - source.nodes
    missing_edges = source.edges - render.edges
    extra_edges = render.edges - source.edges
    dropped = missing_nodes or missing_edges or extra_nodes or extra_edges
    verdict = "FAIL" if dropped else "PASS"
    print(f"[{stem}] svg: {svg.name} ({svg.stat().st_size} bytes)")
    print(
        f"[{stem}] source nodes: {len(source.nodes)}, rendered nodes: {len(render.nodes)}"
    )
    print(
        f"[{stem}] source edges: {len(source.edges)}, rendered edges: {len(render.edges)}"
    )
    print(f"[{stem}] nodes missing from render: {sorted(missing_nodes)}")
    print(f"[{stem}] nodes in render only: {sorted(extra_nodes)}")
    print(f"[{stem}] edges missing from render: {sorted(missing_edges)}")
    print(f"[{stem}] edges in render only: {sorted(extra_edges)}")
    print(f"[{stem}] verdict: {verdict}")
    return not dropped


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--dir",
        type=Path,
        default=Path(__file__).resolve().parent,
        help="directory holding the .mmd inputs and .svg outputs",
    )
    parser.add_argument(
        "--suffix",
        default="",
        help="render suffix, so a second render can be checked without clobbering",
    )
    args = parser.parse_args()

    passed = True
    for stem in DIAGRAMS:
        source = _source(args.dir / f"{stem}.mmd")
        svg = args.dir / f"{stem}{args.suffix}.svg"
        passed = _report(stem, source, _render(svg), svg) and passed
    print(f"verdict: {'PASS' if passed else 'FAIL'}")
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
