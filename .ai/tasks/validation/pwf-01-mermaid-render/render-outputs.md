# Render outputs, verbatim (task 430, refreshing 403)

The captures below are what each command printed, copied unchanged. The scripts
live beside this file and the commands are listed in
[`README.md`](README.md); `*.log` is ignored repository-wide, so the captures are
recorded here rather than beside the scripts. The absolute path in the extraction
capture is the run host's worktree path.

This is the refresh `403` claimed. Its captures described `docs/ROADMAP.md` at
`eef502ab`; the extraction, both renders and both comparisons below were run
against the document at the commit that carries this directory, and the earlier
captures are replaced rather than kept beside these.

## `npx -y @mermaid-js/mermaid-cli --version`

```text
12.2.0
```

## `uv run --no-sync python .ai/tasks/validation/pwf-01-mermaid-render/extract_blocks.py`

```text
document: C:\py_dev\mkobi\.worktrees\gentle-falcon\docs\ROADMAP.md
document-shape: 53985 bytes, 1191 lines
diagrams-in-region: 13
[hierarchy] heading: ### PWF-01 · Outcome-driven planning workflow
[hierarchy] source-lines: 545-606
[hierarchy] file: C:\py_dev\mkobi\.worktrees\gentle-falcon\.ai\tasks\validation\pwf-01-mermaid-render\hierarchy.mmd
[hierarchy] sha256: 56e0f1862bbc8880a1d059f579ad244dd13e3a79f81221cfadf5362679ba04a5
[hierarchy] nodes: 26
[hierarchy] edges: 25
[hierarchy] structural-findings: 0
[dependency] heading: ## Dependency graph
[dependency] source-lines: 705-1131
[dependency] file: C:\py_dev\mkobi\.worktrees\gentle-falcon\.ai\tasks\validation\pwf-01-mermaid-render\dependency.mmd
[dependency] sha256: eb10c37c831d7e0c2e265ec1f86a48b7be98843d87f06d2d0f194b4f06efbc28
[dependency] nodes: 160
[dependency] edges: 258
[dependency] structural-findings: 0
```

## `npx -y @mermaid-js/mermaid-cli -i hierarchy.mmd -o hierarchy.svg` (exit 0)

```text
Generating single mermaid chart
```

## `npx -y @mermaid-js/mermaid-cli -i dependency.mmd -o dependency.svg` (exit 0)

```text
Generating single mermaid chart
```

## `uv run --no-sync python .ai/tasks/validation/pwf-01-mermaid-render/verify_svg.py` (exit 0)

```text
[hierarchy] svg: hierarchy.svg (229285 bytes)
[hierarchy] source nodes: 26, rendered nodes: 26
[hierarchy] source edges: 25, rendered edges: 25
[hierarchy] nodes missing from render: []
[hierarchy] nodes in render only: []
[hierarchy] edges missing from render: []
[hierarchy] edges in render only: []
[hierarchy] verdict: PASS
[dependency] svg: dependency.svg (533376 bytes)
[dependency] source nodes: 160, rendered nodes: 160
[dependency] source edges: 258, rendered edges: 258
[dependency] nodes missing from render: []
[dependency] nodes in render only: []
[dependency] edges missing from render: []
[dependency] edges in render only: []
[dependency] verdict: PASS
verdict: PASS
```

## the second render and its identity verdict

```text
second render at the pinned region
cmd: npx -y @mermaid-js/mermaid-cli -i hierarchy.mmd -o hierarchy.second.svg
exit: 0
stdout+stderr: Generating single mermaid chart
cmd: npx -y @mermaid-js/mermaid-cli -i dependency.mmd -o dependency.second.svg
exit: 0
stdout+stderr: Generating single mermaid chart
hierarchy.svg b12cb992617902aea95e0f23be9d4e668b8e0b93bd56fa23d1043b12df461148
hierarchy.second.svg b12cb992617902aea95e0f23be9d4e668b8e0b93bd56fa23d1043b12df461148
identity: hierarchy byte-identical
dependency.svg 97985fdf97252364f1f35ab8adcc1d60e2005c8dbde5e1621f4516408671a74e
dependency.second.svg 97985fdf97252364f1f35ab8adcc1d60e2005c8dbde5e1621f4516408671a74e
identity: dependency byte-identical
```

## `uv run --no-sync python .ai/tasks/validation/pwf-01-mermaid-render/verify_svg.py --suffix .second` (exit 0)

```text
[hierarchy] svg: hierarchy.second.svg (229285 bytes)
[hierarchy] source nodes: 26, rendered nodes: 26
[hierarchy] source edges: 25, rendered edges: 25
[hierarchy] nodes missing from render: []
[hierarchy] nodes in render only: []
[hierarchy] edges missing from render: []
[hierarchy] edges in render only: []
[hierarchy] verdict: PASS
[dependency] svg: dependency.second.svg (533376 bytes)
[dependency] source nodes: 160, rendered nodes: 160
[dependency] source edges: 258, rendered edges: 258
[dependency] nodes missing from render: []
[dependency] nodes in render only: []
[dependency] edges missing from render: []
[dependency] edges in render only: []
[dependency] verdict: PASS
verdict: PASS
```
