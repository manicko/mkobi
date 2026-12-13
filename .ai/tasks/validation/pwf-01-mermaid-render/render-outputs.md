# Render outputs, verbatim (task 403)

The captures below are what each command printed, copied unchanged. The scripts
live beside this file and the commands are listed in
[`README.md`](README.md); `*.log` is ignored repository-wide, so the captures are
recorded here rather than beside the scripts. The absolute path in the extraction
capture is the run host's worktree path.


## `npx -y @mermaid-js/mermaid-cli --version`

```text
12.2.0
```

## `uv run --no-sync python .ai/tasks/validation/pwf-01-mermaid-render/extract_blocks.py`

```text
document: C:\py_dev\mkobi\.worktrees\gentle-falcon\docs\ROADMAP.md
document-shape: 53639 bytes, 1179 lines
diagrams-in-region: 13
[hierarchy] heading: ### PWF-01 ┬╖ Outcome-driven planning workflow
[hierarchy] source-lines: 545-602
[hierarchy] file: C:\py_dev\mkobi\.worktrees\gentle-falcon\.ai\tasks\validation\pwf-01-mermaid-render\hierarchy.mmd
[hierarchy] sha256: cc6295ad27486f1984eb644c58afb510553271834fe5c3c58982fb00f38e28bc
[hierarchy] nodes: 24
[hierarchy] edges: 23
[hierarchy] structural-findings: 0
[dependency] heading: ## Dependency graph
[dependency] source-lines: 697-1118
[dependency] file: C:\py_dev\mkobi\.worktrees\gentle-falcon\.ai\tasks\validation\pwf-01-mermaid-render\dependency.mmd
[dependency] sha256: cd73683bd9f4c50b24bebf30f8e9c99a1a7475db0990ad1a551580ddc6285327
[dependency] nodes: 158
[dependency] edges: 255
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
[hierarchy] svg: hierarchy.svg (227987 bytes)
[hierarchy] source nodes: 24, rendered nodes: 24
[hierarchy] source edges: 23, rendered edges: 23
[hierarchy] nodes missing from render: []
[hierarchy] nodes in render only: []
[hierarchy] edges missing from render: []
[hierarchy] edges in render only: []
[hierarchy] verdict: PASS
[dependency] svg: dependency.svg (527841 bytes)
[dependency] source nodes: 158, rendered nodes: 158
[dependency] source edges: 255, rendered edges: 255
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
hierarchy.svg 8a7bdf953743cdc8b33ceb1978d1554258099186cf622a7b5fd8a3107a13ad2c
hierarchy.second.svg 8a7bdf953743cdc8b33ceb1978d1554258099186cf622a7b5fd8a3107a13ad2c
identity: hierarchy byte-identical
dependency.svg a805b58812fb653a91fc31ad82c05c747ec0924eed925fc80199302c54bad7fd
dependency.second.svg a805b58812fb653a91fc31ad82c05c747ec0924eed925fc80199302c54bad7fd
identity: dependency byte-identical
```

## `uv run --no-sync python .ai/tasks/validation/pwf-01-mermaid-render/verify_svg.py --suffix .second` (exit 0)

```text
[hierarchy] svg: hierarchy.second.svg (227987 bytes)
[hierarchy] source nodes: 24, rendered nodes: 24
[hierarchy] source edges: 23, rendered edges: 23
[hierarchy] nodes missing from render: []
[hierarchy] nodes in render only: []
[hierarchy] edges missing from render: []
[hierarchy] edges in render only: []
[hierarchy] verdict: PASS
[dependency] svg: dependency.second.svg (527841 bytes)
[dependency] source nodes: 158, rendered nodes: 158
[dependency] source edges: 255, rendered edges: 255
[dependency] nodes missing from render: []
[dependency] nodes in render only: []
[dependency] edges missing from render: []
[dependency] edges in render only: []
[dependency] verdict: PASS
verdict: PASS
```
