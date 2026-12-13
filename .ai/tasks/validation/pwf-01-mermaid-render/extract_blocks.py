"""Extract the two generated Mermaid blocks of ``docs/ROADMAP.md`` for task 403.

The blocks are the fenced diagrams the roadmap renderer emits inside the
``roadmap-tree`` region: the ``PWF-01`` milestone/objective/task hierarchy and
the separate dependency graph. This script reads the document, never writes it,
and prints the node and edge counts the structural validator sees, so a real
render can be compared against them.

Run from the repository root:

    uv run --no-sync python \
        .ai/tasks/validation/pwf-01-mermaid-render/extract_blocks.py
"""

from __future__ import annotations

import argparse
import hashlib
import sys
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

_REPOSITORY = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(_REPOSITORY / ".ai" / "tools"))

import planning_render  # noqa: E402  - path set above

BEGIN_MARKER = "<!-- BEGIN:roadmap-tree -->"
END_MARKER = "<!-- END:roadmap-tree -->"

#: Output name per diagram, keyed by the heading that introduces it.
TARGETS: dict[str, str] = {
    "hierarchy": "### PWF-01 ",
    "dependency": "## Dependency graph",
}


@dataclass(frozen=True)
class Diagram:
    """One fenced diagram with the heading that introduces it."""

    heading: str
    body: str
    open_line: int
    close_line: int


def _region(document: str) -> tuple[list[str], int]:
    """Return the roadmap-tree region lines and the line number they start at."""
    lines = document.splitlines()
    try:
        start = lines.index(BEGIN_MARKER) + 1
        stop = lines.index(END_MARKER)
    except ValueError as error:
        raise SystemExit("docs/ROADMAP.md has no roadmap-tree region") from error
    return lines[start:stop], start + 1


def _diagrams(lines: list[str], first_line: int) -> Iterator[Diagram]:
    """Yield every fenced diagram in ``lines`` with its heading and line numbers."""
    heading = ""
    body: list[str] | None = None
    opened = 0
    for offset, line in enumerate(lines):
        number = first_line + offset
        stripped = line.strip()
        if body is None:
            if stripped == "```mermaid":
                body = []
                opened = number
            elif stripped.startswith("#"):
                heading = stripped
            continue
        if stripped == "```":
            yield Diagram(heading, "\n".join(body), opened, number)
            body = None
            continue
        body.append(line)


def _select(diagrams: list[Diagram], key: str) -> Diagram:
    """Return the single diagram introduced by the heading ``key`` selects."""
    matches = [item for item in diagrams if item.heading.startswith(TARGETS[key])]
    if len(matches) != 1:
        raise SystemExit(
            f"expected exactly one diagram under {TARGETS[key]!r}, found {len(matches)}"
        )
    return matches[0]


def _counts(body: str) -> tuple[int, int]:
    """Return the node and edge counts the structural validator parses."""
    nodes: set[str] = set()
    edges = 0
    for raw in body.splitlines():
        line = raw.strip()
        if not line:
            continue
        node = planning_render._NODE_DEFINITION.match(line)
        if node:
            nodes.add(node.group("id"))
            continue
        arrows = planning_render._arrows(line)
        if arrows:
            edges += len(arrows)
    return len(nodes), edges


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--document",
        type=Path,
        default=_REPOSITORY / "docs" / "ROADMAP.md",
        help="roadmap document to read",
    )
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=Path(__file__).resolve().parent,
        help="directory the two .mmd files are written to",
    )
    args = parser.parse_args()

    document = args.document.read_text(encoding="utf-8")
    lines, first_line = _region(document)
    available = list(_diagrams(lines, first_line))
    args.out_dir.mkdir(parents=True, exist_ok=True)

    print(f"document: {args.document}")
    print(f"document-shape: {len(document)} bytes, {len(document.splitlines())} lines")
    print(f"diagrams-in-region: {len(available)}")
    for key in TARGETS:
        diagram = _select(available, key)
        target = args.out_dir / f"{key}.mmd"
        target.write_text(diagram.body + "\n", encoding="utf-8")
        findings = planning_render.validate_mermaid_structure(diagram.body)
        nodes, edges = _counts(diagram.body)
        digest = hashlib.sha256(target.read_bytes()).hexdigest()
        print(f"[{key}] heading: {diagram.heading}")
        print(f"[{key}] source-lines: {diagram.open_line}-{diagram.close_line}")
        print(f"[{key}] file: {target}")
        print(f"[{key}] sha256: {digest}")
        print(f"[{key}] nodes: {nodes}")
        print(f"[{key}] edges: {edges}")
        print(f"[{key}] structural-findings: {len(findings)}")
        for finding in findings:
            print(f"[{key}]   {finding.level}: {finding.detail}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
