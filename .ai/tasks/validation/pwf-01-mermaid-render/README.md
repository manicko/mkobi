# Real Mermaid render of the generated roadmap blocks (task 403)

This directory holds the executed render evidence for the two Mermaid blocks
[`docs/ROADMAP.md`](../../../docs/ROADMAP.md) generates: the `PWF-01`
milestone/objective/task hierarchy and the separate dependency graph. It
replaces the honest "structurally valid, render unverified" statement the
independent acceptance made when no renderer was available in that lane
(`.ai/tasks/validation/PWF-01-independent-acceptance.md`, scenario `A26`).

The blocks are read out of the document exactly as the renderer emits them.
Nothing here edits the document, the generated region or the structural
validator, and the render is evidence rather than a new gate.

## Status of the task it evidences

The render is complete and recorded here, but **task 403 is not closed**. Task
403 declares `depends_on: 402`, and 402 is still open in `todo/` with status
`pending`, so the closure helper every task move runs refuses the move with

```text
OPEN-PREREQUISITE: depends_on names '402' in the open queue with non-terminal status 'pending'
```

Recorded closure has to wait for 402, and the region below is the one the
document has while 403 is open. That is deliberate: closing 403 changes its own
label inside both blocks, so the digests here are revision-scoped and must be
refreshed, together with `LIVE_REGION_SHA256`, in the commit that closes 403.

## Authority and revision

- Authority: the maintainer authorised the network download and the local,
  host-only run of `@mermaid-js/mermaid-cli` on `2026-12-13` for this task
  (`executor: maintainer` in task 403). No container or Docker is involved.
- Task: `.ai/tasks/todo/403-record-a-real-mermaid-render-of-the-generated-roadmap-blocks.yaml`.
- Revision the evidence is observed at: `eef502ab0597be9138ce14b8d654121cfad1bc13`.
  `docs/ROADMAP.md` there digests
  `3a98e0035c43ebc722e74a8a5ca1b4aaed38b2cce18160ed40b87c589e5f3732`, which is
  the document the inputs below are copied from, byte for byte.

## Tool and command

| Fact | Value | Evidence |
| --- | --- | --- |
| Renderer | `@mermaid-js/mermaid-cli` (command `mmdc`) | `render-outputs.md` |
| Version | `12.2.0` | `npx -y @mermaid-js/mermaid-cli --version` printed `12.2.0`, exit 0 |
| Host | Node `v24.15.0`, npm `11.12.1`, Windows, no container | shell record of the run |
| Install | `npx -y` fetched the package on the host and ran it there; the renderer found a usable headless browser and reported no download, launch or permission error | `npx` exits `0`, `render-outputs.md` |

Commands, in order, from this directory:

```text
npx -y @mermaid-js/mermaid-cli --version
npx -y @mermaid-js/mermaid-cli -i hierarchy.mmd -o hierarchy.svg
npx -y @mermaid-js/mermaid-cli -i dependency.mmd -o dependency.svg
```

Each render exited `0`. Combined stdout and stderr captured per render is the
single line `Generating single mermaid chart`, recorded verbatim in
`render-outputs.md`; the renderer wrote nothing to stderr, so there is no warning
to quote and no parse error to report.

## Inputs

`extract_blocks.py` reads `docs/ROADMAP.md`, never writes it, and writes the
fenced bodies the roadmap renderer emits inside the `roadmap-tree` region. The
region holds 13 diagrams; these are the two the finding names.

| Block | Heading in the document | Source lines | File | Bytes | SHA-256 |
| --- | --- | --- | --- | --- | --- |
| `PWF-01` hierarchy | `### PWF-01 · Outcome-driven planning workflow` | 545-602 | `hierarchy.mmd` | 2155 | `cc6295ad27486f1984eb644c58afb510553271834fe5c3c58982fb00f38e28bc` |
| Dependency graph | `## Dependency graph` | 697-1118 | `dependency.mmd` | 14076 | `cd73683bd9f4c50b24bebf30f8e9c99a1a7475db0990ad1a551580ddc6285327` |

Each `.mmd` is the fenced body verbatim plus one trailing newline.
`render-outputs.md` records the extraction, including the structural validator's
finding count per block, which is `0` for both.

## Milestone hierarchy render

```text
npx -y @mermaid-js/mermaid-cli -i hierarchy.mmd -o hierarchy.svg
```

- Exit code: `0`; captured output: `Generating single mermaid chart`; stderr empty.
- Output: `hierarchy.svg`, 227987 bytes,
  SHA-256 `8a7bdf953743cdc8b33ceb1978d1554258099186cf622a7b5fd8a3107a13ad2c`.
- The SVG carries one `<g class="node ...">` group per source node and one
  `flowchart-link` path per source edge.

## Dependency graph render

```text
npx -y @mermaid-js/mermaid-cli -i dependency.mmd -o dependency.svg
```

- Exit code: `0`; captured output: `Generating single mermaid chart`; stderr empty.
- Output: `dependency.svg`, 527841 bytes,
  SHA-256 `a805b58812fb653a91fc31ad82c05c747ec0924eed925fc80199302c54bad7fd`.
- The graph is wide (158 nodes), and the renderer laid it out without dropping a
  node or an edge.

## The render parsed, and dropped nothing

Two independent readings of the same render:

1. The renderer exited `0` and printed no parse error. `mmdc` fails the render
   and reports the parse error when Mermaid cannot parse a diagram, so a clean
   exit with no stderr is a parse, not a structural guess.
2. `verify_svg.py` compares the nodes and edges the structural validator parses
   from the `.mmd` with the node groups and edge paths in the SVG. A node id in
   the source with no group in the SVG, or an edge with no path, is reported as
   dropped.

| Block | Source nodes | Rendered nodes | Source edges | Rendered edges | Missing | Extra | Verdict |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `PWF-01` hierarchy | 24 | 24 | 23 | 23 | none | none | `PASS` |
| Dependency graph | 158 | 158 | 255 | 255 | none | none | `PASS` |

The hierarchy's 24 nodes are the milestone `PWF-01`, its objective `OBJ-001` and
its 22 retained tasks; the dependency graph's 158 nodes are 148 task nodes plus
10 gate nodes the renderer synthesises for external blockers, the blocked `M03`
milestone and unresolved prerequisites. `render-outputs.md` holds the full
comparison.

## Hashes and revision

| Artefact | SHA-256 |
| --- | --- |
| `docs/ROADMAP.md` at `eef502ab`, before the render run | `3a98e0035c43ebc722e74a8a5ca1b4aaed38b2cce18160ed40b87c589e5f3732` |
| `docs/ROADMAP.md` after the render run | `3a98e0035c43ebc722e74a8a5ca1b4aaed38b2cce18160ed40b87c589e5f3732` |
| `hierarchy.mmd` | `cc6295ad27486f1984eb644c58afb510553271834fe5c3c58982fb00f38e28bc` |
| `dependency.mmd` | `cd73683bd9f4c50b24bebf30f8e9c99a1a7475db0990ad1a551580ddc6285327` |
| `hierarchy.svg` | `8a7bdf953743cdc8b33ceb1978d1554258099186cf622a7b5fd8a3107a13ad2c` |
| `dependency.svg` | `a805b58812fb653a91fc31ad82c05c747ec0924eed925fc80199302c54bad7fd` |
| `LIVE_REGION_SHA256` at `eef502ab` (unchanged by the run) | `32f8af08ee78169cfd5ff4e3bbc7cbf946124fdb462a5ef6e1f5356be4bfd3e9` |

`docs/ROADMAP.md` digests the same value before and after the render run: the
renderer reads the document and writes only its own outputs.

## The run changed nothing it should not

- `docs/ROADMAP.md`: the digest before the render run equals the digest after it
  (`3a98e003…`), so neither render touched the document.
- `uv run --no-sync python .ai/tools/roadmap.py check`: `0 fail, 23 warn`
  (exit 0).
- Second render: the second render recorded in `render-outputs.md` renders both
  blocks again to `hierarchy.second.svg` and `dependency.second.svg`; each is
  byte-identical to its first render (`8a7bdf95…` and `a805b588…`), and the
  repeated node and edge comparison passes with `PASS` for both.

## Files

| File | What it is |
| --- | --- |
| `extract_blocks.py` | Extracts the two fenced blocks from `docs/ROADMAP.md` and prints the structural counts |
| `verify_svg.py` | Compares source nodes and edges with the rendered SVG |
| `hierarchy.mmd`, `dependency.mmd` | The two input blocks, byte-exact fenced bodies |
| `hierarchy.svg`, `dependency.svg` | The two rendered images |
| `hierarchy.second.svg`, `dependency.second.svg` | The byte-identical second render, kept so the identity claim is re-checkable |
| `render-outputs.md` | Every command's capture, verbatim: version, extraction, both renders, both comparisons, second render |
| `README.md` | This report |

## Reproduction

From the repository root:

```text
uv run --no-sync python .ai/tasks/validation/pwf-01-mermaid-render/extract_blocks.py
uv run --no-sync python .ai/tasks/validation/pwf-01-mermaid-render/verify_svg.py
```

then the three commands in "Tool and command" from this directory. A different
Mermaid version may lay a diagram out differently and change the SVG digest; the
node and edge comparison is the version-independent claim, and the digests above
belong to `12.2.0` and to `docs/ROADMAP.md` at `eef502ab`.

## Not claimed here

- No closure of 403 while its prerequisite 402 is open, and no acceptance of
  `PWF-01` or of any other task.
- No claim about the other eleven diagrams in the region; this evidence covers
  the two the finding names.
- No claim that the renderer's layout is stable across versions, or that the
  render is a repository gate.
