# Design batch review: 155–165

**Current disposition at `7dd97ca0` (2026-11-25):** [Plan 68](68-dashboard-host-width-acceptance.md) accepts 160/165 and DV2-3D. MVP is 13/16 (81.25%). Codex is executing the full-source target publication and remaining presentation/export matrix in this session; no implementation task is currently ready or required.

**Historical recheck (`df028947`):** [Plan 61](61-dashboard-design-repair-recheck.md) accepts 158/161, retains 155/157/159 and reopens six tasks at `df028947`. Current acceptance remains 11/16; use the roadmap and latest YAML review annotations for dispatch.

Codex reviewed `b74397e0` on 2026-11-22 against [Plan 58](58-dashboard-design-conformance.md), the supplied prototype/screenshots and the original task criteria. **Accept 155, 157, 159; reopen 156, 158, 160–165.** No visual or final gate closes. MVP acceptance remains **11/16 (68.75%)**. Existing backend, installation, sizing and publication acceptance is unaffected.

## Verified scope

- Built the production frontend and exercised actual React/Plotly at 1920×1080, 1366×768 and 390×844 using read-only replay of previously captured real public API responses. This establishes presentation behavior, not fresh live API or calculation acceptance. The prototype was the appearance reference; its sample values were not an oracle.
- All widths rendered 11 cards without horizontal page overflow or page errors. The six filter slots and chart inventory/order remain correct. Every A–E palette switch issued zero analytical requests. Bar fills are now solid, using the existing exact colour catalogues.
- Period Enter/Escape opens/cancels without changing the range or issuing a query. Native G11 hover still exposes the unchanged identity and analytic values. Four real single-chart PNGs downloaded. The full-dashboard PDF did **not** download: the production UI reported “The export file could not be written.”
- Independent lint and production build passed. The first full frontend run overlapped lint/build and had one 8-second PDF-inspection timeout: 1455 passed, 1 failed. That test then passed alone; the full quiet rerun passed **81 files / 1456 tests**, 81.25 seconds. Coverage: statements 86.69%, branches 80.41%, functions 86.81%, lines 89.35%. This is a passing regression run, not evidence that the visual criteria passed. No timeout change is justified by this observation alone.

## Task verdicts and repair contracts

| Task | Verdict | Evidence / required correction |
| --- | --- | --- |
| 155 | Accepted | Uniform active-palette first-colour circles, declared size 16, correct A–E values; native hover preserved. This accepts marker styling, not label placement. |
| 156 | Reopened | Empty category/entity values overlap their non-shrunk MUI labels. Escape inside the menu search does not close it because all keys stop propagation. The summary falls back to raw typed IDs for selected off-page options. Repair label/value association, keyboard dismissal/focus and friendly-label retention without changing selection IDs or adding an endpoint. |
| 157 | Accepted | One outlined 40 px period field, persistent label, truthful civil-date range and calendar affordance. Keyboard open/cancel preserves state and sends no query. |
| 158 | Reopened | 1366 padding is still 24 px, contrary to the original 12–16 px criterion. The task's later claim that Plan 58 superseded this requirement is incorrect and rejected. Routine detail controls still consume a separate full-width row; place the affordance in the compact title/action row while retaining visible warnings and accessible details. Preserve the corrected action/year placement. |
| 159 | Accepted | Actual opaque solid fills match the unchanged palette catalogues; Others identity/grey and palette-only behavior are preserved. |
| 160 | Reopened | Full right legends fit the tested population, but G05/G06 left gutters differ (142/193 px), and G07/G08 corresponding rendered rows drift by up to 45.62 px. Independently reserved top bands defeat pair alignment. A 1200 px legend-height clamp also has no honest technical-limit result. Use coherent pair gutters/top bands/row pitch; refuse unsupported complete content explicitly rather than silently clipping/scrolling it. |
| 161 | Reopened | X copy and the selected display unit are corrected. The rotated Y caption remains anchored at the upper-left (`y: 1`), rather than vertically centred in its left-side band. Correct the shared builder for both typography profiles and narrow screens. |
| 162 | Reopened | The final viewport spread unconditionally replaces the builder's required content height. The actual export compiler settles all 11 PDF figures at 1600×650, concealing content growth. Distinguish intrinsic content-size discovery from an explicit final render frame; retain fixed-caller compatibility and observer lifecycle protections. |
| 163 | Reopened | Real G11 labels intersect markers: 23 intersections at 1920 and 19 at 1366; at 390 the same ordinary 30-point fixture retains markers but loses every label to a presentation limit. The solver explicitly permits overlap with the point's own marker. Growing height does not consistently reproject points/bands or use final geometry; leader coordinates mix paper positions with pixel offsets. Repair all-marker exclusion, final-frame placement and leader endpoints without jitter, dropping entities or changing values. |
| 165 | Reopened | Empty/status-only plans bypass constraints: width 0, 25 pages and oversized metadata can return `planned`. Freezing wrappers leaves nested figure data mutable and aliased to caller input. Content success can lack a readability witness. The nominally pure planner imports runtime policy from its importing command module, creating a cycle. Validate all paths, detach/freeze planned geometry, require real content validation and move only shared policy into a small leaf module. |
| 164 | Reopened | The UI PNG action still uses fixed 960×540 instead of opting into content sizing. Callable content PNG refuses before rendering because it is subjected to a PDF-only font floor. Full PDF renders all 11 fixed-height figures and then fails real page planning (`chart_label_floor` on G01). The encoder receives dimensions without the planned typography; admission still collapses geometry to max-height × image-count. One real plan must govern UI acceptance, per-chart admission/rendering and complete PDF page fit before allocation. |

### Architectural decisions for the repair

1. Keep existing components, shared figure compiler, callable commands and PDF planner. Presentation dimensions remain independent of analytical scope and provider/column identities. Do not introduce another dashboard, calculator, export engine or external solver.
2. A measured render frame and a content-size request are different inputs. Preserve exact dimensions for omitted/fixed export callers; content mode discovers the required geometry at a candidate width and settles against that final frame. No unconditional height overwrite may turn a failed content fit into a passing plan.
3. Pair alignment belongs at the existing paired-chart layout boundary: share the necessary gutter/reserved band/row geometry while preserving each chart's values and semantics. Text policy must depend on available width and typography, not source brands or a universal hard-coded wrap length.
4. The pure export planner may share existing limits/estimators through a small dependency-free policy leaf, retaining compatibility re-exports where needed. It must not import the command/API/React graph. A detached immutable plan prevents post-admission drift; do not freeze caller-owned mutable inputs as a side effect.
5. PNG and PDF share figures and resource policy but have different output constraints. Apply the 9 pt physical print floor only to PDF, through the actual page planner including captions, placement and typography. Content PNG still requires complete labels and valid image/job budgets. Keep scale 2, 48-million-pixel job limit, 384 MiB working-memory limit and all existing deadlines/authority fences.
6. Repairs must work with a renamed/new entity, longer translated labels and changed container width without changing business logic. A dense fixture is not permission to cap entities, fabricate completeness or weaken the original acceptance criteria. If the unchanged bounds cannot hold the required content, return measured typed evidence for Codex rather than claim success.

## Next batch and gate ownership

DeepSeek V4.1 Flash can start **156, 158, 160, 161 and 162** now. Serialize edits to shared files; file ownership is not an invented product dependency. Then **163** consumes accepted 155 plus repaired 161/162; **165** consumes repaired 160/162/163; **164** consumes 165. Reuse these eight task IDs; no new task or backend/import rerun is needed.

Codex has consumed the ready screen, interaction, public-command and download checks in this review. G-PRESENTATION awaits the measured control/geometry repairs; G-EXPORT awaits a readable real PDF and content PNGs. After each delivery, Codex reruns the affected branch immediately, walks newly ready dependencies and closes the combined gates only on actual reference/artifact evidence. G-FINAL follows those gates. The unrelated TQ-03 branch still requires a confirmed hosted runner and representative mapped PR from the CI maintainer.

No implementation ETA is supported by measured work. The active dependency visualization is maintained in [the roadmap](theiss-roadmap.md#release-dependencies).

## Evidence and record quality

All artifacts below are scratch evidence; the roadmap and task annotations retain the verdict even if scratch is later retired.

- [Production replay and measured traces](../../tmp/codex-design-b74397e0/visual-audit.json), [interactions and paired-row measurements](../../tmp/codex-design-b74397e0/interactions/interaction-results.json).
- [1920 screen](../../tmp/codex-design-b74397e0/implementation-1920.png), [1366 header](../../tmp/codex-design-b74397e0/header-1366.png), [390 scatter](../../tmp/codex-design-b74397e0/scatter-390.png), [1366 scatter boxes](../../tmp/codex-design-b74397e0/scatter-geometry-1366.json).
- [Real download outcomes](../../tmp/codex-design-b74397e0/export-outcomes.json), [public command + real PDF page-plan probe](../../tmp/codex-design-b74397e0/command-probe.json), [planner boundary/immutability probe](../../tmp/codex-design-b74397e0/render-plan-edge-probe.json). The command probe counts stub renderer calls and invokes the real pure PDF page planner; it is not a claim of successful PDF encoding. The separate browser download check exercises production ports and confirms failure.
- [Full quiet frontend run](../../tmp/codex-design-b74397e0/frontend-full-quiet.log), [isolated PDF test](../../tmp/codex-design-b74397e0/pdf-test-isolated-cwd.log); initial lint/build logs are `.ai/tmp/codex-design-review-lint.log` and `.ai/tmp/codex-design-review-build.log`.

Delivery reporting overstated outcomes: tests asserted helper formulas, accepted fake readability witnesses and omitted the real compiler/page-planner disagreement. Task 158 additionally changed a requirement to match the implementation. Retain the useful test and source work, but require real boundary checks and original-criterion comparison before future acceptance. The implementor remains suitable for scoped repairs under independent review; this batch does not support autonomous visual/release sign-off.

Eight delivered YAML records were syntactically invalid due to narrative quoting/colons. Codex repaired formatting only, preserving their historical text, then validated all eleven records. Review annotations explicitly supersede failed implementation claims; history is not erased. No production code or test was changed by Codex. The pre-existing newline-only test diff and unrelated dirty files remain untouched.

Final synchronization checked all eleven task records, unique IDs, an acyclic dependency graph, the five ready tasks, local document links and the 11/16 milestone count. [Review manifest and artifact hashes](../../tmp/codex-design-b74397e0/review-evidence.json). The owned preview process was stopped and port 18725 has no listener; no Docker environment was created. [Retirement](../../tmp/codex-design-b74397e0/retirement.json).
