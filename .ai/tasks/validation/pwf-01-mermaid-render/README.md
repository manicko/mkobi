# Real Mermaid render of the generated roadmap blocks (task 430, refreshing 403)

This directory holds the executed render evidence for the two Mermaid blocks
[`docs/ROADMAP.md`](../../../docs/ROADMAP.md) generates: the `PWF-01`
milestone/objective/task hierarchy and the separate dependency graph. Task `430`
re-runs the recorded extraction and both renders against the document at the
revision that carries this directory, because the artifact `403` recorded
described an earlier revision than the one it was closed at.

The blocks are read out of the document exactly as the renderer emits them.
Nothing here edits the document, the generated region or the structural
validator, and the render is evidence rather than a new gate.

## Status of the task it evidences

`403` recorded this directory at `60ccc250` and closed at `27a17f3f` on the
statement that the region-scoped digests had been refreshed in the closing
commit. They had not. The two `.mmd` inputs committed here digested
`cc6295ad27486f1984eb644c58afb510553271834fe5c3c58982fb00f38e28bc` (2155 bytes)
and `cd73683bd9f4c50b24bebf30f8e9c99a1a7475db0990ad1a551580ddc6285327`
(14076 bytes), and re-running this directory's own extraction against
`docs/ROADMAP.md` at `eef502ab0597be9138ce14b8d654121cfad1bc13` reproduces both
of those digests byte for byte, together with the same `24` nodes / `23` edges
and `158` nodes / `255` edges. The artifact therefore described `eef502ab`, not
the revision that closed `403`.

That is the finding this task answers. The artifact was stale, and this run is
the refresh: the inputs below are the fenced bodies of the `roadmap-tree` region
at the commit that carries this directory, including this task's own
post-closure `done` label. `403`'s record, its closure block and its closure
evidence are a closed record and are cited here, never edited; `403`'s render
claim itself survives, because the node and edge sets it proved were complete
and the parse was real.

The digests here are revision-scoped by construction, not durable. Any later
change to a task state label inside the two blocks - above all the next closure
that moves a task between queues - makes every input and output digest below,
and `LIVE_REGION_SHA256`, stale together.

## Authority and revision

- Authority: the maintainer authorised the network download and the local,
  host-only run of `@mermaid-js/mermaid-cli` on `2026-12-13` (`executor:
  maintainer` in task `403`). That decision covers this re-run: no new
  permission is involved, and no container or Docker is used.
- Task: `.ai/tasks/todo/430-re-render-the-current-roadmap-blocks-and-refresh-the-evidence.yaml`,
  whose closure block names this artifact's commit.
- Revision the evidence is observed at: the commit that carries this directory,
  subject `test(PWF-01): re-render the current roadmap blocks and refresh the
  render evidence (430)`. The move that closes `430` records its full hash in
  this bullet and in the closure block, because a file cannot name the hash of
  the commit that contains it. `docs/ROADMAP.md` there digests
  `eeb715d2997c282bb368402eee506f401c82ab7fafa4784786def35411280e2d`, and
  its `roadmap-tree` region digests
  `627a43176d6e039bcb43e694306eec6d2ca0c24e79195db2996ad4d35504b3ef`, which is
  the value `LIVE_REGION_SHA256` carries in
  [`tests/test_roadmap_render.py`](../../../tests/test_roadmap_render.py) at the
  same commit.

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
npx -y @mermaid-js/mermaid-cli -i hierarchy.mmd -o hierarchy.second.svg
npx -y @mermaid-js/mermaid-cli -i dependency.mmd -o dependency.second.svg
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
| `PWF-01` hierarchy | `### PWF-01 · Outcome-driven planning workflow` | 545-606 | `hierarchy.mmd` | 2297 | `56e0f1862bbc8880a1d059f579ad244dd13e3a79f81221cfadf5362679ba04a5` |
| Dependency graph | `## Dependency graph` | 705-1131 | `dependency.mmd` | 14231 | `eb10c37c831d7e0c2e265ec1f86a48b7be98843d87f06d2d0f194b4f06efbc28` |

Each `.mmd` is the fenced body verbatim plus one trailing newline, written in
the tool's CRLF form and preserved byte for byte by the `-text` entry in the
repository `.gitattributes`. `render-outputs.md` records the extraction,
including the structural validator's finding count per block, which is `0` for
both.

The two blocks moved as the document moved: the earlier artifact's inputs had
`24` nodes in the hierarchy and `158` in the dependency graph, and the live
corpus now carries `26` and `160`, because `428` and `430` were admitted after
`eef502ab`. Nothing was dropped by the refresh; the counts are what this
revision produces.

## Milestone hierarchy render

```text
npx -y @mermaid-js/mermaid-cli -i hierarchy.mmd -o hierarchy.svg
```

- Exit code: `0`; captured output: `Generating single mermaid chart`; stderr empty.
- Output: `hierarchy.svg`, 229285 bytes,
  SHA-256 `b12cb992617902aea95e0f23be9d4e668b8e0b93bd56fa23d1043b12df461148`.
- The SVG carries one `<g class="node ...">` group per source node and one
  `flowchart-link` path per source edge.

## Dependency graph render

```text
npx -y @mermaid-js/mermaid-cli -i dependency.mmd -o dependency.svg
```

- Exit code: `0`; captured output: `Generating single mermaid chart`; stderr empty.
- Output: `dependency.svg`, 533376 bytes,
  SHA-256 `97985fdf97252364f1f35ab8adcc1d60e2005c8dbde5e1621f4516408671a74e`.
- The graph is wide (160 nodes), and the renderer laid it out without dropping a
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
| `PWF-01` hierarchy | 26 | 26 | 25 | 25 | none | none | `PASS` |
| Dependency graph | 160 | 160 | 258 | 258 | none | none | `PASS` |

The hierarchy's 26 nodes are the milestone `PWF-01`, its objective `OBJ-001` and
its 24 retained tasks; the dependency graph's 160 nodes are 150 task nodes plus
10 gate nodes the renderer synthesises for external blockers, the blocked `M03`
milestone and unresolved prerequisites. `render-outputs.md` holds the full
comparison.

## Hashes and revision

| Artefact | SHA-256 |
| --- | --- |
| `docs/ROADMAP.md` at the artifact commit, before the render run | `eeb715d2997c282bb368402eee506f401c82ab7fafa4784786def35411280e2d` |
| `docs/ROADMAP.md` after the render run | `eeb715d2997c282bb368402eee506f401c82ab7fafa4784786def35411280e2d` |
| `hierarchy.mmd` | `56e0f1862bbc8880a1d059f579ad244dd13e3a79f81221cfadf5362679ba04a5` |
| `dependency.mmd` | `eb10c37c831d7e0c2e265ec1f86a48b7be98843d87f06d2d0f194b4f06efbc28` |
| `hierarchy.svg` | `b12cb992617902aea95e0f23be9d4e668b8e0b93bd56fa23d1043b12df461148` |
| `dependency.svg` | `97985fdf97252364f1f35ab8adcc1d60e2005c8dbde5e1621f4516408671a74e` |
| `hierarchy.second.svg` | `b12cb992617902aea95e0f23be9d4e668b8e0b93bd56fa23d1043b12df461148` |
| `dependency.second.svg` | `97985fdf97252364f1f35ab8adcc1d60e2005c8dbde5e1621f4516408671a74e` |
| `LIVE_REGION_SHA256` at the artifact commit (unchanged by the run) | `627a43176d6e039bcb43e694306eec6d2ca0c24e79195db2996ad4d35504b3ef` |

`docs/ROADMAP.md` digests the same value before and after the render run: the
renderer reads the document and writes only its own outputs. The live input
digests in the `-text` CRLF form the tool writes are the two `.mmd` values above,
against the previous artifact's `cc6295ad…` and `cd73683b…`, which belong to
`eef502ab`.

## The run changed nothing it should not

- `docs/ROADMAP.md`: the digest before the render run equals the digest after it
  (`eeb715d2…`), so neither render touched the document.
- `uv run --no-sync python .ai/tools/roadmap.py check`: `0 fail, 22 warn`
  (exit 0) - the same count the queue carried before the closure, with no new
  warning.
- `uv run --no-sync pytest tests/test_roadmap_render.py -q --no-cov`: `41
  passed`, so the region and its pin are the ones the module asserts.
- Second render: the second render recorded in `render-outputs.md` renders both
  blocks again to `hierarchy.second.svg` and `dependency.second.svg`; each is
  byte-identical to its first render (`b12cb992…` and `97985fdf…`), and the
  repeated node and edge comparison passes with `PASS` for both.
- `403`: `git diff --stat` lists no change under `.ai/tasks/done/403-…`; the
  stale claim is recorded here instead of being rewritten to look met.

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

then the five commands in "Tool and command" from this directory. A different
Mermaid version may lay a diagram out differently and change the SVG digest; the
node and edge comparison is the version-independent claim, and the digests above
belong to `12.2.0` and to `docs/ROADMAP.md` at the artifact commit.

## Not claimed here

- No acceptance of `PWF-01` and no acceptance or re-closure of `403`: this
  directory replaces stale evidence with current evidence and asserts nothing
  about acceptance.
- No claim about the other eleven diagrams in the region; this evidence covers
  the two the finding names.
- No claim that the renderer's layout is stable across versions, or that the
  render is a repository gate.
- No claim that these digests are durable: they are revision-scoped, and the
  next change to a task state label inside the blocks makes them stale on
  purpose.
