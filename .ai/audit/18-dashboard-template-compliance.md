# Audit 18 — Dashboard template compliance against `DIA-1` … `DIA-4`

| Field | Value |
| --- | --- |
| Task | `375` — audit dashboard template compliance (read-only research) |
| Role | Auditor (architecture / correctness / operational readiness) |
| Date | 2026-12-11 |
| Repository | `C:\py_dev\mkobi\.worktrees\nimble-circuit` |
| Branch | `worktree/mkobi-nimble-circuit-2caa5836` |
| HEAD | `965c7ec67fb763150b817b27f6ce8cdac42ec4c8` — `docs(frontend): cite the THF-06 ruling rather than a deletable research record (368, TRR-02)`, 2026-12-11 22:09:35 +0300 |
| Worktree state at observation | At audit start: `git status --porcelain` → ` M .ai/tasks/todo/369-isolate-chart-rendering-from-draft-filter-state.yaml`, ` M .ai/tasks/todo/374-declare-filter-dependencies-and-gate-apply-on-evidence.yaml`, `?? .ai/plans/97-batch-368-381-execution.md`. **During the audit window a concurrent in-flight implementor added 61 uncommitted lines to `frontend/src/shared/components/PlotlyComponent.tsx`** (observed at audit end: `git status` additionally shows ` M frontend/src/shared/components/PlotlyComponent.tsx`, `1 file changed, 61 insertions(+)`). No committed file changed. **This audit modified nothing**; every citation is to the committed blob at `965c7ec6` (verified with `git show HEAD:<path>` where the working tree diverged). |
| Mode | Read-only. Two focused frontend test lanes were executed (results in §0.2). |
| Status | **SIGNED** |

Design authority for this task: plan 96 §5.D (`.ai/plans/96-dashboard-interaction-and-render-isolation.md:199-209`), plan 97
(`.ai/plans/97-batch-368-381-execution.md:37-38`, `:72-74`), and the registered rulings `DIA-1` … `DIA-4`
(`docs/00-overview/decision-register.md:180-183`). Inputs read, not restated: the signed batch audit
`.ai/tmp/audit-batch-368-381.md` (advisory `F2`, `:255-258`).

---

## 0. Revision and scope

### 0.1 Boundary statement

This audit judges **the committed tree at `965c7ec6`**. It is not a judgement of the working tree, of a branch in
flight, or of a plan's intent.

At observation time tasks `369`, `373` and `374` were in flight in this worktree: the task cards for `369` and `374`
carried working-tree amendments, plan 97 was untracked, and part-way through the audit window a concurrent implementor
added 61 uncommitted lines to `frontend/src/shared/components/PlotlyComponent.tsx` (see the header). No **committed**
production, test, documentation or contract file differs from `965c7ec6`; every citation below therefore names the
committed blob, and the one file the working tree diverged on was re-read from `HEAD` before it was cited. Therefore:

- Every gap that a **plan-registered task already owns** is recorded as *planned* or *in-flight remediation* with that
  owner, and is **not** proposed as a `375` remediation candidate. Owners: `369` (render isolation), `370`/`372`
  (server read shape and coverage boundary), `373` (per-control validity), `374` (declaration and evidence gate).
- A gap is a `375` **candidate** only where no planned or in-flight task owns it. Such a candidate is named by the
  shared module and symbol that would change, never by a template.
- A gap that cannot be closed in shared infrastructure is returned to the maintainer with its evidence instead of
  being turned into a candidate (§5.3).

Out of scope, as the card states: any code change (remediation is `376`); the mechanisms owned by `369`, `372`, `373`
and `374` (the audit judges compliance, it does not re-specify them); the standard's documentation (`379`–`381`);
integrated milestone verification (`382`).

### 0.2 Commands used (exact, with output)

```
git rev-parse HEAD                 -> 965c7ec67fb763150b817b27f6ce8cdac42ec4c8
git branch --show-current          -> worktree/mkobi-nimble-circuit-2caa5836
git status --porcelain             -> M .ai/tasks/todo/369-...yaml
                                      M .ai/tasks/todo/374-...yaml
                                      ?? .ai/plans/97-batch-368-381-execution.md
git log -1 --date=iso --format="%h %ad %s"
                                    -> 965c7ec6 2026-12-11 22:09:35 +0300 docs(frontend): cite the THF-06 ruling ...
git diff --stat                    -> 2 task cards, 134 insertions(+), 18 deletions(-); no source file
                                      (at first observation; see the header row for the later concurrent
                                      `M frontend/src/shared/components/PlotlyComponent.tsx`)
.\Makefile.ps1 fe-test-fast managedV2DraftState.test.tsx
                                    -> Test Files 1 passed (1); Tests 21 passed (21); 4.52 s
.\Makefile.ps1 fe-test-fast ManagedDashboardView.test.tsx
                                    -> Test Files 1 failed | 1 passed (2); Tests 1 failed | 120 passed (121);
                                       430.93 s   (one failure, see §7.5)
npm --prefix frontend run test -- --coverage.enabled=false ManagedDashboardView.test.tsx \
    -t "never dispatches a restored invalid value and applies the corrected ids on an explicit Apply"
                                    -> Test Files 1 passed | 1 skipped (2); Tests 1 passed | 120 skipped;
                                       18.50 s   (the same case passes in isolation)
```

Read (not executed) for evidence: `frontend/src/features/dashboards/**` (ui, model, api, `__tests__`),
`frontend/src/features/admin/**`, `src/mkobi/dashboard_packages/**`, `src/mkobi/services/dashboard_query_service.py`,
`src/mkobi/db/repositories/dashboard_query_repo.py`, `src/mkobi/models/{dashboard_query,enums,dashboard_package}.py`,
`src/mkobi/api/routes/dashboard_packages.py`, `docs/07-frontend/{architecture,pages}.md`,
`docs/00-overview/decision-register.md`, `docs/99-reference/agent-verification-playbook.md`,
`docs/99-reference/api-capability-inventory.md`, `tests/dashboard_packages/test_dashboard_query_*.py`,
`.ai/plans/96-*.md`, `.ai/plans/97-*.md`, `.ai/tasks/todo/369-*.yaml`, `.ai/tasks/todo/373-*.yaml`,
`.ai/tasks/todo/374-*.yaml`, `.ai/tmp/audit-batch-368-381.md`.

**Not executed:** the backend suites that would re-measure `DIA-4` at this HEAD (they need the test database stack);
the production-build `Plotly.react` trace; any browser session. See §7.

### 0.3 The rulings as judged

Each ruling is judged as its registered sentence, not as the mechanism a task happens to implement
(`docs/00-overview/decision-register.md:180-183`):

- **`DIA-1`** — a draft filter edit dispatches **no chart data read, reconstructs no figure and produces no plot
  render** while the applied selection and every legitimate chart input are unchanged; chart components are isolated
  from unrelated parent state by stable inputs.
- **`DIA-2`** — dependencies are **declared by the backend** on the option-control contract (`context_slots`) and
  consumed by the client **without local inference**; an edit revalidates only the controls whose declared context
  changed.
- **`DIA-3`** — Apply availability follows **established validity**, not the existence of a pending request; evidence
  stays reusable while its context and data generation are unchanged; an invalid or not-yet-established affected
  value still blocks.
- **`DIA-4`** — an options-only read performs **no chart calculation and no full-relation coverage calculation**,
  returns **index-supported** observed bounds, and marks coverage **explicitly uncomputed**; zero is never
  substituted for an uncomputed value; chart reads keep the exact calculation.

---

## 1. Surface enumeration

Every surface at this revision that renders — or can render — filtered dashboard data, named by its entry module. One
route mounts dashboards: `/dashboard/:id` → `DashboardView` (`frontend/src/app/routes.tsx:90-99`), whose discriminator
is `config.package_binding` (`frontend/src/features/dashboards/ui/DashboardView.tsx:23-60`): a present binding routes
to the managed host, an absent one to the preserved legacy host.

| # | Surface | Entry module (file:line) | What renders filtered dashboard data | Reachable at this revision? |
| --- | --- | --- | --- | --- |
| **S1** | Managed V2 host | `frontend/src/features/dashboards/ui/managed/ManagedDashboardView.tsx:863` (`ManagedV2DashboardView`), dispatched from `:1818-1824` | Draft/applied controls (`ManagedDashboardFilters`, `:1789`), `ManagedDashboardLayout` + `ManagedChartCard` per chart (`:1804-1814`), chart PNG/PDF actions (`:1773-1783`) | Yes. Theiss carries `entity_scope_v2` (`src/mkobi/dashboard_packages/theiss/manifest.json:8-21`), so it is V2 (`managedDashboardState.ts:84-86`) and is the measured fixture |
| **S2** | Managed V1 host | `ManagedDashboardView.tsx:351` (`ManagedV1DashboardView`) | `ManagedBody` (`:221-334`): filter panel, `ManagedChartCard` per chart, header action seam | Yes, for any binding without `entity_scope_v2`. No shipped package is V1 (`theiss` is V2), but a retained frozen-V1 binding is staged as a live acceptance target (`tests/dashboard_packages/theiss_v2_browser_targets.py:10-28`, `docs/99-reference/agent-verification-playbook.md:816-821`) |
| **S3** | Unmanaged / legacy | `frontend/src/features/dashboards/ui/UnmanagedDashboardView.tsx:260`, mounted by `DashboardView.tsx:54-60` | `DashboardFilters` (`:420-431`) → `useAggregatedData` (`:334-341`) → `ChartRenderer` (`:492`) → `PlotlyChart` | Yes. Staged as a live acceptance target beside S1 and S2 (`agent-verification-playbook.md:816-821`) |
| **S4** | Package templates | `src/mkobi/dashboard_packages/theiss/` — `manifest.json`, `filters.json`, `charts.json`, `layout.json`, `metrics.json` | Declares the filtered controls (`filters.json:1-84`) and the charts each control scopes (`chart_ids` on every filter) | **Exactly one package exists at this revision.** `src/mkobi/dashboard_packages/` contains `theiss` only; no second template can be judged |
| **S5** | Admin | `frontend/src/features/admin/ui/AdminPanel.tsx:8-27` → `DashboardManagement.tsx:85` (+ `CreateDashboardDialog.tsx`) | **Nothing filtered.** A `DataGrid` of dashboard metadata (`DashboardManagement.tsx:311-360`), create/edit/delete dialogs, and one `POST …/apply`. The only chart/filter mentions are prose (`CreateDashboardDialog.tsx:350`) | Yes (`/admin`, `routes.tsx:100-111`), but it renders no filtered dashboard data |
| **S6** | Preview | — | **Absent at this revision.** The only preview is a *definition diff*: `POST /api/v1/dashboards/packages/{key}/preview` returns `DashboardPackagePreview` = `package_key`, `dashboard_id`, `fingerprint`, `data_contract_fingerprint`, `changes`, `requires_acknowledgement`, `definition_revision` (`src/mkobi/models/dashboard_package.py:91-100`; route `src/mkobi/api/routes/dashboard_packages.py:66-74`) — no rows, no charts, no filters executed. No frontend consumer renders it (`frontend/src/features/admin/model/dashboardPackage.types.ts:43`: the preview fields are "deliberately not modelled") | No filtered-data preview surface exists |
| **S7** | Managed export (PNG / PDF) | `frontend/src/features/dashboards/ui/managed/useManagedChartPngAction.ts`, `useManagedDashboardPdfAction.tsx`, `frontend/src/features/dashboards/model/managedDashboardExportSnapshot.ts` | Renders the accepted charts and their coverage into a PNG/PDF from `exportCapture` (`ManagedDashboardView.tsx:1613-1629`) | Yes, V2 only (the actions are V2 affordances, `:1587-1600`, `:1631`) |

**Enumerated and excluded** (no filtered dashboard data): `DashboardList.tsx` (ownership list of dashboards);
`LogViewer.tsx` (admin logs with its own local draft/applied pair, no chart data); the upload surfaces
(`UploadModal`, `ManagedBatchUploadModal`, `useManagedBatchLane`); the chart *presentation* modules
(`charts/*`, `managedDashboardPdf.ts`, inspection tooling) which consume already-filtered payloads and are judged as
the surfaces above.

**Enumeration findings against the card's premise** (batch-audit advisory `F2`, now settled):

1. "the package templates … (name each)" resolves to **one** template, `theiss`. There is no second template to
   differentiate a verdict by, which is itself a material fact: the rulings were measured on the only template that
   exists.
2. The admin surface renders **no filtered data**; it is not a dashboard rendering surface.
3. The claimed filtered-data **preview surface does not exist** at this revision. This audit records the absence with
   evidence (§1 row S6) rather than inventing a surface.

---

## 2. Surface × rule matrix (summary)

Verdict legend: `compliant` = judged and satisfied with cited evidence; `gap` = judged and violated (severity in
§3); `unverified` = cannot be measured at this revision, never reported as compliant; `not exercised` = the surface
contains no such path (the rule's subject does not occur there), evidenced; `absent` = the surface does not exist.

| Surface | `DIA-1` draft → no read / no figure / no plot | `DIA-2` declared deps, no local inference | `DIA-3` Apply on established validity | `DIA-4` options-only read shape |
| --- | --- | --- | --- | --- |
| **S1** Managed V2 | **gap** · critical · measured 33 `Plotly.react` per draft edit | **gap** · major · client slot switch + whole-draft key | **gap** · major · `!optionStoreCurrent` disables Apply | **gap** · major · coverage computed on every option read; bounds unindexed; no uncomputed state |
| **S2** Managed V1 | **gap** · major · edit re-reads charts and unmounts them | **gap** · major · inherits the same local slot switch | **gap** · major · no Apply row, no validity gate | **gap** · major · same backend path as S1 |
| **S3** Unmanaged legacy | **gap** · major · 300 ms auto-commit, no staging at all | **gap** · major · options are a file property, never revalidated | **gap** · major · Apply is not a gate; nothing blocks | not exercised · no options-only package read |
| **S4** `theiss` template | **gap** · critical · same defect, observed through its own data | **gap** · major · declares bindings, not dependencies | **gap** · major · same gate as S1 | **gap** · major · same backend path |
| **S5** Admin | not exercised | not exercised | not exercised | not exercised |
| **S6** Preview | absent | absent | absent | absent |
| **S7** Export (PNG/PDF) | **gap** · major · inherits the host's per-render capture literal | not exercised | not exercised | **unverified** · no artifact measured with an uncomputed payload |

Counts: **16 gap cells**, carrying **10 distinct root causes** (S4 mirrors S1 in every rule; S7 `DIA-1` mirrors S1);
**1 critical**, **15 major**; **7 not-exercised cells**; **4 absent cells**; **1 unverified cell**.

---

## 3. Surface-by-rule evidence

### 3.1 `DIA-1` — a draft edit dispatches no chart read, reconstructs no figure, produces no plot render

| Surface | Verdict · severity | Evidence |
| --- | --- | --- |
| S1 V2 | **gap · critical** | The *read* half is compliant: chart bodies are built from `applied` only (`ManagedDashboardView.tsx:926-928`) and the chart query keys derive from those requests (`:938-941`), so a draft edit cannot dispatch a chart read. The *render* half is violated: one checkbox click produced **33 completed `Plotly.react` calls (11 charts × 3)** and **220 764 DOM mutations** in plot subtrees, with long tasks up to **15.5 s** (plan 96 §7 `:267-278`; audit 17). Causes are resident at this HEAD: inline `renderChart` closures (`:312-329` on the V1 body, `:1805-1814` on the V2 layout), a fresh `exportCapture` literal (`:1613-1629`), a render-phase `optionCache` write (`:980-988`), unmemoised `ManagedChartCard` (`ManagedChartCard.tsx:178`), and per-render layout/config allocations (`ManagedChartRenderer.tsx:338`, `:78-290`; `PlotlyComponent.tsx:47-61`, committed blob — §7.6). | 
| S2 V1 | **gap · major** | No staging exists: `useManagedDashboardControls.setSelection` commits every non-continuous control immediately (`managedDashboardState.ts:1507-1523`); the committed selection is the request context (`:1542-1545`), and the V1 host keys its request on that context (`ManagedDashboardView.tsx:423-434`), sending `chart_ids: null` once an audience is chosen (`:429`). So **one edit = one chart read**. The chart region additionally unmounts while that read is in flight — `showCharts = !failure && !query.isFetching && …` (`:258`) feeds `renderChart` returning `null` (`:312-313`) — so the figures are destroyed and rebuilt per edit rather than merely re-rendered. No measurement exists (§7.1); the verdict rests on the code path. |
| S3 Unmanaged | **gap · major** | `DashboardFilters.handleFilterChange` commits the parent selection on a **300 ms timer** (`DashboardFilters.tsx:118-138`) with no Apply precondition; the parent stores it as the applied selection (`UnmanagedDashboardView.tsx:344-350`) which is the query key of `useAggregatedData` (`:322-341`; `dashboardApi.ts:332`), and each response hands fresh `graph` objects to `ChartRenderer` (`UnmanagedDashboardView.tsx:460-495`). An edit therefore reaches both chart data and chart rendering without any Apply. The Apply button that exists (`DashboardFilters.tsx:141-148`, `:198`) does not gate anything — it only flushes the same commit. Documented as current behaviour (`docs/07-frontend/pages.md:166-169`). |
| S4 `theiss` | **gap · critical** | Same root as S1: `theiss` is the fixture those measurements were taken on (plan 96 §7). The template itself contributes a *static* chart scope per filter (`filters.json:11,23,35,46,56,69,82`) and no chart lifecycle declaration; the render defect lives in the host that renders it. Judged separately because the ruling binds the template, not only the host. |
| S5 Admin | **not exercised** | Renders a metadata grid and dialogs only (`DashboardManagement.tsx:311-360`); no chart or filter component is imported anywhere under `frontend/src/features/admin/` (grep: only prose at `CreateDashboardDialog.tsx:350`). |
| S6 Preview | **absent** | §1 row S6. |
| S7 Export | **gap · major** | `exportCapture` is reconstructed on every host render as a conditional object literal (`ManagedDashboardView.tsx:1613-1629`), including during a draft edit; `369`'s target list names it (`.ai/tasks/todo/369-*.yaml:86`). The artifact itself is only produced on demand and issues no request (`managedDashboardExportSnapshot.ts:21-27`), so the gap is the per-render reconstruction, not an export-time read. |

### 3.2 `DIA-2` — dependencies declared by the backend and consumed without local inference

| Surface | Verdict · severity | Evidence |
| --- | --- | --- |
| S1 V2 | **gap · major** | The client reconstructs slot semantics locally: `resolveRequestSlot` maps `binding`/`field`/`parameter` through a hand-written switch with a hardcoded field allowlist (`managedDashboardState.ts:128-170`, e.g. `:151-167`), and `isSupportedControl` turns an unlisted field into an unsupported control (`:108-122`) — a client allowlist of its own, which the ruling forbids. The option store is keyed by the whole draft option request (`ManagedDashboardView.tsx:922-936`, `:1241`), so one edit re-asks everything: measured **1 options-only POST per click asking for 7 controls while only `entity_ids` changed** (plan 96 §7 `:273`). No `context_slots` field exists on the wire: `OptionControl` declares only `control_id`, `label`, `kind`, `scope`, `binding`, `default_policy`, `default`, `multiple`, `required` (`src/mkobi/models/dashboard_query.py:669-680`), and architecture.md:593-594 confirms it. Test that pins the whole-store read today: `ManagedDashboardView.test.tsx:3242` ("recovers a 401 on the option-store read a category draft edit dispatches"). |
| S2 V1 | **gap · major** | Same local switch (imported from the same module), plus a second whole-store read: the V1 host asks one option page for **every** supported non-number control on each request (`ManagedDashboardView.tsx:411-421`, `:423-434`). No dependency declaration is consumed and no dependents are selected. |
| S3 Unmanaged | **gap · major** | The surface does not consume an option-control contract at all. Per-field vocabularies come from a legacy read keyed only by `filter_name` (`DashboardFilters.tsx:230-240`; `dashboardApi.ts:411-417`) and are pinned for the process lifetime — `staleTime: Infinity`, invalidated only on upload (`dashboardApi.ts:418-424`, `:376`) — a deliberate design ("the option list is a function of the uploaded file"). Consequence: a category edit revalidates **no** vocabulary, so a stale advertiser list can offer values outside the new predicate. |
| S4 `theiss` | **gap · major** | The template declares `binding`/`field`/`parameter` per control (`filters.json:6-8,29-30,52,57,65,70,77-78`) and a static `chart_ids` scope, but no dependency set. The asymmetry the ruling exists for is visible in this very template: `category` and `audience` genuinely move four vocabularies while `entity_ids` looks like a predicate and is not (`.ai/tasks/todo/374-*.yaml:41-53`). |
| S5 Admin | **not exercised** | No option read path. |
| S6 Preview | **absent** | §1 row S6. |
| S7 Export | **not exercised** | The export path issues no option read (`managedDashboardExportSnapshot.ts:21-27`). |

### 3.3 `DIA-3` — Apply availability follows established validity, not a pending request

| Surface | Verdict · severity | Evidence |
| --- | --- | --- |
| S1 V2 | **gap · major** | The gate is the pending store, twice. In the view: `disabled: !optionStoreCurrent || !audienceSelected`, `pending: !optionStoreCurrent` (`ManagedDashboardView.tsx:1587-1600`), where `optionStoreCurrent` is "the accepted option snapshot's key equals the whole draft option request's key" (`:1241`, key built at `:929-936`). In the model: `apply()` returns `'pending_validity'` unless a validity record exists **for the byte-identical draft** (`managedDashboardState.ts:1293-1312`, `:1297`), and `applyValidity` records evidence keyed to the draft, not to the option context plus data generation (`:1375-1395`). So a brand toggle — which provably changes no vocabulary — still blocks Apply. The behaviour is pinned as intended by `managedV2DraftState.test.tsx:129` ("refuses Apply until the draft context has an accepted validity snapshot"), executed green at this HEAD (21/21, §0.2), and by `ManagedDashboardView.test.tsx:3040` ("distinguishes a pending validity check from a missing selection"). |
| S2 V1 | **gap · major** | There is no Apply row: `ManagedDashboardFilters` renders it only when an `apply` action is supplied (`ManagedDashboardFilters.tsx:113-114`, `:246-247`) and the V1 body supplies none (`ManagedDashboardView.tsx:285-299`). Validity is display-only: `applyValidity` merely records `invalidByControl` (`managedDashboardState.ts:1535-1540`), while `requestEnabled = audienceChosen(filters, selections)` (`:1547-1548`, `:277-282`) — a value whose validity is unknown, or known invalid, is dispatched as soon as an audience exists. Apply availability therefore follows neither validity nor a pending request: it does not exist. |
| S3 Unmanaged | **gap · major** | No staging and no validity authority. The `Apply` button commits immediately (`DashboardFilters.tsx:141-148`), the 300 ms timer commits without it (`:118-138`), and the only gate is the served `availability === 'unavailable'` field, which strips a key from the payload (`UnmanagedDashboardView.tsx:319-332`) without establishing value validity. A restored value the server later refuses surfaces as an empty chart, not as a blocked Apply. |
| S4 `theiss` | **gap · major** | Same root as S1: `theiss` is the fixture whose Apply row is gated by `optionStoreCurrent` (`ManagedDashboardView.tsx:1587-1600`). Judged separately because the ruling binds the template. |
| S5 Admin | **not exercised** | No Apply control over filtered data. |
| S6 Preview | **absent** | §1 row S6. |
| S7 Export | **not exercised** | The export consumes the applied pair and gates on generation coherence, not validity (`ManagedDashboardView.tsx:1601-1617`; `sameChartSelection` `:202-213`). It can neither Apply nor block an Apply. |

### 3.4 `DIA-4` — options-only reads do no chart or full-relation coverage work, index-supported bounds, explicit uncomputed

| Surface | Verdict · severity | Evidence |
| --- | --- | --- |
| S1 V2 | **gap · major** | (1) **Coverage is calculated on every options-only read.** The query body calls `_option_pages` and then `_coverage` unconditionally (`src/mkobi/services/dashboard_query_service.py:801-806`); `_coverage` issues `observed_range` (`:2787-2805`), which runs `min/max/count(distinct …)` over the stored relation (`src/mkobi/db/repositories/dashboard_query_repo.py:523-548`) — measured **2.0 s** on the live dataset (plan 96 §7 `:275`). (2) **Bounds are not index-supported.** Both `observed_range` (`:532`) and `_observed_bounds` (`:1599-1611`) build the predicate on `_typed_date()` (`:250`), a cast; measured **8 258 ms and `Parallel Seq Scan` versus 2.5 ms and `Index Scan`** with the typed key, `Buffers 87 669` vs `8` (plan 96 §7 `:276`), against an index that exists (`src/mkobi/db/models/aggregated_data.py:73`; `alembic/versions/000000000009_add_aggregate_date_index.py:44`). (3) **Uncomputed cannot be expressed, and zero is the default.** `DashboardQueryCoverage` has exactly one member, `OBSERVED_ONLY` (`src/mkobi/models/enums.py:719-722`), and `CoverageMetadata.observed_date_count` defaults to `0` with `observed_start/end = None` (`src/mkobi/models/dashboard_query.py:633-640`). (4) **A consumer would read that zero as data**: `coverageText` prints `no observed dates … (0 dates)` (`ManagedChartCard.tsx:126-134`, rendered at `:317`, `:328`). Chart reads today do keep the exact calculation (same `_coverage` path), so that clause is satisfied. |
| S2 V1 | **gap · major** | Identical backend path: when no audience is chosen the V1 request is `chart_ids: []` with `options: …` (`ManagedDashboardView.tsx:428-431`) and reaches the same `_option_pages` + `_coverage` pair (`dashboard_query_service.py:801-806`), the same cast-based bounds and the same single-member coverage enum. No separate measurement exists; the verdict is the shared code path. |
| S3 Unmanaged | **not exercised** | The surface issues no options-only package-query read: its data path is `/data/aggregated` (always chart data, `dashboardApi.ts:318-341`) plus the legacy per-field vocabulary read, which takes no context and executes no coverage calculation (`dashboardApi.ts:411-417`). The rule's subject does not occur here. |
| S4 `theiss` | **gap · major** | Same root as S1: the template's option controls are served by the same `_option_pages`/`_coverage` path (`dashboard_query_service.py:801-806`) and the same test fixture exercises it (`tests/dashboard_packages/test_dashboard_query_options.py:39-42` builds every options-only request as `chart_ids=[]`). |
| S5 Admin | **not exercised** | No query read. |
| S6 Preview | **absent** | §1 row S6. |
| S7 Export | **unverified** | The artifact is a projection of an accepted response (`managedDashboardExportSnapshot.ts:21-27`) and embeds the per-chart metric-coverage state (`:11-13`); whether the date-range coverage line — the one that would print an uncomputed count — reaches the artifact was not measured, and no artifact exists with an uncomputed payload at this revision (the state cannot be produced yet, §3.4 S1). Recorded as unverified, not compliant. |

---

## 4. Per-surface verdict

**S1 — Managed V2 (`ManagedDashboardView.tsx:863`).** The only surface with any measurement, and the one the rulings
were written from. It has the platform's best architecture — a real draft/applied split in which chart requests are
built from `applied` only (`:926-928`) — and it still fails all four rulings as registered: its figures are
reconstructed and re-plotted on every draft edit (33 `Plotly.react`, 220 764 mutations, up to 15.5 s of blocked main
thread), its client infers the dependency set locally from `binding`/`field`/`parameter` and re-asks all seven option
controls for a one-control change, its Apply is disabled by the pending option store rather than by established
validity, and its options-only read performs the full-relation coverage scan on unindexed bounds with no way to say
"uncomputed". Every one of these is already owned by a registered task (`369`, `374`, `373`, `370`/`372`), so the
audit's contribution is confirmation that the measured defect set is exactly the registered remediation set and that
no fifth defect is hiding behind it.

**S2 — Managed V1 (`ManagedDashboardView.tsx:351`).** A legacy host that shares the V2 card, the V2 filter panel and
the V2 model module, but none of the staging: a selection edit *is* the applied selection, so it dispatches a chart
read, unmounts the chart region for the duration of the read (`:258`) and rebuilds every figure. It holds no Apply
row at all (`ManagedDashboardFilters.tsx:113-114`), so `DIA-3` has no subject to comply with, and it asks every
control's options on every request. Its `DIA-4` position is not its own: it rides the same backend read as V2 and is
closed by the same fix. No shipped package is V1, but a frozen-V1 binding is a retained, live acceptance target, so
the surface is not dead and cannot be judged compliant on the grounds that nobody uses it.

**S3 — Unmanaged legacy (`UnmanagedDashboardView.tsx:260`).** The weakest compliance: it has no draft state, no
validity authority and no dependency consumption, and it commits an edit to the chart path after a 300 ms timer
without an Apply. The `Apply` button it renders is not a gate, which makes the control misleading as well as
ineffective. Its only defence is that its options are deliberately a property of the uploaded file (pinned
`staleTime: Infinity`), a design that predates `DIA-2` and directly contradicts it. This surface is where the
rulings' platform-wide claim is actually tested, and it does not hold. Two of its three `DIA-1`/`DIA-2`/`DIA-3` gaps
cannot be closed by a shared-infrastructure patch (§5.3).

**S4 — `theiss` template (`src/mkobi/dashboard_packages/theiss/`).** The only template in the tree, and the one every
measurement was taken on. Judged on its own axis it fails `DIA-2` on declaration: it publishes each control's
`binding`/`field`/`parameter` and a static per-filter `chart_ids` scope, and publishes no dependency set, so the client
must infer. Its other three cells are the host's cells observed through its own data — which is the audit's central
finding: there is no second template, so "the platform complies" and "Theiss complies" are the same sentence, and
today that sentence is false for all four rules.

**S5 — Admin (`AdminPanel.tsx:8` → `DashboardManagement.tsx:85`).** Not a rendering surface. It lists dashboard
metadata, creates dashboards (including from a package, one `POST …/apply`) and edits names and descriptions; it
imports no chart or filter component and renders no filtered data. All four cells are honestly `not exercised`; the
card's premise that an admin surface renders filtered dashboard data is refuted at this revision.

**S6 — Preview.** Absent. The platform has a *definition preview* — a commit-free diff of charts, filters and layouts
with `requires_acknowledgement`, no rows and no query execution (`models/dashboard_package.py:91-100`) — and the
frontend deliberately does not model it (`admin/model/dashboardPackage.types.ts:43`). No filtered-data preview exists,
so no verdict cell can be earned; inventing one would have produced a compliance claim with nothing behind it.

**S7 — Managed export (`useManagedChartPngAction.ts`, `useManagedDashboardPdfAction.tsx`).** A projection of an
accepted applied pair, correctly fenced on generation coherence and never draft-derived, so it is not a second
staging surface. It inherits the host's per-render `exportCapture` reconstruction, which is `369`'s target, and its
`DIA-4` position is unmeasured: no artifact exists that was produced from an uncomputed coverage payload, because
that payload cannot be produced yet.

---

## 5. Remediation candidates

Preference order, per plan 96 §5.D (`:199-209`): a shared-infrastructure fix that every surface inherits; a
surface-specific implementation is not a candidate; a gap that needs a new wire contract or a product decision is
returned to the maintainer (§5.3).

### 5.1 Candidate table (one row per blocking gap cell)

Owners: `369`/`370`/`372`/`373`/`374` are already registered (planned or in flight); `376` is the shared-remediation
task this matrix scopes; `maintainer` rows are in §5.3.

| # | Gap | Owner | Shared module and symbol to change | Observable behaviour that proves closure |
| --- | --- | --- | --- | --- |
| C1 | S1 `DIA-1` | `369` (in flight) | `frontend/src/features/dashboards/ui/managed/ManagedChartCard.tsx` (`ManagedChartCard`), `ManagedDashboardView.tsx` (`ManagedV2DashboardView` figure inputs, `renderChart`, `exportCapture`), `ui/charts/ManagedChartRenderer.tsx`, `shared/components/PlotlyComponent.tsx` | One draft edit on a mounted dashboard produces **0** `Plotly.react` against the measured 33, and a genuine input change still produces exactly 1 |
| C2 | S4 `DIA-1` | `369` (same root) | as C1 (theiss is the fixture) | as C1, measured on the Theiss package |
| C3 | S7 `DIA-1` | `369` (same root) | `ManagedDashboardView.tsx:1613-1629` (`exportCapture`) | The capture identity is unchanged across a draft edit (a re-render no longer allocates a new capture) |
| C4 | S1 `DIA-2` | `374` (in flight) | `src/mkobi/models/dashboard_query.py` (`OptionControl.context_slots`), `src/mkobi/services/dashboard_query_service.py` (`_context`, `_option_context`), `frontend/.../model/managedDashboardState.ts` (invalidation set) | A brand toggle revalidates **0** controls and one options read asks only affected controls; a category toggle revalidates exactly its declared dependents |
| C5 | S4 `DIA-2` | `374` (same root) | as C4 (declaration derived from the executed context, not authored in the template) | The Theiss controls' published slots match the slots their own SQL reads; no client-side mapping is consulted |
| C6 | S1 `DIA-3` | `373` + `374` (in flight) | `frontend/.../model/managedDashboardState.ts` (`apply`, `applyValidity`, validity record), `ManagedDashboardView.tsx` (`applyAction`), `ManagedDashboardFilters.tsx` | A brand toggle leaves Apply **enabled** with no request; an unknown or invalid affected value still blocks; Apply is no longer disabled by `optionStoreCurrent` |
| C7 | S4 `DIA-3` | `373` + `374` (same root) | as C6 | as C6, on the Theiss Apply row |
| C8 | S1 `DIA-4` | `370` + `372` (planned) | `src/mkobi/services/dashboard_query_service.py` (`_option_pages`/`_coverage` — skip coverage when `chart_ids` is empty), `src/mkobi/db/repositories/dashboard_query_repo.py` (`observed_range`, `_observed_bounds` — index-supported bounds), `src/mkobi/models/enums.py` (`DashboardQueryCoverage` uncomputed member), `ManagedChartCard.tsx` (`coverageText`) | An options-only payload carries no chart and no coverage calculation, its bounds statement's plan uses `idx_aggregated_data_dashboard_graph_date` with no sequential scan, its coverage state reads **uncomputed** rather than `0 dates`, and the chart-read payload keeps the exact numbers |
| C9 | S2 `DIA-4` | `372` (same root) | as C8 | as C8, on a `chart_ids: []` V1 discovery request |
| C10 | S4 `DIA-4` | `370` + `372` (same root) | as C8 | as C8, on the Theiss option controls |
| C11 | S2 `DIA-1` | **`376` (candidate)** | `frontend/.../model/managedDashboardState.ts` (`useManagedDashboardControls` — no draft/applied), `ui/managed/ManagedDashboardView.tsx` (`ManagedBody`, the `showCharts`/`isFetching` gate at `:258`) | On a V1 binding, an edit that is not applied issues **no** chart read and the mounted card produces **0** `Plotly.react`; a chart read happens only on an explicit commit |
| C12 | S2 `DIA-2` | **`376` (candidate)** | `frontend/.../model/managedDashboardState.ts` (`resolveRequestSlot` consumption, `isSupportedControl`, the option revalidation set), `ManagedDashboardView.tsx` (`optionPageRequests` at `:411-421`) | Only the declared dependents of an edit are re-read; an absent or unknown declaration falls back to "all affected" (slow-but-correct) and the client keeps no allowlist of its own |
| C13 | S2 `DIA-3` | **`376` (candidate)**, or maintainer retirement decision (§5.3 R3) | `frontend/.../model/managedDashboardState.ts` (`useManagedDashboardControls` — adopt the staged model and a validity record), `ManagedDashboardFilters.tsx` (Apply row) | A selection whose validity is not established or is invalid is never dispatched; Apply exists and reflects established validation only |
| C14 | S3 `DIA-1` | **`376` (candidate)** | `frontend/src/features/dashboards/ui/DashboardFilters.tsx` (`handleFilterChange` — remove the 300 ms auto-commit; Apply becomes the only commit), `UnmanagedDashboardView.tsx` (`handleFilterChange`) | Between an edit and Apply, no `/data/aggregated` request is issued and the plot subtree sees **0** `Plotly.react`; Apply produces exactly one |

C11–C14 are the only rows a `376` implementor must scope from this audit. C1–C7 are already registered and in flight;
C8–C10 are registered but not yet in flight. None of the rows asks for a template-specific workaround: every row
names a shared module.

### 5.2 No-gap and unverified cells

S5 (four cells), S3 `DIA-4` and S7 `DIA-2`/`DIA-3` are `not exercised` and need no remediation; S6 is absent; S7
`DIA-4` is `unverified` and cannot become a candidate until an artifact can be produced from an uncomputed payload
(which C8 creates).

### 5.3 Returned to the maintainer (cannot be closed in shared infrastructure)

| # | Gap | Reason it is not a candidate | Evidence |
| --- | --- | --- | --- |
| R1 | S3 `DIA-2` | Closing it requires a **scoped option read** on the legacy path: today the vocabulary endpoint takes only `filter_name` and is pinned for the process lifetime as "a function of the uploaded file". A shared-infrastructure patch cannot make a context-free endpoint context-aware; the options are a new wire contract (or the retirement of the legacy surface). That is a product decision, not a `376` implementation. | `DashboardFilters.tsx:230-240`; `dashboardApi.ts:411-425`; deliberate design stated at `dashboardApi.ts:418-422`; documented at `pages.md:166-169` |
| R2 | S3 `DIA-3` | Depends on R1: an evidence-based Apply for the legacy surface needs a validity authority for legacy filters, which does not exist on the legacy read (the by-name server backstop is the only check). Building one is the same new contract as R1. | `DashboardFilters.tsx:141-148`; `UnmanagedDashboardView.tsx:319-332`; no validity call anywhere in `UnmanagedDashboardView.tsx` |
| R3 | S2 `DIA-2`, `DIA-3` (disposition) | The *fix* is a shared module (C12, C13), but whether it should be done at all is an owner decision: managed V1 has no shipped binding, and routing it through the staged model is a second full consumer of the declared contract. Retiring managed V1 would close both gaps by removal. The maintainer should choose before `376` is dispatched, or `376` will silently grow into a host migration. | S2 has no shipped package (`manifest.json:8-21` makes `theiss` V2); the V1 surface is nonetheless staged live (`agent-verification-playbook.md:816-821`) |

---

## 6. Findings and recommendations (advisory)

| # | Label | Finding | Recommendation | Effort | Priority |
| --- | --- | --- | --- | --- | --- |
| F1 | `[SPEC-DEVIATION]` | Task `375`'s enumeration premise names "the package templates" (plural), "admin and preview surfaces that render filtered dashboard data". At this revision there is one template, the admin surface renders no filtered data, and no filtered-data preview exists. | Keep this audit's settlement (§1) as the record; when `376` is scoped, read its file list against S1–S4 only. Correct the card's premise if it is reused. | trivial | recommended |
| F2 | `[DOC-UPDATE]` | `docs/07-frontend/architecture.md` §"Current implementation and known gaps" (`:582-594`) lists only V2-host gaps, while the same page's normative subsection binds "every dashboard template that renders charts" (`:529`). A reader concludes the unmanaged and V1 surfaces are compliant. | The known-gaps list should name the surfaces this audit finds non-compliant (S2, S3 by rule) and the "one template measured" residual. Owner: `379`/`381`, not this task. | small | recommended |
| F3 | `[DOC-UPDATE]` | `docs/07-frontend/pages.md:166-169` documents the unmanaged auto-request as intended behaviour and contrasts it with managed Apply, without saying the contrast is a ruled non-compliance. | Add one sentence pointing at `DIA-1` and the known-gaps list so the page stops reading as an endorsement. Owner: `381`. | trivial | recommended |
| F4 | `[BEST-PRACTICE]` | The legacy surface renders an `Apply` button that gates nothing (`DashboardFilters.tsx:141-148`, `:198`), which is more misleading than no button: the user cannot tell that the change already committed. | If C14 is dispatched, the button becomes meaningful; if the maintainer keeps auto-commit, remove the button rather than leave a no-op gate. | trivial | recommended |
| F5 | `[BEST-PRACTICE]` | No automated test pins the unmanaged draft→chart path, so a regression there (or its eventual fix) is unprotected; `UnmanagedDashboardView.test.tsx` covers paging and truncation only. | `377`/`378`'s contract suites should include one unmanaged case per rule they claim platform-wide, or the rules should be documented as managed-only until then. | small | recommended |

---

## 7. Honesty section

### 7.1 What could not be measured, and why

- **S2 (managed V1) and S3 (unmanaged) interaction behaviour is unmeasured.** Both are live surfaces — the staged
  acceptance target hands over `retained_v1` and `unmanaged` routes (`agent-verification-playbook.md:816-821`) — but
  the stage only proves each route answered `200 text/html`; it performs no filter interaction. No `Plotly.react`
  count, no request log, no main-thread trace exists for either. Their `DIA-1`/`DIA-2`/`DIA-3` verdicts rest on the
  code paths cited in §3, not on a run. I have marked them `gap`, not `unverified`, because the violating path is
  unconditional and readable (an edit is the applied selection; a 300 ms timer commits; no Apply gate exists) — but a
  reader should treat their severities as code-derived, not measured.
- **`DIA-4` was not re-executed at this HEAD.** Re-measuring `observed_range` and the bounds plan needs the test
  database stack. The cited numbers (2.0 s; 8 258 ms vs 2.5 ms; `Parallel Seq Scan` vs `Index Scan`) are plan 96 §7's,
  taken on the documented 269 892-row dataset. What *is* verified here is the code path that produces them
  (`dashboard_query_service.py:801-806`, `:2787-2805`; `dashboard_query_repo.py:523-548`, `:1599-1611`) and the
  contract's inability to express uncomputed (`enums.py:719-722`; `dashboard_query.py:633-640`).
- **No production-build trace and no browser session** were run, so S1's render half is cited from plan 96 §7 and
  audit 17 rather than re-captured.
- **S7's `DIA-4` is `unverified`**, deliberately not `compliant`: the artifact path exists, but no artifact can exist
  with an uncomputed payload until `372` introduces the state, so there is nothing to inspect.

### 7.2 Cells whose verdict rests on inference rather than direct evidence

- S2 `DIA-4` and S4 `DIA-4` are inferred from the shared backend path (same request shape, same service methods) rather
  than measured per surface; the inference is strong (one service, one code path) but it is an inference.
- S4's `DIA-1`/`DIA-3` cells are the S1 cells observed through the template's own data; they are not an independent
  measurement of template behaviour, because a template has no executable behaviour of its own.
- S7's `DIA-1` cell rests on reading the capture literal, not on a render count.

### 7.3 The residual: one measured baseline

The only measured surface is managed V2 over the `theiss` package. Every quantitative statement in this audit traces
to that baseline: 33 `Plotly.react` per draft edit, 220 764 DOM mutations, up to 15.5 s of blocked main thread, one
options-only POST asking 7 controls for 1 change, 2.0 s of `count(distinct)`, 8 258 ms vs 2.5 ms on the bounds
predicate (plan 96 §7 `:267-278`). **No other surface and no other template has been measured, because no other
template exists and no other surface has a measurement lane.** This is the residual the rulings always carried: the
audit converts "probably fine" into "unmeasured", and reports it as such rather than as compliance.

### 7.4 What "not exercised" means in this matrix

`not exercised` is a claim about the *surface*, not about the rule: the surface contains no path to which the rule
applies (S5 has no chart/filter rendering; S3 has no options-only package read; S7 issues no read). It is evidenced in
each cell. It is not a synonym for `compliant`, and no surface is declared compliant anywhere in this audit.

### 7.5 Test-lane observation (not a compliance finding)

The focused V2 integration suite `ManagedDashboardView.test.tsx` reported **1 failed | 120 passed (121)** in
430.93 s, the failure being `never dispatches a restored invalid value and applies the corrected ids on an explicit
Apply` (`ManagedDashboardView.test.tsx:1560`; failing assertion at `:1592`). The same case **passes in isolation** (1 passed | 120 skipped, 18.50 s).
I did not establish a cause; the run duration (≈7 min for 118 tests, versus a 4.5 s suite for 21 unit tests) suggests
environment load or cross-test pollution rather than a committed regression. I did not re-run the full suite after the
concurrent `369` edit appeared in the working tree (§7.6), so order-sensitivity versus load remains undetermined.
Recorded here because it is the only red signal observed, and because a suite that is order-sensitive makes any
test-name citation weaker evidence than its name suggests. It does not change any verdict in §3 (no verdict rests on
that test).

### 7.6 A moving worktree during the audit window

`frontend/src/shared/components/PlotlyComponent.tsx` gained 61 uncommitted lines while this audit was running, written
by the in-flight `369` implementor (that file is in `369`'s target list, `.ai/tasks/todo/369-*.yaml:105-110`). The
consequence for a reader: **a re-run of `S1`'s render measurement today would measure a tree that is neither
`965c7ec6` nor the final `369` delivery**, so this audit's S1 numbers are the plan 96 §7 baseline, not a fresh capture.
The citations in §3 were taken from the committed blobs (the diverged file was re-read with `git show HEAD:<path>`).
Nothing in this audit depends on the working-tree change.

---

SIGNED: auditor, 2026-12-11, HEAD `965c7ec67fb763150b817b27f6ce8cdac42ec4c8`

### Erratum 2026-12-12

This erratum corrects **one** internal inconsistency in §2 of this audit: the roll-up tally sentence, not any verdict,
severity per cell, root-cause count, finding or remediation candidate. It is issued against the same audited revision
as the body — `965c7ec67fb763150b817b27f6ce8cdac42ec4c8` — and does not re-base the audit or re-measure anything.

**What §2 said (line 154):** "**1 critical**, **15 major**". **What §2's own matrix says:** two cells are `critical` —
S1 Managed V2 `DIA-1` (line 145) and S4 `theiss` `DIA-1` (line 148) — and every other gap cell is `major`. The
per-cell matrix, and the §3 tables that repeat it (S1 `DIA-1` and S4 `DIA-1` at §3.1, all remaining gap cells at
`major`), are authoritative; the roll-up was a transcription error.

**Corrected tally.**

- **16 gap cells**, of which **2 `critical`** (S1 `DIA-1`, S4 `DIA-1`) and **14 `major`**.
- **7 `not exercised` cells**, **4 `absent` cells**, **1 `unverified` cell**, **0 `compliant` cells**.

**Reconciliation.** 16 + 7 + 4 + 1 = 28 = 7 enumerated surfaces (S1–S7) × 4 rulings (`DIA-1` … `DIA-4`), with every
cell present exactly once. The 16 gaps still carry the **10 distinct root causes** stated in the body (S4 mirrors S1
in every rule; S7 `DIA-1` mirrors S1); that count and its mirroring note are unaffected.

No surface verdict, severity, evidence citation, finding (`F1`–`F5`), remediation candidate (`C1`–`C14`), maintainer
return (`R1`–`R3`) or honesty statement changes. Both `critical` cells remain owned as the body states: `369`, in
flight at the audited revision, with `370`/`372` unaffected by this correction.

SIGNED: auditor, 2026-12-12, HEAD `c68b719cfe8d7cacec046b77d51b7bfdd55e15d4`
