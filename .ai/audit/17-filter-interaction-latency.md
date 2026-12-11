# Audit 17 — Managed filter interaction latency (Theiss / "Бренд" checkbox)

Status: audit complete, read-only. No production code was changed.
Scope: the observed 2–3 s freeze when checking a checkbox in the `entity_ids` multiselect on
`/dashboard/b6c559c8-b912-436e-9735-1ee7e5bfb937`.
Method: static trace of the click path end-to-end, plus `EXPLAIN (ANALYZE, BUFFERS)` reproducing the
repository statements against the **running dev stack** (`mkobi-db-1`, database `bidb`, dashboard
`b6c559c8-…`, graph `9ca87ec3-…`, 269 892 rows). Absolute SQL times below are from *this* dev box and are
**not** comparable to the reporter's machine; only plan shape and statement count are portable.

---

## 1. Architecture as found — the click path

One checkbox click today is **two full dashboard commits and 2 × 11 Plotly re-plots**:

1. MUI `Select` fires `onChange` → `ManagedV2MultiSelect.tsx:372-375` → `ManagedFilterControl` inline
   `onChange` (`ManagedDashboardFilters.tsx:223`) → `handleChange` (`ManagedDashboardView.tsx:1391-1421`).
2. `handleChange` performs, in one event: `captureSelectedLabels` (1400), `setRetainedLabels` (1402),
   `setReissueFor` (1413), `setApplyNotice(null)` (1415), `controls.setSelection` (1419).
3. The draft changes → `optionStoreRequest`/`optionStoreKey` change (`922-935`) → a new
   `useQuery` observer (`1139-1141`) is registered in an effect and only then dispatches the POST.
   **The network does not start until the click's synchronous render + effect flush has finished.**
4. The draft change also changes `optionCache.context` → a **render-phase `setState`** (`983-987`)
   forces one immediate extra render pass of the whole V2 view.
5. Every render of `ManagedV2DashboardView` re-renders `ManagedDashboardLayout` with a fresh
   `renderChart` closure (`1804-1814`), which re-renders all 11 `ManagedChartCard`s, which each
   re-enter `ManagedChartRenderer` → `PlotlyChart` → `react-plotly` → `Plotly.react`.
6. React 19 flushes effects caused by a discrete input event before the browser paints, so the whole
   ~1–2 s of Plotly work is attributed to the click handler and the checkbox never paints until it ends.
7. When the options POST settles, `setOptionSnapshot` (`1252`) re-renders the same view again → the
   identical 11-plot re-plot happens a **second** time.

Step 7 is the piece the claims below do not state explicitly and it matters: the server latency is
*amplified* by the client defect into a second synchronous freeze.

Measurements consistent with this model: click 1.1–2.2 s + POST 0.7–2.0 s + second block 1.1–2.2 s
≈ the observed 3.6–5.7 s until `aria-checked` flips. **Testable prediction: exactly 22 `Plotly.react`
calls per checkbox click.** That single number distinguishes this model from any single-block model.

---

## 2. Verdicts per claim

### Claim 1 — CLIENT: any parent re-render re-plots all charts. **CONFIRMED** (mechanism), **partially refuted** (attribution).

- `react-plotly.js` compares **object identity only**:
  `prev.layout === layout && prev.data === data && prev.config === config` — `frontend/node_modules/react-plotly.js/dist/factory.cjs`
  (`figureChanged`). Any new object → `runPlotlyReact`. Confirmed.
- `ManagedChartCard` is **not** memoized (`ManagedChartCard.tsx:178`), and `ManagedDashboardLayout`
  takes an inline `renderChart` closure (`ManagedDashboardView.tsx:1804-1814`,
  `ManagedDashboardLayout.tsx:220-227`), so every parent render re-renders every card. Confirmed.
- **Correction to the stated evidence chain**: `figureFor` (`1706-1719`) does *not* return a fresh object
  in the `frame === null` branch — it returns the memoized `figureInput` (`1215`). The fresh object comes
  from `pairFramesFor`, which is called unconditionally on every render (`1697-1700`) and allocates a new
  `PairFrame` per paired section (`managedDashboardPairFrames.ts:192-195`). So the chain is
  `pairFramesFor → figureFor → v2`, not `figureFor` alone.

**How many independent identity leaks — six object leaks plus two structural enablers.** Any one of the
first three is sufficient to re-render every card; any one of 4–6 is sufficient to re-plot even a card
whose inputs are stable:

| # | Leak | Evidence | Scope |
|---|---|---|---|
| 1 | `resolveFigureCaptions` returns a **fresh object literal** every call → invalidates the `figureInput` memo on every render | `managedDashboardLayoutState.ts:51-55` → `ManagedDashboardView.tsx:1214-1215` | all charts |
| 2 | `pairFramesFor` re-derives geometry and allocates a new `PairFrame` per section per render → `figureFor` spreads a new object | `managedDashboardPairFrames.ts:153-198` → `ManagedDashboardView.tsx:1697-1719` | the 4 charts of `duration-and-ad-type` and `distribution-and-prime` (the only `orientation: 'h'` pairs in `charts.json`); the other 7 keep the stable `figureInput` branch |
| 3 | `exportCapture` is a **fresh object literal** on every render, not memoized | `ManagedDashboardView.tsx:1613-1629` | all charts — this is the universal leak: every card re-renders on every parent render |
| 4 | Renderer builds a new `layout` object on every render: `{ ...presentation.figure.layout, title: {...} }` | `ManagedChartRenderer.tsx:338` (`showTitle={false}` for every card, `ManagedChartCard.tsx:365`) | all charts, even with a stable `presentation` |
| 5 | `plotlyConfig(...)` returns a new object whenever `replacePngModeBarButton` is true (true for every drawable V2 card) | `ManagedChartRenderer.tsx:78-83, 290` | all drawable cards |
| 6 | Wrapper allocates `chartData`/`layout`/`config`/`style` on every render | `shared/components/PlotlyComponent.tsx:47-63` | all charts |
| 7 | (enabler) card + layout not memoized, inline `renderChart` | `ManagedChartCard.tsx:178`, `ManagedDashboardLayout.tsx:220-227` | all |
| 8 | (enabler) `presentation` memo is sound *only* while `v2` is stable — its deps are otherwise correct (`chart`, `result` are stable across renders) | `ManagedChartRenderer.tsx:277-287` | — |

**Would `React.memo` alone fix it?** No. Memo on `ManagedChartCard` is defeated by leaks 1–3 (fresh
`v2`/`exportCapture` every render), and even with those fixed, any *legitimate* card render still re-plots
because of 4–6. Conversely, a single deep-equality gate inside `PlotlyComponent` would fix the symptom
without touching the container — but it spends a structural comparison per plot per render and, more
importantly, it contradicts the convention the codebase documents ("a caller … keeps it in its own figure
input, which changes prop identity and so re-renders through `Plotly.react`", `PlotlyComponent.tsx:15-22`,
used by the zoom window, task 356). Stage 1's identity discipline is the direction that matches the
existing convention; the deep-compare variant is the cheaper-to-write but harder-to-defend alternative.

### Claim 2 — SERVER: every draft option-context change re-reads ALL option vocabularies + coverage. **CONFIRMED**, and it is worse than stated.

- `optionStoreControls` is built from **all** supported non-number controls (`922-924`) and
  `optionRequest(draft, optionStoreControls)` (`930-935`) re-asks for **all 7** Theiss controls on every
  draft edit (`filters.json`: category, period, rating, audience, dimension_mode, entity_ids, profile-year).
- `_query_in_snapshot` calls `_option_pages` **and** `_coverage` unconditionally (`dashboard_query_service.py:801-806`).
- `option_vocabularies` is one statement that resolves every row of the graph and unpivots it
  (`dashboard_query_repo.py:1478-1502`): `SELECT DISTINCT unnest(...)` over the base table. No index can
  serve it. Confirmed full scan: plan shows `Parallel Seq Scan on aggregated_data → Function Scan on unnest`.
- `observed_range` (`523-548`) is `min/max/count(distinct (dims->>'date')::date)` over the whole
  audience's rows; on an options-only read its result is returned in `coverage` and **the client never
  reads it** (`ManagedDashboardView.tsx:1250-1256` consumes `.options` only; chart `coverage` comes from
  `marketView.response.coverage`, `1526`, `1811`).

**Missed in the claims — a third full scan on the same path.** The `period` control is a
`date_interval` control, so it is excluded from the batched vocabulary statement (`2502-2503`) and served
by `_option_page` → `option_page(dim_key='date')` → `_observed_bounds`
(`dashboard_query_repo.py:1384-1391`, `1599-1611`). `_observed_bounds` calls `min/max` on the **typed**
date (`self._typed_date()` = `(dims->>'date')::date`). The existing expression index
`idx_aggregated_data_dashboard_graph_date` is on the **text** key, so the cast defeats it:

| Statement (same graph, same box) | Plan | Execution |
|---|---|---|
| `min/max(dims->>'date')` (text) | `Index Scan` (+ backward), `Buffers: 8` | **2.5 ms** |
| `min/max((dims->>'date')::date)` (**this is what the code runs**) | `Parallel Seq Scan`, `Buffers: 87 669` | **8 258 ms** |
| vocabulary `DISTINCT unnest(...)`, audience-filtered | `Parallel Seq Scan` + `HashAggregate` (+`unnest` 90 k×) | **4 911 ms** |
| `count(distinct (dims->>'date')::date)` full scope | `Parallel Seq Scan` + `external merge Disk: 19 MB ×3` | **22 737 ms** |

So one options-only POST executes **three independent full scans of the same 270 k rows**, and the
cheapest of the three (`2.5 ms`) is available but not used because of a redundant cast.

**Which statement dominates.** Formal answer: `count(distinct typed date)` — it is the only one that both
sorts/spills to disk and produces a value nobody consumes, so its marginal cost is 100 % waste. But the two
statements are **not** on the same critical path in the measured 0.72 s POST, and that is a contradiction
that must be resolved before Stage 3 is ordered: the reporter's own numbers (vocabulary 1.55 s + coverage
2.0 s) cannot both fit inside a 0.72 s POST. Plausible reconciliation: the options request carries the
**draft audience** (`optionRequest(draft, …)` → `audience` set), so every scan is bounded to one of three
audiences (89 964 of 269 892 rows) and uses the `(dashboard_id, graph_id, audience)` index path for the
bitmap side; my un-filtered reproductions overstate the cost. *Action before Stage 3: run
`EXPLAIN (ANALYZE, BUFFERS)` for all three statements **with the request's audience** on the same
connection and reconcile against the endpoint's `Server-Timing`/access-log duration.*

### Claim 3 — GATE: "Checking filters…"/Apply disabled come from `optionStoreCurrent`, not from any chart read. **CONFIRMED**, with one important addition.

- `applyAction.disabled = !optionStoreCurrent || !audienceSelected`, `pending = !optionStoreCurrent`
  (`ManagedDashboardView.tsx:1587-1590`); the caption is rendered from `apply.pending`
  (`ManagedDashboardFilters.tsx:252-256`, label at `125`).
- `optionStoreCurrent = optionSnapshot !== null && optionSnapshot.key === optionStoreId` (`1240-1241`),
  and the snapshot is written by an effect after the response (`1250-1256`). A new draft context is
  therefore **always** at least one commit of "pending", even on a warm cache. Confirmed: the gate is
  the option store, not a chart read.
- **Addition — the gate exists twice, and the model is the real one.** `controls.apply()`
  independently refuses unless `validityRef.current.draft` equals the current draft
  (`model/managedDashboardState.ts:1293-1312`), and `validityRef` is only written by `applyValidity`
  (`1375-1395`), which the host calls only while `optionStoreCurrent` (`1260-1268`). So **enabling the
  button alone changes nothing**: `apply()` would return `'pending_validity'` and surface a notice. Any
  Stage 4 that only touches `disabled` is a no-op — or, worse, a lie.
- **Can any path keep Apply enabled with a correct (non-optimistic) guarantee?** Yes, but only by
  supplying a *proven* validity record for the new draft, not by removing the gate:
  - a **deselect** only removes an exclusion → provably still valid;
  - a **select** of a value that the accepted page for that same control *offered*
    (`page.values`) is provably valid **iff** the edit cannot change that control's option context.
    For `entity_ids` this holds structurally: `row_conditions` (`dashboard_query_repo.py:368-432`) never
    reads `entity_scope.entity_ids` — entity ids participate only in `_group_kind_column` /
    `_group_value_column` (`434-485`) and in the option candidate's `exclude_values`
    (`dashboard_query_service.py:2624-2634`). So **a brand toggle cannot change any control's
    vocabulary**, and the accepted relation stays authoritative.
  - The same is **not** true for `category`: `entity_scope.category_ids` *is* a row predicate
    (`403-408`), so a category edit legitimately narrows the entity and year vocabularies.
  - The current accepted page's `validity.valid` does **not** contain the newly checked value — the
    server validates only the submitted selection (`_assemble_option_page`, `2670-2691`). The evidence for
    a locally proven toggle is the page's `values` list, not `validity`.

### Claim 4 — SERIALIZATION: `managedDashboardReadAdmission` serializes options behind any in-flight chart read. **CONFIRMED**.

- One lease per `(actorId, sessionRevision, dashboardId)`; there is exactly one `acquire` call site and no
  priority, no dedupe, no per-waiter deadline (`managedDashboardReadAdmission.ts:99-181`; module doc
  `1-46`; `managedDashboardApi.ts:414-442`). Option reads, market reads and structure reads share the
  lease, so an options POST dispatches only after the in-flight read (or both queued reads) settle.
- **Sequences where it actually bites** (this is the honest limit of the claim):
  - Edit during an Apply/refresh: `market` is dispatched first, then `structure` (enabled only when
    `audience` is present, `1148-1152`), each acquiring and releasing sequentially, so the options read
    queues **behind both** → add the remaining market time **plus** the whole structure time.
  - Rapid successive edits: each new draft context `stopOption()`s and re-registers; the aborted waiter is
    removed, but the *new* read still waits for whatever holds the lease. Two fast toggles can therefore
    cost one chart read + one option read each.
  - **Not** a factor when nothing else is in flight — the option POST then dispatches immediately after
    admission. The 2–12 s tail the reporter saw is the chart read in front, not contention.
- Consequence for the model: today's freeze is *not* mainly a queueing problem; serialization converts a
  ~1 s options read into a multi-second one only during an Apply. It is, however, the reason a
  "refresh only what changed" Stage 2 still needs to keep the option read *small* — a larger option
  request behind a chart read is the worst combination.

---

## 3. Missed causes / amplifiers (not in the claim list)

1. **Every option response re-plots all 11 charts** (`setOptionSnapshot`, `1250-1256` → full view render
   → leaks 1–6). This is the second long task in the reporter's 3.6–5.7 s and the reason the *visual*
   flip looks later than the click block.
2. **Retained-search amplification is unbounded and sequential.** `handleChange` sets `reissueFor`
   (`1413`); the pass at `1357-1389` re-issues **one page read per control that has search text**, awaited
   one after another, each through the same admission lease and each producing a fresh re-render/re-plot.
   With search text typed in two controls, one checkbox click becomes **one options POST + N page POSTs**
   (N = controls with text). Nothing in the UI says this is happening. This, not the 59-row menu, is the
   path that grows with interaction.
3. **`fetchOptions` bypasses the query cache policy**: `queryClient.fetchQuery({ staleTime: 0, retry: false })`
   (`1325-1326`) → a page re-issue is always a network read, never a cache hit.
4. **`_coverage`'s docstring is now wrong for the current client.** It says audience is `None` "only for an
   options-only request" (`dashboard_query_repo.py:526-530`), but the client sends the *draft audience*
   on options-only reads (`buildManagedV2OptionsRequest` → `normalizeManagedV2Context(binding, selections).audience`,
   `managedDashboardApi.ts:300-313`). Stale documentation of a live path — worth a `[DOC-UPDATE]` even
   after the logic is fixed.
5. **`_option_context_key` includes `entity_scope.entity_ids`, which `row_conditions` ignores**
   (`dashboard_query_service.py:2651-2667` vs `dashboard_query_repo.py:368-432`). The key's own docstring
   says it exists so two controls "share a statement only when every field `row_conditions` reads is
   equal" — the key is a strict superset of that, so it partitions finer than the predicate. No harm
   *within* one request; it is the reason the vocabulary cannot be reused *across* requests by a
   normalised key, which is exactly what Stage 2 wants. Fix the key definition (or normalise it at the
   call site) and the "context cannot have changed" test becomes provable rather than heuristic.
6. **Render-phase `setState` at `983-987`** (claim 5a). It is a legal React escape hatch but it costs one
   full extra render of the 11-card tree per context change and it hides an invariant ("the overlay cache
   belongs to one context") inside render control flow. Not the 2 s; a real architectural smell, and it
   will make Stage 1's memo work harder to reason about because the tree renders twice per edit.
   `retainedSelectionLabels` (`ManagedV2MultiSelect.tsx:299-301`) and the rendered-order effect
   (`328-333`) are effect-based and stable (they return `previous` when unchanged) — no measurable cost,
   but they *are* the reason `values` identity is stable enough to memoize the panel later.
7. **MUI 59-row menu (claim 5b)**: measured by inspection, not by profile — 59 × `MenuItem`+`Checkbox`+
   `ListItemText` is a few ms, and `options` identity for `entity_ids` *is* stable
   (`pages[id]` is the snapshot page object; only the dimension-mode page is rebuilt each render,
   `managedDashboardLayoutState.ts:121-129`). **Not a bottleneck**, but it defeats memoizing
   `ManagedV2MultiSelect` (`search` object literal `ManagedDashboardFilters.tsx:369-371`, inline
   `onChange` `368`, `onClear` `378`), so the panel re-renders even when nothing in it changed.
8. **TanStack behaviour (claim 5c) — no refetch on return to a seen context.** `MANAGED_V2_QUERY_POLICY`
   sets `refetchOnMount: false` etc. (`managedDashboardApi.ts:332-335`); `staleTime` is left at 0 but with
   `refetchOnMount: false` a cached key does not refetch on re-mount. So toggling a brand off and back on
   is a **cache hit** (no network) that still costs one `pending` commit because the snapshot is
   re-established in an effect (`1250-1256`). Two consequences: (a) repeat toggles are already fast on the
   server today, which will mask Stage 3 gains in casual testing; (b) the "Checking filters…" flash on a
   warm hit is pure gate design, not latency.
9. **`sessionStorage` (claim 5d) — refuted.** No write per edit: `writeManagedV2Selections` is called only
   from `apply`, `commitProfileYear`, and the prune branch of `applyValidity`
   (`managedDashboardState.ts:1309, 1340, 1392-1394`); `handleChange` never writes. Storage is read once
   at mount. Not a factor.
10. **`pairFramesFor` (claim 5e) — confirmed as an allocation *and* a per-render computation**, and it is
    also width-dependent: it reads `contentWidths` (`1699`), which is written by **every chart's
    `ResizeObserver`** (`ManagedChartRenderer.tsx:129-133` → `acceptContentWidth`, `877-881`). If any edit
    changes a card's width, 11 observers fire → 11 `setContentWidths` → up to 11 full re-renders. On the
    checkbox path nothing should change width, but the pending-caption/alert row (`1767`) changes page
    height and can add a scrollbar on a shorter viewport → width change → the loop. **Hypothesis, cheap to
    falsify: log `contentWidths` during one click; if it changes, this is a third amplifier.**
11. **`resolveV2DashboardPresentation` / `v2SelectionSummary` (claim 5f) — cheap but allocation-heavy, and
    they are the reason the filter panel cannot be memoized.** `resolveV2DashboardPresentation` builds a new
    `filters` array, a new `optionPages` record and a new `summary` string every render
    (`managedDashboardLayoutState.ts:101-132`), and `appliedSummary` is computed even when the updating
    Alert is not rendered (`1644-1650`, used at `1798-1801`). Sub-millisecond each; the cost is that
    `filterProps` (`1651-1655`) and `pages` (`1244-1248`) are new identities every render.
12. **Dev-only inflation.** `React.StrictMode` is on (`frontend/src/main.tsx:6`). The reported 2–3 s is a
    dev-server measurement; StrictMode does not double *update* effects, so the Plotly block is real, but
    every render-phase computation runs twice and the profiler adds overhead. **A production build must be
    measured before any acceptance number is written into a task.**

---

## 4. Ranked bottleneck list

| # | Bottleneck | Evidence | Measured / estimated share | Verdict |
|---|---|---|---|---|
| 1 | `Plotly.react` × 11 per commit, **≥2 commits per click** | factory.cjs `figureChanged`; leaks 1–6 | 1.1–2.2 s per commit; **~2.2–4.4 s of the click-to-flip path**; 100 % avoidable | dominant, client |
| 2 | Options-only POST: 3 full-table scans (vocabulary, typed min/max, coverage) | `dashboard_query_service.py:801-806`, `2566-2614`; `dashboard_query_repo.py:1443-1582`, `1599-1611`, `523-548` | 0.7–2.0 s typical; up to 3 scans that *can* sum to seconds; 2 of 3 scans are waste | dominant, server |
| 3 | Admission lease behind an in-flight chart read | `managedDashboardReadAdmission.ts:164-178`; `managedDashboardApi.ts:414-442` | + remaining market read **+ whole structure read**; worst case the observed 12 s | conditional, server-adjacent |
| 4 | Retained-search re-issue: 1 sequential page POST per searched control | `ManagedDashboardView.tsx:1357-1389, 1413` | 0 for the reported click (no search text), N × ~0.3–1 s once any term is typed | situational amplifier |
| 5 | Render-phase `setState` + non-memoized panel/card tree | `983-987`, `1804-1814`, `ManagedChartCard.tsx:178` | one extra full render pass + per-render recompute of `pairFramesFor`/`presentation` | enabler for #1 |
| 6 | MUI 59-row menu re-render | `ManagedV2MultiSelect.tsx:412-417` | est. 5–20 ms | negligible |

Structural share: **#1 and #2 are independent and both must be fixed.** Fixing #2 only leaves two 1–2 s
freezes (the click, and the arrival of the response). Fixing #1 only makes the checkbox instant while the
Apply row still says "Checking filters…" for 0.7–2 s.

---

## 5. Verdict on the proposed direction

### Stage 1 — render-identity discipline. **Sound and necessary. Yes, it makes the checkbox itself instant.**

- It targets the dominant term, and it restores the convention the codebase already documents
  (`PlotlyComponent.tsx:15-22`). No new abstraction is required — memoise, then pass stable identities.
- **Minimum viable set (all of it, or the memo silently does nothing):**
  memoise `resolveFigureCaptions`' result (or lift `captions` out of the render), memoise `pairFramesFor`
  on `(layout, results-signature, contentWidths)`, memoise `exportCapture`, wrap `ManagedChartCard` in
  `memo`, hoist `renderChart` into a `useCallback`, and stop re-allocating `layout`/`config` inside
  `ManagedChartRenderer` (`338`, `290`) and `PlotlyComponent` (`47-63`).
- **Effect expected: ~1.1–2.2 s of main-thread block → ~0 long tasks**, because the click's React work
  (panel + 11 cards + `pairFramesFor`) is tens of milliseconds.
- **What Stage 1 will *not* fix:** the Apply row (`disabled`/`pending` are the option snapshot,
  `1587-1590`), the warm-cache one-commit flash, and total time to a usable Apply.
  So the acceptance criterion "click response under 100 ms" is right for the *checkbox*, and misleading
  if read as "filter editing is instant".
- **Acceptance evidence to demand:** (a) a `Plotly.react` call count of 0 for an unchanged dashboard and
  exactly 0 for a draft edit; (b) zero long tasks > 50 ms in a production-build trace of one click;
  (c) identical pixels before/after (a memoized figure must not skip a *real* change — cover the palette,
  the resize path, and the weekly zoom window, which *relies* on identity change, task 356).

### Stage 2 — stop re-reading vocabularies whose context cannot have changed. **Right idea, but the plan as written is the riskiest step, and it is under-specified in exactly the place that matters.**

- The provable version is stronger than the plan states: **for `entity_ids` the entire option re-read is
  redundant**, not just "some vocabularies". `row_conditions` never reads `entity_ids`
  (`dashboard_query_repo.py:368-432`), so no control's vocabulary can change when a brand is checked. The
  minimal correct request for that edit is *one* vocabulary (the edited control, because its own
  `exclude_values`/`total_count` changed) and **no coverage, no date bounds**.
- **The trap:** making that decision on the client means re-implementing the server's context semantics
  client-side (`which selection fields feed which control's predicate`). Any drift dispatches a value the
  server would call invalid — precisely the failure the current design exists to prevent, and the rule is
  written down in `docs/07-frontend/architecture.md:517-518`.
- **What Stage 2 must guarantee to avoid dispatching an invalid selection** (all five, or it is optimistic):
  1. **The edit provably cannot change the control's option context.** Either (a) the server publishes the
     dependency set per control (a contract field such as `option_depends_on`), or (b) the client models it
     from the *one* allowlisted rule it can also verify server-side (`entity_ids` is not a row predicate).
     Option (b) with a single documented, tested rule is acceptable; a general client-side predicate model
     is not.
  2. **The new value is evidenced by the accepted relation.** It must appear in the accepted
     `OptionPage.values` for that control (or in `validity.valid`) — *not* merely in the draft.
 3. **A deselect is always admissible** (it only relaxes the relation).
  4. **A validity record is written for the new draft** (`validityRef`), otherwise `apply()` refuses with
     `'pending_validity'` (`managedDashboardState.ts:1296-1297`) and the button change is cosmetic. This
     is the concrete thing Stage 2 must add, and it must be a *typed, distinguishable* record
     ("proven by the accepted relation for an edit that cannot change the context") so the invariant stays
     auditable — not a silent reuse of the old snapshot.
  5. **The pages not re-read must remain labelled honestly.** `total_count`, `hasMore` and `offset` for the
     edited control go stale until the next read; the panel's own re-merge already covers values
     (`ManagedV2MultiSelect.tsx:117-156`), but the "Load more" bound is derived from the stale page
     (`ManagedDashboardView.tsx:1422-1425`). State that the first "Load more" re-reads with the new
     context (it does, `1301`) and accept the transient count.
- **Cheaper, lower-risk Stage 2-lite worth considering first:** keep authority fully server-side, but make
  the request *minimal and honest* for the edited control only (1 vocabulary, no coverage, no date bounds,
  no unchanged dims), keep the deliberate "pending validity" state, and rely on Stage 3 to make that one
  statement cheap. This buys most of the latency win with none of the duplicated-semantics risk. If the
  product needs "Apply never blocks", do it as Stage 4's explicit contract change instead of smuggling it
  into Stage 2.

### Stage 3 — backend. **Correct, and my measurements make two of its actions cheaper and one of them misordered.**

- **Drop coverage from options-only reads: provably free latency.** The client discards it
  (`1250-1256`), and the statement is the single most expensive one (`external merge Disk: 19 MB ×3`,
  my box 22.7 s cold / reporter 2.0 s warm). Condition it on `request.chart_ids` being non-empty; note the
  same guard must keep coverage on every chart read (`1526`, `1811`) and on the 10x capacity benchmark
  (task 365), which is why 365 must be told the guard exists.
- **Fix `_observed_bounds` before "expression indexes per dim key".** It is a one-line rewrite with a
  measured, index-served result: compare `min/max` on the **text** key and cast the two scalars, instead of
  casting the column (`dashboard_query_repo.py:1603-1611`). Measured: 8 258 ms → 2.5 ms on the same data.
  ISO-8601 text sorts identically to `date`, so the result is unchanged; a test must pin that.
- **Expression indexes / precomputed vocabulary:** real but second-order. The vocabulary scan is
  `DISTINCT unnest(...)` over a *filtered* row set; per-dim expression indexes help only if the planner can
  combine them, and a precomputed vocabulary table introduces a freshness contract the current design does
  not have. Do it only after the two removals above, with EXPLAIN evidence — and coordinate with 339
  (GIN disposition) rather than adding a fifth index to the same table unilaterally.
- **Coordination note for 365:** 365 owns chart-read capacity and explicitly excludes client render timing;
  the coverage/`_observed_bounds` changes live in the same two files 365 intends to edit
  (`dashboard_query_service.py`, `dashboard_query_repo.py`). Sequence matters: if 365 re-plans the scans
  while 17 changes them, two writers meet in one module. Either 17 lands first as a scoped latency fix
  (preferred, it is small) or 17's findings are handed to 365 as constraints.

### Stage 4 — product contract. **Legitimate, but it must be written as a contract change, not a UI change.**

- Today's rule is documented: a draft is promoted only when "the recorded option snapshot describes that
  exact draft" (`docs/07-frontend/architecture.md:517`). Redefining "when Apply must be blocked" therefore
  edits that sentence and the model, in one change, or the doc becomes a lie.
- The defensible contract: *Apply is blocked only when validity is unknown for a value that could be
  invalid.* Under that rule, an `entity_ids` toggle whose value came from the accepted page is never
  "unknown", and a `category` toggle is still "unknown" because it narrows other vocabularies.
- Do **not** ship Stage 4 without Stage 2's guarantee #4: an enabled Apply that returns
  `'pending_validity'` (`managedDashboardState.ts:1297`) is worse than a disabled one.

---

## 6. Recommendations

| # | Label | Recommendation | Why it matters | Effort | Priority |
|---|---|---|---|---|---|
| R1 | `[BEST-PRACTICE]` | Fix the six identity leaks and memoise the card/layout (Stage 1, full minimum set). Add a test that counts `Plotly.react` calls per draft edit (expect 0) and per chart-data change (expect 1). | Removes 1–2 s of main-thread block per commit and the second freeze on response arrival; restores the documented identity convention. | medium | **mandatory** (correctness of interaction) |
| R2 | `[BEST-PRACTICE]` | Do not compute `_coverage` when the request carries no `chart_ids` (options-only). | Removes the single most expensive statement (disk-spill sort) from a value nobody reads. | trivial | **mandatory** |
| R3 | `[BEST-PRACTICE]` | `_observed_bounds`: min/max the **text** key, cast the two scalars (keep the typed result). | 8 258 ms → 2.5 ms on the same rows because the existing expression index becomes usable. | trivial | **mandatory** |
| R4 | `[SPEC-DEVIATION]` | `_option_context_key` includes `entity_scope.entity_ids` although `row_conditions` ignores it; align the key with the predicate (or normalise at the call site) and fix the docstring that claims it already is. | Makes "this context cannot have changed" a provable statement instead of a client-side guess; prerequisite for any selective option refresh. | small | recommended |
| R5 | `[BEST-PRACTICE]` | Stage 2-lite first: send only the edited control's vocabulary on a draft edit; defer the client-side proof-carrying edit until the contract (R6) exists. | Most of the latency win with no duplicated server semantics. | medium | recommended |
| R6 | `[DOC-UPDATE]` | If Apply stays enabled for provably-valid edits, update `docs/07-frontend/architecture.md:517-518` in the same change and name the new validity record and its evidence. | The current doc is the safety argument for the whole options-first design; silently diverging from it is how this class of bug returns. | small | recommended |
| R7 | `[DOC-UPDATE]` | `observed_range` docstring ("audience is `None` only for an options-only request") is false for today's client, which sends the draft audience. | The stale sentence misled the latency analysis: it makes the expensive statement look inapplicable. | trivial | recommended |
| R8 | `[BEST-PRACTICE]` | Record the render-identity invariant where it is enforced (a short section in `docs/07-frontend/architecture.md` + the `ManagedChartRenderer` docstring): a dashboard-level re-render must not change any chart's figure input identity. | The invariant is currently implicit in one wrapper comment; every future prop added to a card can silently reintroduce the freeze. | trivial | recommended |
| R9 | `[BEST-PRACTICE]` | Replace the render-phase `setState` (`983-987`) with state derived from the context key (or a reducer keyed by context). | Removes an extra full render per edit and makes Stage 1's memo reasoning local. | small | recommended |
| R10 | `[BEST-PRACTICE]` | Bound and surface the retained-search re-issue (one read, not N sequential reads; show "refreshing N panels"). | With search text typed, one click currently means N+1 POSTs, each behind the same lease — an unbounded interaction cost the UI does not disclose. | small | recommended |
| R11 | `[BEST-PRACTICE]` | Before writing acceptance numbers: measure a production build, and record `Plotly.react` count + `contentWidths` mutations during one click. | StrictMode/dev overhead inflates every number and the width-loop hypothesis (5.10) is currently unverified. | trivial | recommended |

Non-recommendations (checked, deliberately left alone):
- `sessionStorage` per-edit writes — do not exist (see §3.9).
- MUI 59-row menu — not worth touching; it is not the bottleneck and the row order logic is load-bearing
  (task 363).
- Adding an index "per dim key" today — premature until R2/R3 are measured; 339 exists to decide index
  questions on this table.

---

## 7. Open questions / evidence gaps

1. **Reconcile the POST latency with the SQL.** The reporter's 1.55 s vocabulary + 2.0 s coverage cannot
   both be inside a 0.72 s POST. My audience-unfiltered reproduction is 5–23 s per statement on this box.
   Capture the real request (audience present, i.e. ~90 k rows) and time all three statements in one
   transaction before ordering Stage 3.
2. **Confirm the two-commit model** by counting `Plotly.react` invocations (expect 22 per click). If it is
   11, the second freeze has another cause.
3. **Confirm or kill the `contentWidths` feedback loop** (§3.10) — one `console.count` in
   `acceptContentWidth` during a click.
4. **Production-build numbers** for the click (see R11).
5. **Which of the two scopes is in flight** when the reporter sees the 12 s Apply gap — the admission
   claim (#4) predicts it is the structure read; `Server-Timing` on the two chart POSTs settles it.

---

## 8. Relationship to the existing note `.ai/research/367-managed-facet-filter-performance-patterns.md`

That note (untracked at the time of this audit) independently reaches the same target model for the Apply
gate — per-control option authority, a backend-published dependency declaration, an index-hostile
`observed_range`, and "no chart is memoised". This audit agrees with all of that and adds the numbers
(§2, §3) plus two items it does not carry: the **third** full scan (`_observed_bounds`, index-defeated by
the cast) and the fact that an options-only response's `coverage` is **discarded by the client**.

Two divergences worth stating, because acting on 367's framing alone would leave half the freeze in place:

- **367's headline — "the stall is not a rendering problem" — is not supported by the reporter's own CPU
  profile** (Plotly internals, ~1–2 s per commit, two commits per click). It is *both*: the rendering term
  is larger in the click-to-flip path and is 100 % avoidable; the authority term owns the Apply window.
  Fixing only authority turns a 3–5 s freeze into two ~1 s freezes.
- **"Needs no request-contract change" holds for the request body only.** The soundness of a selective
  read depends on *knowing* which controls a given control's vocabulary depends on. Derived on the client,
  that is duplicated server semantics (§5, Stage 2, guarantee #1); published by the server, it is a new
  contract field. One of the two must be chosen explicitly and documented — that is the decision this
  audit asks for, not an implementation detail.

