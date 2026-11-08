---
id: theiss-dv2-task-batch-roadmap
domain: planning
tags: [theiss, dashboard, design-v2, agent-first, roadmap, living]
related:
  - 26-theiss-dashboard-design-v2-execution.md
  - 23-theiss-dashboard-implementation-execution.md
  - ../../../.ai/tmp/audit-001-029.md
---

# Theiss DV2 task-batch roadmap (001–029)

**Audit update, 2026-11-08.** This ledger records batch implementation delivery. The [current roadmap](26-theiss-dashboard-design-v2-execution.md#project-roadmap) and [YAML queue](26-theiss-dashboard-design-v2-execution.md#numbered-implementation-queue) govern new work. Independent audit reproduced PDF writer and wheel failures and reopened their acceptance gates. The live probe also needs contract repairs. Task 028 remains blocked. [Audit findings and evidence](_code-context/theiss-post-implementation-audit-2026-11-08.md).

Signed: Planner, 2026-11-07

## 1. Header

### Purpose

This is the single living roadmap for the 29 numbered implementation tasks in
`.ai/tasks/001-…` through `.ai/tasks/029-…`. It sequences them against the Codex
gate register, records per-task semantic units (files, layer, callable surface,
tests, verification commands), and defines the wave boundaries and definition of
done. The Tech Lead extends the **Progress log** (§8) as tasks move.

### Scope

All 29 tasks: 001–003 (presentation fixture), 004–011 (PNG/PDF export),
012–024 (managed batch + reset UI), 025–029 (packaging, installed artifacts,
sizing, import bounds, oracle). Nothing outside these 29 is in scope. This
roadmap does not modify any task file, source, test, or plan.

### Provenance (read this before implementing any task)

- **Plan 26 is the SSOT for the detailed contracts.** The task `.md` files are
  verbatim dispatch summaries extracted from the plan 26 queue table (lines
  68–98); the substantive contracts (DV2-1A…DV2-5, shared export contract,
  shared batch timing contract, gate register) live inside
  `26-theiss-dashboard-design-v2-execution.md`. Plan 23 owns B06/B07 slices and
  ingestion/reset/real-data acceptance.
- **Every task line below points to its plan section.** The `source_section`
  frontmatter in each task file names the authoritative plan section. An
  Implementor must read that section before coding. If the task text and the plan
  conflict, the plan governs and the conflict is reported to Codex, not silently
  resolved.
- **`.md` task files remain the unit of record.** No per-task YAML is created;
  where a task would benefit from a `task_template.yaml`-shaped addendum, this
  roadmap *names* the suggested fields but does not create the file (per the
  batch constraint).
- The audit (`C:\py_dev\mkobi\.ai\tmp\audit-001-029.md`) is the evidence base for
  statuses, discrepancies, and the "already implemented" findings.

### Status legend

| Value | Meaning |
|---|---|
| `pending` | Ready or nearly ready; prerequisites may still be pending. |
| `in_progress` | An Implementor is actively working it in the current session. |
| `done` | Evidence accepted (Codex-accepted, or verify-only confirmed for 001). |
| `blocked` | A named gate or an unresolvable dependency prevents work from starting or being accepted. |

`pending (verify-only, likely already done)` is the reserved status for task 001
only (see §6, discrepancy D1).

### Complexity / risk vocabulary

- complexity: `simple` | `complex`
- risk: `low` | `medium` | `high`
- test requirement: the profile of tests the task must carry (`unit`,
  `integration`, `contract`, `regression`, `behavior`), or `verify-only`.

---

## 2. Ordering table (exact execution order)

Execution order is dependency-correct for one Implementor; ties broken by
file-ownership so tasks sharing source files never run in parallel (plan 26 L66).
Order column reflects the recommended sequence from audit §3b/§3c.

| order | id | title | predecessors | status | complexity | risk | test requirement | notes |
|---|---|---|---|---|---|---|---|---|
| 1 | 001 | Finish v2 figure patch | Accepted DV2-3C | `done` (3de7bac1) | simple | low | verify-only + regression | Premise stale; patch committed 7096e46f (audit §5.1). Do not re-implement. |
| 2 | 002 | Generate live v2 fixture | Accepted DV2-3C | `done` (95a1152d) | complex | low | unit + contract | Prereq-free. Python harness; in-container. Emits fixture + manifest. |
| 3 | 003 | Verify scoped http fixture | 002 | `done` (aac48658) | complex | low | unit + integration | Unblocks G-PRESENTATION with 001. Python harness; in-container. |
| 4 | 004 | Capture export snapshot | **G-PRESENTATION** (=001,003) | `done` (b34833d4) | complex | high | unit + behavior | Defines the one versioned snapshot projection 006/010 must reuse (audit §5.10). |
| 5 | 005 | Orchestrate export commands | 004 | `done` (9b4b81cd) | complex | high | unit + behavior | Agent-First parity anchor: callable export commands. |
| 6 | 007 | Render offscreen chart png | 005 | `done` (982ee963) | complex | high | unit + integration | RESEARCH Q (audit §4). Plotly adapter seam. |
| 7 | 006 | Encode png snapshot metadata | **G-PRESENTATION** (=001,003) | `done` (32cd7f4e) | complex | medium | unit + contract | Shares 004's projection; sequence after 007 to avoid `model`+`ui/managed` file collisions. |
| 8 | 008 | Wire v2 chart png action | 006, 007 | `done` (d6c5ad23) | complex | medium | unit + behavior | Reaches **G-EXPORT** with 011. |
| 9 | 009 | Plan dashboard pdf pages | 004 | `done` (f1bb8e8f) | complex | medium | unit | Pure planner; A3 landscape frozen. |
| 10 | 010 | Encode dashboard pdf | 005, 007, 009 | `done` (c2489f11) | complex | high | unit + contract | RESEARCH Q (audit §4). Adds `pdfmake@0.3.13` pin. Shares 004's projection. |
| 11 | 011 | Wire dashboard pdf action | 008, 010 | `done` (b7309f54 + a89ac2ad) | complex | medium | unit + behavior | Reaches **G-EXPORT** with 008. |
| 12 | 012 | Add managed batch http client | **G-BATCH** (=G-PRESENTATION, G-B05, B03, A0) | `done` (37d55e72) | complex | high | unit + contract | RESEARCH Q (audit §4). MUST edit `SERVER_ONLY_FAMILIES` + `enums.test.ts` in lockstep (audit §5.2). |
| 13 | 013 | Model batch draft and status | 012 | `done` (4a2045b1) | complex | medium | unit | Pure transitions. |
| 14 | 014 | Persist batch write intent | 012 | `done` (c19b17fa) | complex | medium | unit | Injected session storage; no HTTP. |
| 15 | 015 | Create single owner batch lane | 012, 013, 014 | `done` (256b6da1) | complex | high | unit + behavior | Agent-First parity anchor: `createManagedBatchController`. |
| 16 | 016 | Observe known batch safely | 015 | `done` (70a2748c) | complex | high | unit + integration | Timing contract plan 26 L127–131. |
| 17 | 017 | Send one batch inventory | 016 | `done` (9c745d51) | complex | high | unit + behavior | Reuses 013 transitions / 014 intents. |
| 18 | 018 | Handle overlap and cancel | 017 | `done` (9a8594bd) | complex | high | unit + behavior | Single-send Load/Cancel. |
| 19 | 019 | Implement confirmed clear command | 018 | `done` (bcc44ea7) | complex | high | unit + behavior | Injects host callbacks; barrier lands in 022. |
| 20 | 020 | Render managed upload dialog | 018 | `done` (963352a2) | complex | medium | unit + behavior | Controller stays outside the modal. |
| 21 | 021 | Render batch progress and recovery | 020 | `done` (b0ba5de9) | complex | medium | unit + behavior | Truthful states only; no derived percentages. |
| 22 | 022 | Fence dashboard after data write | 019 | `done` (336e95c9) | complex | high | integration + behavior | Real QueryClient race tests. |
| 23 | 023 | Scope saved v2 controls | 022 | `done` (1529ecb0) | complex | high | unit + integration | Authenticated session storage; epoch keying. |
| 24 | 024 | Compose upload and reset actions | 021, 022, 023 | `done` (6106216c) | complex | high | unit + integration | Reaches **G-BATCH-ACCEPT**. |
| 25 | 025 | Package accepted v2 resource | **G-CANDIDATE** (=G-EXPORT, G-BATCH-ACCEPT) | `done` (596b25b3 + 20245fa1, validator ACCEPT) | complex | high | integration + contract | RESEARCH Q (audit §4). Uses service `preview`/`apply`, NOT CLI (audit §5.4). |
| 26 | 026 | Verify installed package artifacts | **G-B07** (=G-DV2-5, B05, B06) | `done` (a0de69b3; 1 deliberate red = packaging defect) | complex | medium | integration + contract | RESEARCH Q (audit §4). Python harness; in-container. |
| 27 | 027 | Measure bounded source capacity | **G-INSTALLED** (=026) | `done` (e9f2cb45; synthetic corpus) | complex | high | unit + integration | RESEARCH Q (audit §4). Python harness; in-container. 35-file inventory absent. |
| 28 | 028 | Apply approved import bounds | 027, **G-SIZING** | `blocked` (G-SIZING manifest absent; coherence test d8c91841) | simple | medium | unit + contract | RESEARCH Q (audit §4). Target override file unknown (audit §5.5). |
| 29 | 029 | Add independent chart value oracle | **G-B07** (=G-DV2-5, B05, B06) | `done` (81924989) | complex | medium | unit + contract | RESEARCH Q (audit §4). Python harness; in-container. |

---

## 3. Wave structure

Waves respect the gate register (plan 26 L100–116). A wave ends at a gate. **Gates
are Codex-owned and are NOT implementable by this batch.** For each Codex-owned
gate the table states what the batch *can* produce instead: the evidence artifact
the gate consumes. A dependent task is marked `blocked` only when that artifact
cannot be produced without a human/Codex decision.

### 3.1 Codex-owned gates — what this batch produces instead

| Gate | Owner | Batch-produced artifact (this batch) | Consequently blocking? |
|---|---|---|---|
| `G-PRESENTATION` | Codex | 001 verify-only report (build+4 suites green); 002 fixture CSV+manifest; 003 headless HTTP evidence (chart IDs, generation, numeric centres). This is exactly the DV2-3-VERIFY matrix input (plan 26 L104). | No — 004/006 become `pending` once 001/003 evidence exists. |
| `G-B05` | Codex | 003 doubles as the shared V1 parity probe (plan 26 L105). | No — batch supplies the probe, not the gate verdict. |
| `G-EXPORT` | Codex | Callable export command surface (005), PNG metadata writer (006), PDF planner (009), PDF encoder (010), and wired actions (008/011) — the surface the gate inspects (plan 26 L106). | No — the surface is code-testable headlessly; actual browser/font inspection is Codex. |
| `G-BATCH` | Codex | 012 client (typed callables over the existing accepted backend), plus enum-parity lockstep. Signatures/limits/status are already implemented (audit §1c) and inspectable. | No — but 012 **must** include the parity edit or the existing guard fails (audit §5.2). |
| `G-BATCH-ACCEPT` | Codex | 024 UI + controller commands + work-state coverage; acceptance checklist derived from task 024's acceptance checks. | No — 024 provides the surface; real-API/browser verification is Codex. |
| `G-CANDIDATE` | Codex | 025 assembled V2 resource + fingerprint/no-op/stale-generation evidence (plan 26 L109). | No — 025 uses existing service `preview`/`apply` against isolated targets. |
| `G-DV2-5` | Codex | Integrated evidence handed from 025; activation stays Codex (plan 26 L110). | No artifact for the batch beyond 025; activation is out of batch scope. |
| `G-B07` | Codex | Freeze inputs: artifact IDs, Compose project, authorized target, 35-file inventory (plan 26 L111). | **Partially** — 026/029 depend on it; the batch cannot fabricate the frozen artifact IDs. See §3.2. |
| `G-INSTALLED` | Codex | 026 verifier built and runnable against an installed wheel (plan 26 L112). | No — 026 produces the verifier; running it outside the checkout is Codex. |
| `G-SIZING` | Codex | 027 capacity probe + measured high-water values with stop limits (plan 26 L113). | **Yes for 028** — 028 needs the approved sizing manifest to name the target override file. See §3.2. |
| `G-REAL-DATA` | Codex | 028 resolved settings + 029 oracle (plan 26 L114). | No — representative/35-member UI import is Codex. |
| `G-DOCS` | Codex (docs-specialist) | Documentation is D01, outside this batch. | No. |
| `G-FINAL` | Codex | V01 independent review (plan 26 L116). | No. |

### 3.2 Gates that genuinely block the batch

Only two dependencies cannot be satisfied by a batch-produced artifact:

- **028 needs `G-SIZING`'s named target override file.** The task says "the owned
  B07 Compose override path named in the approved sizing manifest". No
  `*b07*` Compose file exists today (audit §1g, §5.5) and the manifest is a
  `G-SIZING` output. → **028 stays `blocked`** until the Tech Lead/Codex supplies
  either the manifest path or a decision that no overrides are needed (task 028
  explicitly allows a "no-change result" if the manifest approves none).
- **026/027/029 depend on `G-B07` frozen inputs** (artifact IDs, authorized
  target, 35-file inventory). The batch *can* write the verifier/probe/oracle
  harness and unit-test it with synthetic fixtures, but cannot run the real
  35-file measurement or installed-wheel check. → keep them `pending` for the
  harness work, and treat the *acceptance* run as Codex-owned. Only if the harness
  strictly requires a frozen artifact ID at build time do they become `blocked`;
  the task text ("require a pinned artifact ID", task 026) allows the ID to be an
  input, so the harness remains `pending`.

All other `blocked` markings in the ordering table reflect only **intra-batch**
prerequisites (a prior task number), which the batch can satisfy itself.

### 3.3 Waves

**Wave 0 — Prerequisite-free (par=2 ready; one Implementor).**
001 (verify-only), 002. Both prereq-free and file-disjoint (audit §3c). Gate
touched: none yet.

**Wave 1 — Presentation fixture.**
003 (←002). **Ends at `G-PRESENTATION`** — Codex-owned. Artifact produced: 001
report + 002 fixture/manifest + 003 headless HTTP evidence. After the artifact,
004 and 006 unblock.

**Wave 2 — Export snapshot and commands.**
004 → 005 → 007 → 006 (006 sequenced after 007 for file ownership) → 008, then
009 → 010 → 011. Reach **`G-EXPORT`** — Codex-owned. Artifact produced: the full
callable export surface (005/006/007/009/010) plus wired actions (008/011).

**Wave 3 — Managed batch model + controller.**
012 → 013, 014 → 015 → 016 → 017 → 018 → 019. Batch-side domain model and
single-owner controller. (012 sits behind `G-BATCH`; the batch produces the
typed client + parity edit as its artifact.)

**Wave 4 — Batch UI and dashboard fence.**
020 → 021 (UI), and from 019: 022 → 023 → then 024 (←021,022,023). **Ends at
`G-BATCH-ACCEPT`** — Codex-owned.

**Wave 5 — Packaging candidate.**
025 (←`G-CANDIDATE` = G-EXPORT + G-BATCH-ACCEPT). **Ends toward `G-DV2-5`.**

**Wave 6 — Installed artifacts, sizing, deployment.**
026 (←`G-B07`) → 027 (←`G-INSTALLED`) → 028 (←027, `G-SIZING`) → 029 (←`G-B07`,
parallel-eligible with 026/027/028 but sequenced here per audit §3b). Ends at
`G-REAL-DATA`, then `G-DOCS`, `G-FINAL` (both Codex/downstream).

### 3.4 Parallel-safe pairs (only if a second Implementor existed)

- Wave 0: 001 ∥ 002 (disjoint).
- Wave 2: 009 ∥ the 006-via-007/005 line (009 ←004 only). Repo rule: one
  Implementor at a time, so keep sequential.
- Wave 3: 013 ∥ 014 (both ←012, disjoint).
- Wave 6: 026 ∥ 029 (both ←G-B07, disjoint) — but 029 feeds `G-REAL-DATA` with
  028, so sequence 026→027→028→029.

---

## 4. Per-task semantic units

Format: **Layer** · **Create/Change** (semantic targets, no line numbers) ·
**Callable surface** (Agent-First parity anchor) · **Tests (by behavior)** ·
**Verify**. Each entry quotes its plan source section.

---

### 001 · Finish v2 figure patch

- **Source:** `DV2-3D` (plan 26 L545–572); task file `001`.
- **Layer:** frontend figure module.
- **Create/Change:** `frontend/src/features/dashboards/ui/charts/managedChartV2Figure.ts`
  (`BarSeries` narrow local trace type, `barTrace`, `profileScatterAxes`);
  `frontend/src/features/dashboards/__tests__/ManagedDashboardView.test.tsx`.
- **Callable surface:** none new — verify the existing `convertManagedChart` /
  `convertManagedChartPresentation` exports stay intact (plan 26 L555).
- **Tests (behavior):** the 4 existing suites
  (`managedChartConversion.test.ts`, `ManagedChartRenderer.test.tsx`,
  `ManagedChartCard.test.tsx`, `ManagedDashboardView.test.tsx`) must still pass;
  assert zero data requests on palette change and unchanged V1 conversion. No new
  behavior expected (audit §4).
- **Verify:** `npm --prefix frontend run lint`; `npm --prefix frontend run build`;
  `npm --prefix frontend run test -- <the 4 suites> --coverage.enabled=false --maxWorkers=1`.
- **OPEN:** the task's "146 baseline cases" must be re-measured, not asserted
  (audit §5.8). Report the actual counts.

---

### 002 · Generate live v2 fixture

- **Source:** `DV2-3-VERIFY / B05` (plan 26 L588); task file `002`.
- **Layer:** Python test harness (`tests/`), no DB, no services.
- **Create/Change:** `tests/dashboard_packages/theiss_v2_live_fixture.py`; a
  deterministic unit test; reuse trusted fixture
  `tests/dashboard_packages/fixtures/theiss_design_v2/` as-is.
- **Callable surface:** the fixture generator function + its manifest emitter,
  callable without a browser (parity anchor for 003).
- **Tests (behavior):** repeated output is byte-identical; required Theiss CSV
  headers; eligibility of the A/B rows; literal `x=7.5` and `y=1300/15` expected
  values; paging/geometry isolation; the four overrides preserve the V1 data
  fingerprint when loaded.
- **Verify:** `.\Makefile.ps1 test-select tests/dashboard_packages -q` (in-container;
  libmagic absent on host, audit §6).
- **OPEN:** confirm "four overrides" = manifest/charts/filters/layout (audit §5.7);
  write to an explicit owned output dir only.

---

### 003 · Verify scoped http fixture

- **Source:** `DV2-3-VERIFY / B05` (plan 26 L587–589); task file `003`.
- **Layer:** Python test harness; consumes the public batch/query HTTP routes.
- **Create/Change:** `tests/dashboard_packages/theiss_v2_live_checks.py` + tests
  for its pure assertions.
- **Callable surface:** the probe function taking (base URL, dashboard IDs,
  credentials) from env only; sanitized output.
- **Tests (behavior):** exact request construction; deadline and failure exits
  with synthetic responses; options-only, market G01–G04, structure G05–G11;
  V1 without V2 fields; wrong-generation 409; literal search/paging; V2 centres;
  independent per-request row budgets (two scopes vs combined).
- **Verify:** `.\Makefile.ps1 test-select tests/dashboard_packages -q`.
- **OPEN:** browser geometry is explicitly out of scope (left to G-PRESENTATION).

---

### 004 · Capture export snapshot

- **Source:** `DV2-4A` (plan 26 L597–622, esp. L616–620); task file `004`.
- **Layer:** frontend export model.
- **Create/Change:** `frontend/src/features/dashboards/model/managedDashboardExportSnapshot.ts`;
  read seams `ManagedDashboardView.tsx`, `managedDashboardViewState.ts`
  (`buildManagedGeneration`, `ManagedHeaderActions`), `managedDashboardApi.ts`
  (`managedGenerationSignature`).
- **Callable surface:** `captureManagedExportSnapshot(input, target)` — the single
  function 005/006/010/011 consume (Agent-First anchor; UIs call the same).
- **Tests (behavior):** mismatch/duplicate/missing chart; unrelated PNG limit
  allowed; known-zero drawable; resolved vs unresolved year; all-empty PDF
  labelled placeholders; long labels; mutation of caller state after capture does
  not leak; metadata fields per the shared export contract (plan 26 L619).
- **Verify:** `npm --prefix frontend run test -- src/features/dashboards/model/managedDashboardExport.test.ts --coverage.enabled=false --maxWorkers=1` (test file added by 005/004 family).
- **NOTE (audit §5.10):** 004 defines the **one** versioned UTF-8 snapshot
  projection (`mkobi.export.snapshot.v1`) that 006 (PNG iTXt) and 010 (PDF
  `info.MKOBIExportSnapshotV1`) **must import**, never re-implement.

---

### 005 · Orchestrate export commands

- **Source:** `DV2-4A / DV2-4B` (plan 26 L608, L618, L643); task file `005`.
- **Layer:** frontend export model.
- **Create/Change:** `frontend/src/features/dashboards/model/managedDashboardExport.ts`.
- **Callable surface:** `exportManagedChartPng`, `exportManagedDashboardPdf`; one
  shared browser-work reservation (single in-flight slot). Parity anchor reused by
  008/011 (plan 26 L591, L645).
- **Tests (behavior):** busy/deferred/abort; session replacement; generation
  change; frozen palette; limit refusal; slot released only after cleanup; no
  partial bytes.
- **Verify:** jest/vitest suite for the module
  (`managedDashboardExport.test.ts`), plus `npm --prefix frontend run lint`.
- **NOTE:** injects render/encode/authority/clock adapters — headless-testable.

---

### 006 · Encode png snapshot metadata

- **Source:** `DV2-4B` (plan 26 L644); task file `006`.
- **Layer:** frontend export model.
- **Create/Change:** `frontend/src/features/dashboards/model/managedPngMetadata.ts`
  + a pure filename helper in the same area.
- **Callable surface:** PNG iTXt writer keyed `mkobi.export.snapshot.v1`; filename
  helper (`mkobi-` stem ≤120 ASCII, chart-code/dashboard fallback).
- **Tests (behavior):** independent fixture reader decodes the chunk; Cyrillic
  round-trip; bad CRC/length; duplicate keyword; trailing bytes; size limits;
  unchanged image bytes; control/path characters; filename fallback. Import the
  004 projection (do not duplicate — audit §5.10).
- **Verify:** `npm --prefix frontend run test -- src/features/dashboards/model/managedPngMetadata.test.ts ...`; plus 007's renderer suite.

---

### 007 · Render offscreen chart png

- **Source:** `DV2-4B` (plan 26 L641–643); task file `007`.
- **Layer:** frontend chart/Plotly adapter.
- **Create/Change:** `frontend/src/features/dashboards/ui/charts/managedChartExportRenderer.ts`;
  reuse `convertManagedChartPresentation` and `PlotlyComponent.tsx` config seam.
- **Callable surface:** one callable Plotly image adapter shared by PNG and PDF.
- **Tests (behavior):** Plotly mocked only at adapter boundary; exact figure
  options (logical dims, white bg, scale 2); no visible-DOM dependence; malformed
  output; refuse-before-render on oversize; rejection cleanup; no PDF import.
- **Verify:** `npm --prefix frontend run test -- src/features/dashboards/ui/charts/ManagedChartRenderer.test.tsx ...`.
- **RESEARCH Q (audit §4):** confirm `toImage` figure-object interop on
  `plotly.js-dist-min ^3.5.1` in Vite dev **and** prod (plan 26 L642). Delegate to
  a Researcher if the interop is not already proven by the existing runtime.

---

### 008 · Wire v2 chart png action

- **Source:** `DV2-4B` (plan 26 L645); task file `008`.
- **Layer:** frontend UI (card/renderer).
- **Create/Change:** `ManagedChartCard.tsx`, `ManagedChartRenderer.tsx`, the V2
  host input, card/renderer tests.
- **Callable surface:** the card action calls `exportManagedChartPng` (005).
- **Tests (behavior):** action present for known-zero; absent for nondrawable;
  one command invocation; unrelated result limit allowed; stale refusal/no
  download; Blob URL revoked; V1/unmanaged modebar unchanged; no analytic request.
- **Verify:** `npm --prefix frontend run test -- src/features/dashboards/__tests__/ManagedChartCard.test.tsx src/features/dashboards/ui/charts/ManagedChartRenderer.test.tsx ...`.

---

### 009 · Plan dashboard pdf pages

- **Source:** `DV2-4C` (plan 26 L668); task file `009`.
- **Layer:** frontend export model (pure planner).
- **Create/Change:** `frontend/src/features/dashboards/model/managedDashboardPdfPlan.ts`.
- **Callable surface:** `planManagedPdfPages(frozenRows, dims)` → ordered pages with
  positioned blocks; independent of the PDF library.
- **Tests (behavior):** 8 trusted rows / 11 positions; fitting and split pairs;
  long context continuation; status placeholders; aspect ratio preserved; post-fit
  9pt chart-label floor; exact page cap.
- **Verify:** `npm --prefix frontend run test -- src/features/dashboards/model/managedDashboardPdfPlan.test.ts ...`.
- **NOTE:** A3 landscape, 24pt margins, 12pt gaps are frozen (plan 26 L124).

---

### 010 · Encode dashboard pdf

- **Source:** `DV2-4C` (plan 26 L667–669); task file `010`.
- **Layer:** frontend UI adapter + dependency.
- **Create/Change:** `frontend/src/features/dashboards/ui/managed/managedDashboardPdf.ts`;
  a narrow ambient type declaration; `frontend/package.json` +
  `frontend/package-lock.json` (single pin `pdfmake@0.3.13`).
- **Callable surface:** lazy `pdfmake/build/pdfmake` + bundled `vfs_fonts` adapter;
  writes snapshot JSON to `info.MKOBIExportSnapshotV1` (imports 004's projection).
- **Tests (behavior):** document definition with a fake encoder; dependency delta;
  missing glyph refusal (parse Unicode cmap 4/12 from bundled Roboto TTF); literal
  Cyrillic metadata/pages; lazy import; Node 20 Docker build.
- **Verify:** `npm --prefix frontend run test -- src/features/dashboards/model/managedDashboardPdfPlan.test.ts src/features/dashboards/model/managedDashboardExport.test.ts src/features/dashboards/__tests__/ManagedDashboardView.test.tsx ...`; `npm --prefix frontend run build`.
- **RESEARCH Q (audit §4):** verify the exact `pdfmake@0.3.13` pin, types, Node 20
  Docker compatibility, production-only lazy chunk isolation, and glyph cmap
  (plan 26 L125, L667). Delegate to Researcher; Codex inspects the real PDF at
  `G-EXPORT`.
- **NOTE (audit §5.10):** must reuse 004's projection, not duplicate it.

---

### 011 · Wire dashboard pdf action

- **Source:** `DV2-4C` (plan 26 L670); task file `011`.
- **Layer:** frontend UI (V2 host header).
- **Create/Change:** `ManagedV2DashboardView` + host tests.
- **Callable surface:** header action calls `exportManagedDashboardPdf` (005).
- **Tests (behavior):** coherent all-11 export; refusal + no download on
  missing/limited data; stale async completion; PNG/PDF mutual exclusion; header
  reachable on failure; truthful empty/unavailable positions.
- **Verify:** `npm --prefix frontend run test -- src/features/dashboards/__tests__/ManagedDashboardView.test.tsx ...` + `npm --prefix frontend run build`.

---

### 012 · Add managed batch http client

- **Source:** `B06-A` (plan 23, B06 shared authority section L347–351; plan 26
  L129–131 timing); task file `012`.
- **Layer:** frontend shared types + upload API client.
- **Create/Change:** `frontend/src/shared/types/ingestionBatch.types.ts`;
  `frontend/src/features/upload/api/ingestionBatchApi.ts`;
  **`frontend/src/shared/types/enums.ts` (`SERVER_ONLY_FAMILIES`)**;
  **`frontend/src/shared/types/__tests__/enums.test.ts`**.
- **Callable surface:** `create`, `uploadMember`, `finalize`, `getStatus`, `load`,
  `cancel`, `clearData` over the exact existing dashboard-scoped routes
  (`/ingestion-batches`, `/{batch_id}`, `/{batch_id}/members/{member_id}`,
  `/{batch_id}/finalize`, `/{batch_id}/load`, `/{batch_id}/cancel`, `/data`).
  Shared Axios with explicit session revision, `AbortSignal`, timeout,
  `skipAuthRefresh`, `skipErrorToast`; FormData field `file`; no retry/replay.
- **Tests (behavior):** exact paths/body/status; multipart progress; nullable
  fields; real-interceptor 401 → one dispatch, no refresh; **enum parity**.
- **Verify:** `npm --prefix frontend run test -- src/shared/types/__tests__/enums.test.ts <api suite>`; `npm --prefix frontend run lint`.
- **RESEARCH Q (audit §4):** reconcile with the `SERVER_ONLY_FAMILIES` parity
  contract.
- **CRITICAL (audit §5.2):** `enums.ts` currently lists `IngestionBatchStatus`,
  `IngestionMemberStatus`, `IngestionCleanupStatus`, `IngestionDeliveryStatus`
  in `SERVER_ONLY_FAMILIES`, and `enums.test.ts` asserts `serverOnly ==
  SERVER_ONLY_FAMILIES` exactly. Adding mirrors for the first three (and
  `FileExtensionEnum`) **requires removing those names from
  `SERVER_ONLY_FAMILIES` in the same commit**, keeping only
  `IngestionDeliveryStatus` server-only. This is decision **D-08-3**. Task 012's
  text omits this edit; without it the parity test fails. Treat as an
  enum-parity lockstep change.

---

### 013 · Model batch draft and status

- **Source:** `B06-A`; task file `013`.
- **Layer:** frontend upload model (pure).
- **Create/Change:** `frontend/src/features/upload/model/managedBatchState.ts`.
- **Callable surface:** pure draft/inventory/progress transition functions used by
  the controller (015) and UI (020/021).
- **Tests (behavior):** duplicate-name → separate ordinal entries; invalid
  count/name (basename 1–255, csv/csv.gz, count 1–64); absent/mismatched inventory;
  byte-100 without completion; FAILED member count; zero eligible; terminal
  cleanup failure; higher generation legitimately lowers progress.
- **Verify:** `npm --prefix frontend run test -- <upload model suite>`; lint.

---

### 014 · Persist batch write intent

- **Source:** `B06-A`; task file `014`.
- **Layer:** frontend upload model (persistence).
- **Create/Change:** `frontend/src/features/upload/model/managedBatchPersistence.ts`
  (injected session storage; uses
  `AUTHENTICATED_SESSION_STORAGE_PREFIX` from `shared/auth/sessionStorage.ts`).
- **Callable surface:** save/load of version-1 known-batch + pending-write
  discriminator; separate unknown create/clear sentinels.
- **Tests (behavior):** throws; readback mismatch; separate sentinels; old/wrong
  actor record rejected (observation-only); failed removal preserves markers;
  exact retained fields; **no HTTP**.
- **Verify:** `npm --prefix frontend run test -- <persistence suite>`; lint.

---

### 015 · Create single owner batch lane

- **Source:** `B06-A`; task file `015`.
- **Layer:** frontend upload controller (framework-agnostic core + thin React hook).
- **Create/Change:** `frontend/src/features/upload/model/useManagedBatchController.ts`
  (`createManagedBatchController`) + upload feature public export. Extended in
  016–019.
- **Callable surface:** `createManagedBatchController` — the Agent-First parity
  anchor (plan 26 L131): UI and headless clients call the same controller.
- **Tests (behavior):** one owner; stale read rejected after newer op; same-actor
  relogin isolation; abort/cancel-before-dispatch; dispose sends no API writes;
  exact status key `['ingestionBatch', actorId, dashboardId, batchId, sessionRevision]`.
- **Verify:** `npm --prefix frontend run test -- <controller suite>`; lint.

---

### 016 · Observe known batch safely

- **Source:** `B06-A` + plan 26 shared batch timing contract L129–131; task file `016`.
- **Layer:** frontend upload controller.
- **Create/Change:** extend `useManagedBatchController.ts`
  (`observeKnownBatch`, `refreshStatus`, `setVisible`) + tests.
- **Callable surface:** controller commands (same as UI).
- **Tests (behavior):** visibility/focus coalescing; finite polls (300 reads/15 min)
  and backoff 2/5/10s; transport failure vs FAILED; resume history; same-generation
  stale result; lost response → no replay; ≤3 status GETs in 45s for known IDs.
- **Verify:** controller suite + lint.

---

### 017 · Send one batch inventory

- **Source:** `B06-A`; task file `017`.
- **Layer:** frontend upload controller.
- **Create/Change:** extend controller (`setFiles`, `removeDraftMember`,
  `reorderDraftMembers`, `start`) + admission tests; reuse 013/014.
- **Callable surface:** controller commands.
- **Tests (behavior):** duplicate names; partial transfer; configured 422 retains
  draft; lost create/PUT/finalize; exact send count (one create, sequential PUTs,
  one finalize); budget expiry (110s admission deadline); no finalize at byte 100.
- **Verify:** controller suite + lint.

---

### 018 · Handle overlap and cancel

- **Source:** `B06-A`; task file `018`.
- **Layer:** frontend upload controller.
- **Create/Change:** extend controller (`loadObservedWarning`, `cancel`) + tests.
- **Callable surface:** controller commands.
- **Tests (behavior):** non-overlap never calls Load; repeated warning tuple
  fencing; completed beats stale failure; Stop during transfer; definite refusal;
  lost Load/Cancel → no replay; hide/navigation never Cancel.
- **Verify:** controller suite + lint.

---

### 019 · Implement confirmed clear command

- **Source:** `B06-A / B06-C`; task file `019`.
- **Layer:** frontend upload controller.
- **Create/Change:** extend controller (`confirmClear`) + tests; inject host
  callbacks (barrier in 022).
- **Callable surface:** `confirmClear` — shared by UI (024) and headless.
- **Tests (behavior):** stale/double confirmation; marker failure; exact DELETE
  `/data`; EMPTY generation validation; lost response → no retry; 4xx refusal;
  accepted delete survives later refresh failure.
- **Verify:** controller suite + lint.

---

### 020 · Render managed upload dialog

- **Source:** `B06-B`; task file `020`.
- **Layer:** frontend upload UI.
- **Create/Change:** `frontend/src/features/upload/ui/ManagedBatchUploadModal.tsx`,
  `frontend/src/features/upload/ui/BatchFileDropzone.tsx`, feature exports +
  interaction tests.
- **Callable surface:** UI invokes the controller (015–019); controller stays
  outside the modal.
- **Tests (behavior):** keyboard order; two duplicate-name rows; actual mocked
  controller calls; hide/reopen without Cancel; disabled pending actions; warning
  only from observed `AWAITING_CONFIRMATION`.
- **Verify:** modal suite; `npm --prefix frontend run lint`.

---

### 021 · Render batch progress and recovery

- **Source:** `B06-B`; task file `021`.
- **Layer:** frontend upload UI.
- **Create/Change:** `frontend/src/features/upload/ui/BatchProgress.tsx`, wire into
  the managed modal + tests.
- **Callable surface:** renders controller state; offers controller actions.
- **Tests (behavior):** byte-100 PREPARING still incomplete; authoritative
  completed result; zero eligible; repeated warning; unknown create acknowledgment
  without a write; completed cleanup failure. No derived percentages.
- **Verify:** progress suite; lint.

---

### 022 · Fence dashboard after data write

- **Source:** `B06-C`; task file `022`.
- **Layer:** frontend dashboards API + view state + V2 host.
- **Create/Change:** `dashboardApi.ts`, `managedDashboardApi.ts`,
  `managedDashboardViewState.ts`, `ManagedV2DashboardView`; add real-QueryClient
  race tests.
- **Callable surface:** `refreshAfterBatch`, `acceptClearResult`,
  `reconcileCurrentData` exposed through the existing header seam.
- **Tests (behavior):** fresh cache still forces GET; late chart/option/detail
  after reset; concurrent newer publication; same-actor new revision; one refresh
  for zero eligible; history; failed read after accepted clear.
- **Verify:** `npm --prefix frontend run test -- src/features/dashboards/__tests__/dashboardApi.queryKey.test.tsx <race suite>`; lint.

---

### 023 · Scope saved v2 controls

- **Source:** `B06-C`; task file `023`.
- **Layer:** frontend dashboards model + V2 host.
- **Create/Change:** `frontend/src/features/dashboards/model/managedDashboardState.ts`
  (today persists fingerprint-only via `persistSelections`/`loadStoredSelections`);
  add actor/epoch-keyed authenticated session-storage record.
- **Callable surface:** restore/persist used by the host and headless; keep palette
  preference separate (`mkobi.dashboard.chart_palette.v2`).
- **Tests (behavior):** reload; same-epoch publication revalidates choices;
  external clear; same-fingerprint epoch change; A0 logout prevents late writes;
  off-page valid selections retained; legacy fingerprint-only records ignored.
- **Verify:** dashboard state suite; lint.

---

### 024 · Compose upload and reset actions

- **Source:** `B06-C`; task file `024`.
- **Layer:** frontend dashboards UI.
- **Create/Change:** `frontend/src/features/dashboards/ui/managed/ManagedDashboardActions.tsx`,
  `ClearDashboardDataDialog.tsx`; wire the `DashboardView` header seam + tests.
- **Callable surface:** one controller per actor/dashboard; confirm calls 019;
  022 handles result.
- **Tests (behavior):** EDIT/ADMIN/VIEW; no request on dismiss; one explicit
  DELETE; reset busy exclusion; safe incompatible recovery; lost-clear read-only
  path; history after reload; late result suppression; PDF action preserved.
- **Verify:** actions suite; `npm --prefix frontend run lint`.
- **Ends Wave 4 → `G-BATCH-ACCEPT`.**

---

### 025 · Package accepted v2 resource

- **Source:** `DV2-5` (plan 26 L690–702, L711–713); task file `025`.
- **Layer:** backend dashboard package *resource files* (not schema).
- **Create/Change:** replace only
  `src/mkobi/dashboard_packages/theiss/{manifest,charts,filters,layout}.json`
  from the accepted marked fixture; add scoped resource compatibility tests.
- **Callable surface:** use `DashboardPackageService.preview` /
  `DashboardPackageService.apply` (protocol in
  `interfaces/service_interfaces.py`), or the package routes in
  `api/routes/dashboard_packages.py` — **NOT a CLI**
  (`__main__.py` supports only `validate`, audit §5.4).
- **Tests (behavior):** changed definition fingerprint; retained V1 data hash;
  stable dashboard/chart IDs; no-op repeated apply; stale-generation refusal;
  readable old binding and old queued snapshot; reject promotion on data-contract
  change.
- **Verify:** `.\Makefile.ps1 test-select tests/dashboard_packages -q`.
- **RESEARCH Q (audit §4):** source of the "accepted marked fixture"; freeze the V1
  resource hash from the prior trusted Git revision.
- **OPEN:** the task says "existing preview/apply" as if CLI — it is a service
  method. Confirm with the Implementor before coding (audit §5.4).

---

### 026 · Verify installed package artifacts

- **Source:** `B07-A`; task file `026`.
- **Layer:** Python test harness.
- **Create/Change:** `tests/dashboard_packages/theiss_installed_release_check.py`
  + fixture tests. `pyproject.toml`/Docker changes need a separate Codex task if a
  seam is missing.
- **Callable surface:** verifier callable with a pinned artifact ID input; prints
  sanitized version/hash evidence.
- **Tests (behavior):** missing resource; processor mismatch; MIME refusal
  (real csv/csv.gz); sanitization; explicit timeouts; API/worker import equality.
- **Verify:** `.\Makefile.ps1 test-select tests/dashboard_packages -q`.
- **RESEARCH Q (audit §4):** wheel build + installed-layout import without a source
  mount.
- **NOTE:** run against the installed wheel is Codex-owned (`G-INSTALLED`); the
  batch builds the harness.

---

### 027 · Measure bounded source capacity

- **Source:** `B07-B`; task file `027`.
- **Layer:** Python test harness.
- **Create/Change:** `tests/dashboard_packages/theiss_measure_sources.py` +
  synthetic tests; reuse trusted preprocessing + bounded preparation path.
- **Callable surface:** read-only capacity probe with positive stop limits input.
- **Tests (behavior):** truncated gzip; expansion cap; deadline; partial output;
  counts; cleanup; source-file preservation.
- **Verify:** `.\Makefile.ps1 test-select tests/dashboard_packages -q`.
- **RESEARCH Q (audit §4, §5.5):** the 35-file inventory is absent; define stop
  limits. Real all-35 evidence is Codex-owned (`G-SIZING`).

---

### 028 · Apply approved import bounds

- **Source:** `B07-B`; task file `028`.
- **Layer:** deployment config (Compose override), not code.
- **Create/Change:** update the **owned B07 Compose override path named in the
  approved sizing manifest**; add a focused config check only if validators miss
  the wiring.
- **Callable surface:** n/a (config); resolved settings are inspectable via
  `.\Makefile.ps1 config`.
- **Tests (behavior):** exact resolved API/worker nonsecret settings;
  positive/coherent lease, row, storage, memory limits; existing config +
  managed-preparation refusal tests.
- **Verify:** `.\Makefile.ps1 config`; `.\Makefile.ps1 test-select tests/dashboard_packages -q`.
- **RESEARCH Q (audit §4):** which Compose override path exists (none today).
- **OPEN / BLOCKED:** target override file unknown; `G-SIZING` artifact missing
  (audit §5.5). If the manifest approves no changes, return a no-change result.
  **Ask the Tech Lead for the manifest path or a no-change decision before coding.**

---

### 029 · Add independent chart value oracle

- **Source:** `B07-C`; task file `029`.
- **Layer:** Python test harness (Polars for projection; plain arithmetic for
  expected values).
- **Create/Change:** `tests/dashboard_packages/theiss_v2_value_oracle.py` +
  synthetic tests.
- **Callable surface:** oracle taking an explicit projected slice + query context;
  returns numeric aggregates only; does not call production reducers.
- **Tests (behavior):** leap cutoff; absent-vs-zero; duration zero denominator;
  5/10-week scatter centres independent of selected marks; eligibility/audience;
  four measures; full-market denominator/Others; G03 cutoff; channel suffix fold.
- **Verify:** `.\Makefile.ps1 test-select tests/dashboard_packages -q`.
- **RESEARCH Q (audit §4):** confirm the exact accepted API result shape to compare
  against. Real representative + all-35 UI imports are Codex-owned (`G-REAL-DATA`).

---

## 5. Test strategy (global rules)

1. **Backend Python tests run in-container:** `.\Makefile.ps1 test-select <paths>`.
   A host `pytest` cannot collect any module whose import graph reaches
   `src/mkobi/services/file_processing.py` because `libmagic` is absent on the
   host (audit §6). This applies to tasks 002, 003, 026, 027, 029 (all Python
   harnesses) and any touched backend test.
2. **Frontend tests run host-native:** `npm --prefix frontend run test -- <paths>`;
   lint via `npm --prefix frontend run lint`; build via
   `npm --prefix frontend run build`. `fe-install` must have run once.
3. **Meaningful behavior/architecture tests only.** No trivial getter/setter tests.
   Every test names the *behavior* it protects (mismatch, refusal, replay,
   authority loss, epoch change, etc.). Tests of module internals are not
   acceptable.
4. **Task 001's "146 baseline cases" must be re-measured, not assumed** (audit
   §5.8). Plan 26 records a 455-test/44-file frontend baseline (L710); B05 recorded
   368 tests/43 files. Report the actual measured count in the task 001 evidence.
5. **Task 012 enum-parity lockstep (mandatory).** `enums.test.ts` asserts
   `serverOnly == SERVER_ONLY_FAMILIES` exactly and that no mirrored family is in
   the allow-list. Mirroring `IngestionBatchStatus`, `IngestionMemberStatus`,
   `IngestionCleanupStatus` and `FileExtensionEnum` **requires removing those names
   from `SERVER_ONLY_FAMILIES` in the same commit**, keeping
   `IngestionDeliveryStatus` server-only (decision D-08-3). Tests:
   `frontend/src/shared/types/__tests__/enums.test.ts`.
6. **Python harness hygiene:** `logging.getLogger(__name__)` only (no `print()`);
   sanitized output only (statuses, IDs, generation, numeric evidence); Polars only
   for projection; plain arithmetic for independent expected values; write only to
   explicitly owned output directories; no DB/services for fixture generation.
7. **Agent-First parity:** every UI action must invoke the same callable the tests
   exercise headlessly (005 commands, 015 controller, 018/019 commands).
8. **Verification commands per task** are listed in §4; use them verbatim.

---

## 6. Risk register

Per-task high-risk failure modes and mitigations, plus the known discrepancies
(audit §5) each Implementor must be told.

| task | risk | specific failure mode | mitigation |
|---|---|---|---|
| 004 | high | Duplicated snapshot projection: 006/010 re-implement instead of importing 004's, diverging metadata. | 004 owns the projection; 006/010 import it. Enforce via the 010 tests asserting the same version key. |
| 005 | high | Partial output released on authority loss / timeout; second concurrent export. | Single reservation held until cleanup; recheck authority before release; no bytes on refusal. |
| 007 | high | Plotly `toImage` figure-object interop differs dev vs prod; oversize allocated before refusal. | RESEARCH Q; check dims/budget before allocation; Plotly mocked at adapter boundary only. |
| 010 | high | `pdfmake@0.3.13` glyph gaps, non-isolated chunks, Node 20 build break. | RESEARCH Q; bundled Roboto cmap parse; refuse missing glyph; lazy import; Docker build check. |
| 012 | high | Enum-parity test breaks because `SERVER_ONLY_FAMILIES` is not edited in lockstep. | **D2 below.** Edit allow-list + `enums.test.ts` in the same commit. |
| 015 | high | Two owners/writes racing; dispose issues a Cancel. | Synchronous claim; exact cache cancellation; dispose sends no writes. |
| 016 | high | Unbounded polling or replay of uncertain writes. | Finite polls + backoff + budgets; never replay; ≤3 GETs/45s. |
| 017 | high | Double finalize / finalize before all members uploaded. | One create, sequential PUTs, one finalize only after authoritative completion. |
| 018 | high | Load double-send; Cancel on hide/navigation. | Warning tuple fencing; hide/navigation never Cancel. |
| 019 | high | Double DELETE; retry after lost response. | Confirmation-time scope capture; no retry; ambiguity → read-only reconcile. |
| 022 | high | Stale chart/option/detail admitted after reset; multiple refreshes. | Cancel/await exact keys before forcing one GET; coalesce to one refresh. |
| 023 | high | Cross-actor/epoch restore; late write after logout. | Key by actor/dashboard; live-revision check at read/write; ignore legacy records. |
| 024 | high | Reset on dismiss; VIEW user mutating; double DELETE. | Explicit confirm only; ACL gates; busy exclusion; one DELETE. |
| 025 | high | Definition hash unchanged (resource not actually updated) or data hash changed (contract drift). | Assert changed definition fingerprint + equal V1 data hash + no-op apply. |
| 027 | high | Unbounded expansion (gzip bomb); source files mutated. | Positive stop limits; stream and stop at cap; owned output dir; preserve sources. |
| 028 | medium | Applying overrides that break admission validation or lease/heartbeat safety. | Keep global defaults + admission validation; coherent positive limits; config check. |

### Known discrepancies (audit §5) — tell the Implementor

- **D1 — 001 premise stale.** "Finish the existing uncommitted figure patch" is
  wrong: the tree is clean and the patch is committed (7096e46f, 0d58eab1); the
  file already carries the fixes. → **Investigate, do not re-implement.** Residual
  type errors surface via `npm --prefix frontend run build`. Marked
  `[SPEC-DEVIATION]`.
- **D2 — 012 parity guard.** Mirroring the ingestion families requires editing
  `SERVER_ONLY_FAMILIES` in the same commit or `enums.test.ts` fails (D-08-3). See
  §5.5 and task 012 above. Marked `[SPEC-DEVIATION]`.
- **D3 — 012–029 are backend-complete.** The ingestion-batch backend
  (models/routes/service/enums/tests) already exists and is documented as
  implemented; 012–024 are **frontend-only**. Do not touch accepted backend code
  except 028's config and 025's resource files. `[DOC-UPDATE]`.
- **D4 — 025 "existing preview/apply" are service methods, not CLI.** Use
  `DashboardPackageService.preview`/`.apply` (or the package routes), not a CLI
  (`__main__.py` supports only `validate`). `[SPEC-DEVIATION]`.
- **D5 — 028 target override file unknown.** No B07 Compose override exists today;
  the path comes from the not-yet-produced `G-SIZING` manifest. Marked unknown;
  ask the Tech Lead.
- **D6 — plan cross-references to removed YAML.** Plan 23 references
  `THEISS-B06.yaml`/`THEISS-B07.yaml`; neither exists (retrievable via
  `git show 3429f433:`). Do not recreate them. `[DOC-UPDATE]`.
- **D7 — 002 "four overrides".** Confirm the count maps to
  manifest/charts/filters/layout (4 files). Preserve the V1 data fingerprint when
  the overrides are loaded.
- **D8 — test-count expectations.** 001's "146 baseline cases" must be
  re-measured (see §5.4). `[DOC-UPDATE]`.
- **D9 — 004 spelling `OUTPUT_LIMIT`** matches
  `DashboardQueryRowStatus.OUTPUT_LIMIT` (consistent — no action).
- **D10 — duplication candidates.** **004/006/010 must share one snapshot
  projection** (004 defines it; 006/010 import it). 003/027 may share HTTP/probe
  helpers. No duplication of the projection.

---

## 7. Agent assignment per task

Economical: agents only where a real decision is open. Otherwise **Implementor
direct**. Naming the exact open question (audit §4) where a Researcher is
justified; the audit's "Planner needed: yes for all" is acknowledged but treated
as the plan's stage-verification convention, not a per-task Planner session.

| task | assignment | justification |
|---|---|---|
| 001 | Implementor-direct (verify-only) | No open decision; re-measure counts and confirm build. |
| 002 | Implementor-direct | Fixture generation is deterministic; prerequisite-free. |
| 003 | Implementor-direct | Probe construction is prescribed; browser geometry is out of scope. |
| 004 | Implementor-direct | Contract frozen (plan 26 L616–620). |
| 005 | Implementor-direct | Contract frozen (plan 26 L618). |
| 006 | Implementor-direct | CRC/iTXt spec fixed (plan 26 L644). |
| 007 | **Researcher** | Q: "Confirm `toImage` figure-object interop on `plotly.js-dist-min ^3.5.1` in Vite dev and prod" (plan 26 L642). Then Implementor. |
| 008 | Implementor-direct | Wiring only; contract fixed. |
| 009 | Implementor-direct | Layout frozen (A3/24pt/12pt/9pt floor). |
| 010 | **Researcher** | Q: "Verify `pdfmake@0.3.13` pin, types, Node 20 Docker compat, production chunk isolation, and bundled Roboto glyph cmap." Then Implementor. |
| 011 | Implementor-direct | Wiring only. |
| 012 | **Researcher** | Q: "Reconcile the four ingestion mirrors with the `SERVER_ONLY_FAMILIES`/`enums.test.ts` parity contract (D-08-3) — exact names to add and remove." Then Implementor. |
| 013 | Implementor-direct | Pure transitions; contract fixed. |
| 014 | Implementor-direct | Persistence contract fixed. |
| 015 | Implementor-direct | Timing contract fixed (plan 26 L129–131). |
| 016 | Implementor-direct | Timing contract fixed. |
| 017 | Implementor-direct | Admission flow fixed. |
| 018 | Implementor-direct | Single-send contract fixed. |
| 019 | Implementor-direct | Clear contract fixed. |
| 020 | Implementor-direct | UI over the controller. |
| 021 | Implementor-direct | UI over the controller. |
| 022 | Implementor-direct | Barrier contract fixed. |
| 023 | Implementor-direct | Epoch/actor keying fixed. |
| 024 | Implementor-direct | Composition over 019/021/022. |
| 025 | **Researcher** + **Validator** | Q: "Identify the source of the 'accepted marked fixture' and freeze the V1 resource hash from the prior trusted revision." Validator: independent review of the packaged resource vs verified overlay before `G-DV2-5`. |
| 026 | **Researcher** | Q: "Determine wheel build + installed-layout import without a source mount." Then Implementor. |
| 027 | **Researcher** | Q: "Define stop limits; the actual 35-file inventory is absent." Then Implementor. |
| 028 | **Researcher** | Q: "Which Compose override path exists — none today?" Then Implementor (blocked pending `G-SIZING`). |
| 029 | **Researcher** | Q: "Confirm the exact accepted API result shape to compare against." Then Implementor. |

**Auditor** is justified only if a task's evidence premise is doubted. The audit
already resolved 001's; no other task needs a fresh Auditor upfront. **Validator**
is justified at 025 (resource vs overlay) and at each Codex gate (outside this
batch). **Planner refine** is available for 028 (simple) on request.

---

## 8. Progress log

Empty. The Tech Lead appends one row per status change. Append format:

```
| date | task | agent | status change | commit hash | note |
```

Example row (do not treat as real):

```
| 2026-11-07 | 001 | Implementor | pending → done | <hash> | verify-only; 4 suites green; baseline re-measured to NNN |
```

Rules: one row per transition; `commit hash` is the exact commit that carries the
evidence (use `-` when the change is verify-only with no diff); `note` records the
observed evidence, not intent. Keep the ordering table's `status` column in sync
by editing it in place; do not rewrite §4.

### Rows

| date | task | agent | status change | commit hash | note |
|---|---|---|---|---|---|
| 2026-11-07 | batch | Validator | final gate: ACCEPT WITH FOLLOW-UPS | 5c82160e | 0 MUST-FIX. FE 69 files / 1056 tests green, lint+build clean; BE 927 passed + 1 deliberate red (026); BE typecheck 12 errors proven pre-existing at 0d58eab1. Follow-ups FU-1..FU-8 in .ai/tmp/validation-final-batch.md (FU-5 packaging defect is out of batch authority). |
| 2026-11-07 | 001 | Implementor | pending → done | 3de7bac1 | Verify-only premise confirmed. 4 named suites 146/146 pass (baseline "146" measured, accurate). Gates were RED before: lint `no-unsafe-return` in ManagedDashboardView.test.tsx, build TS2353 `offsetgroup` + TS2322 `markers+text` under @types/plotly.js@3.0.10. Fixed with a local discriminated `PlotTrace` union + typed test helper; behaviour unchanged. lint + build green. Roadmap status synced. |

---

## 9. Definition of done

### Per wave

- **Wave 0** (001, 002): 001 verify-only report recorded (actual baseline count);
  002 fixture generates deterministically with a manifest; both verified.
- **Wave 1** (003): headless HTTP probe passes against an isolated target or its
  pure assertions pass with synthetic responses; `G-PRESENTATION` artifact handed
  to Codex.
- **Wave 2** (004–011): snapshot module + callable commands + PNG/PDF encode +
  wired actions all green; `G-EXPORT` surface complete (lint, build, focused
  suites).
- **Wave 3** (012–019): typed client + parity lockstep + domain model +
  single-owner controller with bounded polling, admission, single-send Load/Cancel
  and clear; all green.
- **Wave 4** (020–024): managed dialog + progress/recovery + dashboard fence + epoch
  scoping + composed actions; `G-BATCH-ACCEPT` surface complete.
- **Wave 5** (025): V2 resource assembled; changed definition fingerprint, equal V1
  data hash, stable IDs, no-op apply, stale-generation refusal; `G-DV2-5`-ready.
- **Wave 6** (026–029): installed verifier, capacity probe, applied bounds (or
  no-change result), oracle all green; `G-REAL-DATA` inputs ready.

### Final-gate checklist

1. **Validator pass** — independent Validator accepts 025's packaged resource and
   the batch's test evidence; every task's acceptance checks met.
2. **Docs update** — the affected docs (API capability inventory, upload/query/
   deployment pages, verification playbook) are updated per D01 (Codex/
   docs-specialist; outside this batch but recorded as a gate dependency).
3. **Roadmap close-out** — §2 ordering table statuses all `done` (or explicitly
   `blocked` with the Codex gate named); §8 Progress log terminates at the final
   accepted commit; this file is signed and dated.

---

Signed: Planner, 2026-11-07
