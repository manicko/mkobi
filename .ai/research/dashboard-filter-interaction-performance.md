# 367 - Instant facet toggles in the managed dashboard: target architecture

- Repository: `C:\py_dev\mkobi`
- Branch / revision: `feat/react` at **41cd01c4**, working tree clean
- Mode: **read-only research**. No source, test or contract file was modified. This note is the only artefact.
- Stack read from `frontend/package.json`: React 19.2, MUI 9.0, TanStack Query 5.100.9, Plotly 4.3.1

**Evidence labels used throughout**

| Label | Meaning |
| --- | --- |
| **[C]** | Read directly from this repository's source at 41cd01c4 (file and line cited). |
| **[T]** | Measured by the Tech Lead and relayed in the task brief. **Not re-measured in this round** — no database or server was started. |
| **[L]** | Library behaviour quoted from current documentation fetched in this round (TanStack Query, Algolia InstantSearch, Elasticsearch, MUI X). Source URL given. |
| **[I]** | Inference from the above. Confidence stated inline. |

---

## 0. Verdict in one paragraph

The observed 2–3 s is **two independent defects on the same click path**, and this note (which is about the second one) must not be read as denying the first:

1. **A rendering defect, and it owns the click-to-flip window.** Every parent render re-plots all ~11 charts. `ManagedChartCard` and `ManagedDashboardLayout` are not memoised, and the figure input is *not* stable across renders — `figureInput`'s memo depends on `resolveFigureCaptions(...)`, which returns a **fresh object literal every call** (`ui/managed/managedDashboardLayoutState.ts:51-55` → `ManagedDashboardView.tsx:1214-1215`), and `exportCapture` is a fresh literal on every render (1613-1629). So the checkbox does not paint until ~11 `Plotly.react` calls finish. **[C]** The measured profile, the six identity leaks and the fix set are in the sibling audit (`.ai/audit/17-filter-interaction-latency.md` §1, §3, R1); this note adds nothing to them except that they are a **prerequisite** for "instant", not an alternative to the work below.
2. **An authority-granularity defect, and it owns the Apply window.** One options-only read carries *every* supported control's vocabulary, is keyed by the **whole draft context** (`managedDashboardContextSignature` over every slot), and a single accepted snapshot is the only validity authority the Apply gate accepts (`optionStoreKey === optionSnapshot.key`). Because the key covers every slot, a toggle in *any* control re-keys the store, invalidates the entire snapshot, and re-runs *every* vocabulary statement — including for slots the backend provably ignores (profile year, measure, threshold, display brands, and, verified below, the entity selection, which is not a row predicate at all). No amount of memoisation removes that.

The second defect's least-machinery fix is to **make option authority per-control and scope the read to the controls whose own row context actually changed**, driven by a declaration the backend publishes rather than one the frontend re-derives. That is compatible with every stated product contract and needs **no request-body change** (the request already accepts a subset of `options`); it does need one additive contract field if the declaration is published (§4.4 explains why that is the honest choice and what the zero-field alternative must prove). Three cheaper wins ride alongside: `observed_range` **and** `_observed_bounds` are index-hostile by construction (both cast the date key to `date`, which the table's own comment says is not indexable), which puts *two* avoidable full scans on the toggle path and one on every Apply; and nothing isolates the heavy widgets.

---

## 1. Verified current state: what one checkbox toggle actually does

This section exists because the target model is only defensible if the present mechanics are exact. Everything here is **[C]**.

### 1.1 The option store is keyed by the whole draft

`ui/managed/ManagedDashboardView.tsx`:

- `optionStoreControls` is **every** supported non-`number` control (lines 922-924).
- `optionRequest(draft, controls)` (930-931) builds an options-only body from the **whole draft**; `optionStoreRequest` (934) is that body for all controls.
- `optionStoreKey = managedV2OptionPageQueryKey(...)` (935), and `managedV2Key` includes `managedDashboardContextSignature(request)` (api/managedDashboardApi.ts 356-359), which serialises **every** slot: measure, audience, date interval, profile year, dimension mode, category ids, entity ids (175-203).
- Consequence: any draft slot that normalises differently produces a new key. There is no projection and no per-control key.

### 1.2 The gate is one snapshot identity

- `optionStoreCurrent = optionSnapshot !== null && optionSnapshot.key === optionStoreId` (1241).
- `applyAction.disabled = !optionStoreCurrent || !audienceSelected`, `applyAction.pending = !optionStoreCurrent` (1587-1591).
- `ManagedDashboardFilters.tsx` renders `MANAGED_APPLY_PENDING_LABEL = 'Checking filters…'` (125) when `apply.pending` (252-256), and disables the Apply button (246).
- Therefore: **every** draft edit ⇒ new key ⇒ `optionStoreCurrent === false` ⇒ "Checking filters…" until the *whole* store re-answers.

### 1.3 A per-control incremental read already exists — and is forbidden from carrying authority

`fetchOptions(controlId, offset, search)` (1292-1341) issues a **one-control** options-only request, merges the answer into an overlay cache, and is used for search, paging and retry. It is exactly the "scoped incremental read" shape a faceted UI needs. But:

- `applyValidity` is called with `Object.values(optionSnapshot.pages)` (1262) — **only** the whole-store snapshot. Overlay pages are display-only by construction.
- The same is true of the options-first restore (1273-1290).

So the missing capability is not "fetch one facet"; it is "let a one-facet answer *become* authority for that facet".

### 1.4 The state model is already per-control tolerant

`model/managedDashboardState.ts`, V2 branch of `revalidateSelections` (598-622): for each of `CATEGORY`, `ENTITY_IDS`, `PROFILE_YEAR` it looks the page up by control id and `continue`s when absent. `audienceSelectionValidity` (1156-1170) returns `null` (= "pending", never a rejection) when the audience page is missing. `invalidSelectionValues` (1194-1208) scans only the pages it is given.

So `apply()`, `settleRestore()` and `applyValidity()` all tolerate a **partial** page set today. The whole-store coupling lives almost entirely in the **view's single-key gate**, not in the model. That is a strong argument for the target design's cost.

### 1.5 The read path is serialised per (actor, session, dashboard)

`managedDashboardReadAdmission.ts` (1-47) is a per-scope mutex; `requestManagedV2Query` acquires it for the entire HTTP call (managedDashboardApi.ts 414-441). Charts, option store and paging therefore queue behind one another. **[C]**

One nuance worth recording because it bounds the worst case: TanStack Query's general rule is that "queries that unmount or become unused before their promises are resolved are _not_ cancelled", **but** the source refines it — when the **last** observer unsubscribes *and* the abort signal was consumed, `removeObserver` calls `retryer.cancel({ revert: true })`, which aborts the request **[L]** (docs framework guide "Query Cancellation > Default behavior"; query-core `query.ts` `removeObserver`). `execute()` consumes the signal (`AbortSignal.any([signal, ...])`, 1107). **If** — and this is the one unverified link, **[I, medium-high]** — switching a `useQuery`'s `queryKey` detaches that observer from the old `Query` instance (last-observer case), a toggle burst does not build an N-deep queue of *live* reads: each superseded read is aborted and its admission lease released by `finally`. The residual cost is per-toggle work the **server** may keep executing after the client aborts (R10).

### 1.6 The backend ignores most of what re-keys the store

`services/dashboard_query_service.py`:

| Slot | Where it reaches option SQL | Verdict |
| --- | --- | --- |
| `audience` | `row_conditions` → audience predicate (repo 399-400) | real predicate |
| `entity_scope.category_ids` | `row_conditions` (repo 403-408) | real predicate |
| `date_interval` | `row_conditions` (repo 416-423) | real predicate |
| `category` (V1 legacy) | `row_conditions` (repo 401-402) | real predicate |
| `advertisers` (V1) | `row_conditions` (repo 409-412) | real predicate |
| `profile_year` | **always dropped** from every option context (`_option_context` 2780) | inert |
| `display_brands` | **always cleared** (`_option_context` 2781) | inert |
| `measure` | `_base_scope` pins `measure=definition.metrics.default` (1188); the measure slot is never read | inert |
| `active_week_threshold` | absent from `RowScope` entirely | inert |
| `entity_scope.entity_ids` | **not read by `row_conditions` at all** — it only shapes `group_kind`/`group_value` (repo 434-476), which the option statement never uses | inert for options |
| `entity_scope.dimension_mode` | not a predicate; it only selects the entity control's *value expression* (`_option_dim_key` 2727-2728) | affects one control only |

### 1.7 One verified defect in the grouping key

`_option_context_key` (2637-2667) claims to be "the exact row-predicate identity of one option context — two controls may share a statement only when every field `row_conditions` reads is equal", but it includes `entity_scope.entity_ids` and `entity_scope.dimension_mode`, **neither of which `row_conditions` reads**.

For the shipped `theiss` package (`dashboard_packages/theiss/filters.json`: category, period, rating, audience, dimension_mode, entity_ids, profile-year) the practical effect is:

- Today: 4 vocabulary groups (category / audience / entity_ids / profile-year) + 1 `_observed_bounds` statement for `period` = **5 statements** per options-only read.
- With a predicate-accurate key: `entity_ids`' own context equals the base context (its own field is not a predicate) and `profile-year`'s context equals the base context too ⇒ they **merge**. Groups become **3** + 1 bounds = **4 statements**.

This is a small, local, test-covered win — and it is a **precondition for the client model**: a dependency declaration mirrored from the current key would wrongly claim that a brand toggle invalidates the audience vocabulary.

### 1.8 Coverage is computed for a response nobody reads

- `_coverage` is called unconditionally for every request (804-806), including `chart_ids: []`.
- It is **audience-bounded in practice**: `buildManagedV2OptionsRequest` → `buildManagedV2Request` → `normalizeManagedV2Context(binding, selections).audience` (managedDashboardApi.ts 300-313), so an options-only body carries the *draft* audience once one is chosen. Only the pre-audience discovery read is unscoped. `observed_range`'s docstring ("`audience` is `None` only for an options-only request", repo:526-530) is **stale** for today's client and should be corrected independently of any behaviour change — it made the expensive statement look inapplicable. (Independently found in `.ai/audit/17-filter-interaction-latency.md` §3.4.)
- `observed_range` (repo 523-548) computes `min/max/count(distinct cast(dims->>'date' as date))`. The typed cast is documented in-repo as not indexable (`db/models/aggregated_data.py` 70-71: "the typed cast `(dims ->> 'date')::date` is STABLE and therefore not indexable"), while `idx_aggregated_data_dashboard_graph_date` is exactly `(dashboard_id, graph_id, (dims ->> 'date'))` (72-77).
- **No frontend consumer**: the V2 panel's slider domain comes from `observedRangeFrom(marketView?.response)` (ManagedDashboardView.tsx 1654), the result object's `coverage` comes from `marketView`/`structureView` (1524-1531), and the V1 path uses `controlMetadata` (254-255). The option store's `coverage` is dropped on the floor.
- **No test asserts it**: the only `observed_date_count > 0` assertion is on a full chart read (`tests/dashboard_packages/test_theiss_grain_parity.py:717`).

So options-only coverage is pure cost (≈2.0 s **[T]**), and it is cost paid *twice* on Apply because both the market and the structure chart read compute it.

### 1.9 A third full scan on the same path that I initially missed

The `period` control is the one `date_interval` control, so `_option_pages` excludes it from the batched vocabulary statement (`dim_key == "date"`, 2502-2503) and serves it through `_option_page` → `repo.option_page(dim_key="date")` → `_observed_bounds` (repo 1384-1391, 1599-1611). `_observed_bounds` takes `min/max` of **`self._typed_date()`** — the cast again — so the same expression index is defeated a second time. It is issued on **every** full-store read, because `period` is one of the controls in `optionStoreControls`.

Confirmed by the sibling audit with plans and timings (`EXPLAIN (ANALYZE, BUFFERS)`, same graph/box): text `min/max` = `Index Scan`, 2.5 ms; typed `min/max` = `Parallel Seq Scan`, 8 258 ms; vocabulary `DISTINCT unnest(...)` = 4 911 ms; `count(distinct typed date)` = 22 737 ms cold **[C, from `.ai/audit/17-filter-interaction-latency.md` §2]**. The first is available and unused.

### 1.10 Nothing isolates the heavy widgets

- `ManagedDashboardLayout` renders `renderChart(chart)` per card (220-228); `ManagedChartCard` and `ManagedDashboardLayout` are plain functions — **no `React.memo` anywhere in the layout/card path**.
- `figureInput` (`useMemo`, 1215) is memoised over **unstable** dependencies: `resolveFigureCaptions` returns a new object literal per call (managedDashboardLayoutState.ts 51-55). A memo whose dependency changes every render is not a memo, so `v2` (and therefore `ManagedChartRenderer`'s `input` → `presentation` → figure objects, 277-287) is new on every render.
- `pairFramesFor` is called unconditionally per render (1697) and returns a fresh `Map`; `figureFor` (1706-1719) spreads a fresh object for the four paired charts (the `frame === null` branch does return the memoised `figureInput` — but that memo is itself defeated, see above).
- `exportCapture` is a fresh literal per render (1613-1629), which alone defeats `React.memo` on `ManagedChartCard`.

**[I, high confidence]** ~11 figure re-compilations and ~11 `Plotly.react` diffs per edit, on top of the network, and a **second** identical pass when the options response lands (`setOptionSnapshot`, 1250-1256). This does not cause "Checking filters…", but it makes "instant" unattainable even after the network fix. Two further amplifiers on the same path, both **[C]**: the retained-search re-issue pass (1357-1389) issues **one awaited page read per control with search text** — each through the same admission lease and each triggering a full re-render — so a click can cost `1 + N` POSTs; and `optionCache` is re-keyed by a **render-phase `setState`** (983-987), which buys one extra full render per context change.

---

## 2. Q1 — How modern faceted UIs make toggles instant

Seven concrete patterns, each with a verified statement of the library behaviour. The decisive observation for us is that **no major faceted UI recomputes all facets synchronously on a checkbox toggle**, and none lets a page be a validity authority.

**P1. Optimistic local state, server reconcile.** The checkbox writes local state immediately; the authoritative list arrives later and may reorder or drop. Algolia's `refine` mutates helper state and the next search is a consequence, not a precondition **[L]** (instantsearch helper `state.isDisjunctiveFacetRefined` is read from helper state at response-normalisation time, not from the response). MUI X DataGrid separates the *filter model* (client-owned) from the *rows* (server-owned) via `filterMode="server"` + `onFilterModelChange` + `loading` **[L]** (`v5.mui.com/x/react-data-grid/filtering`).
*Mapping to us: `draft` already is this state, and the checkboxes already render from `draft` (ManagedV2MultiSelect is a controlled `multiple` Select over `values`). Nothing to add.*

**P2. Deferred / debounced revalidation.** InstantSearch treats a search as "stalled" after `stalledSearchDelay`, **default 200 ms** **[L]** (`algolia.com/doc/api-reference/widgets/instantsearch/js`), and its showcase uses a 400 ms `queryHook` debounce **[L]** (instantsearch reference widget example). Debounce governs *when to ask*, never *what is displayed*.
*Mapping: applicable, and only useful once a single ask is cheap (P3/P4). Must be "last state wins".*

**P3. Per-facet incremental queries with disjunctive faceting.** A facet's own values are computed by a request that **excludes that facet's own refinement**; Algolia issues an explicit second request per disjunctive facet and merges the answers **[L]** ("Disjunctive faceting", algoliasearch-helper concepts). Elasticsearch states the same semantics in one request: `post_filter` "is applied after the aggregations are calculated", so "a post filter has no impact on the aggregation results", whereas a query `filter` applies before **[L]** (`elastic.co/guide/en/elasticsearch/reference/8.19/search-request-post-filter.html`).
*Mapping: this is **exactly** `_option_context` dropping the control's own field (2758-2783) plus `option_vocabularies`' per-control `exclude_values`. Our backend is already the disjunctive-facet implementation; the frontend just never asks for a single facet.*

**P4. Facet dependency graph.** Which facet's counts depend on which other facet's selection is a declared property of the schema, not an emergent one. In Algolia it is the `facets`/`disjunctiveFacets` declaration; in ES it is which clause is a `filter` (pre-agg) versus `post_filter`. The point of declaring it is that the client can then compute "what must I re-ask?" without understanding the query engine.
*Mapping: we have no declaration today, so the client's only safe assumption is "everything" — which is what the code does.*

**P5. Precomputed / materialised vocabularies.** Algolia keeps facet counts in the index; ES keeps `doc_values` and can `eager_global_ordinals` them. The trade is an index-time cost and a sync obligation for an O(1) read.
*Mapping: not available to us without a new projection table and a generation-fenced write path (see §7, R7). Worth naming as the second-phase lever, not the first.*

**P6. Request coalescing and cancellation.** TanStack Query deduplicates simultaneous fetches **per query key** (one shared `Query` per `queryHash`, `QueryCache.build` get-or-create, `Query.fetch` returns the existing `#fetchPromise`) **[L]** (`packages/query-core/src/queryCache.ts`, `query.ts`), and `queryClient.cancelQueries({queryKey})` cancels with the same signal semantics **[L]** (docs "Manual cancellation"). Superseded observers abort on last-unsubscribe when the signal was consumed **[L]**.
*Mapping: already present — key-based dedupe, `cancelQueries` in `stopOption`/`fence`, and the last-observer abort described in §1.5. What is missing is a **coalescing window** so a three-check burst is one read.*

**P7. Render isolation of heavy widgets.** The standard remedies are `React.memo` at the widget boundary, stable prop identities for the expensive inputs, and deferred rendering of the expensive subtree. MUI X's own grid explicitly separates the cheap interactive model from the expensive data (`loading` prop, `rowsLoadingMode="server"`, `onFetchRows`) **[L]**.
*Mapping: **absent** in our tree (§1.10). The figure input is memoised over a dependency that changes every render, `pairFramesFor` allocates per render, and no card is memoised.*

**Also worth naming: `placeholderData`.** TanStack's `keepPreviousData` keeps the previous key's data visible while a new key fetches, plus an `isPlaceholderData` flag **[L]** (docs "Paginated / Lagged Queries > Better Paginated Queries with `placeholderData`"). We hand-rolled this (`optionSnapshot` retention + `overlays`). It is correct but the hand-rolled version cannot express *per-facet* retention, which is the thing we need.

---

## 3. Q2 — Which patterns fit our existing seams

| Pattern | Seam it lands on | New machinery | Verdict |
| --- | --- | --- | --- |
| P1 optimistic local state | `draft` in `useManagedV2DashboardControls`; controlled `Select multiple` in `ManagedV2MultiSelect` | none | **Already done.** Do not touch. |
| P3 per-facet incremental read | `POST .../package-query` with `chart_ids: []` and a **subset** of `options` (models/dashboard_query.py 172, 185-187); `fetchOptions` (1292) already does it for one control; server returns pages in request order and `requestManagedV2Query` matches them positionally (431-435) | frontend authority slot only | **Best fit.** No request-contract change, no response-shape change. |
| P4 dependency graph | derived from `binding.snapshot.filters` (binding/field/parameter) + capability, i.e. the same fields `resolveRequestSlot` already consumes (managedDashboardState.ts 128-170) | one declaration + one projection function | **Needed**, and it must be backend-owned (§4.4). |
| P6 coalescing / cancellation | `optionStoreQuery` key change; `stopOption`; admission mutex | one timer + "final state wins" | **Cheap and necessary** for bursts. |
| P2 debounce only | same | none | **Insufficient alone** — the gate still waits for a 1.5–2 s read. |
| P7 render isolation | `ManagedChartCard` / `ManagedDashboardLayout` / `figureFor` | `React.memo` + stable `v2` identity | **Cheap, independent, needed for "instant".** |
| P5 materialised vocabularies | new table + worker hook + generation fencing | large | **Defer** (§7, R7). |
| keepPreviousData | replaces the hand-rolled `optionSnapshot` retention | small, but only after per-control keys exist | Optional refactor. |

**What must not move, and does not need to move:**

- *Generation fencing* — the option key already carries `managedGenerationSignature(authority.generation)` (managedDashboardApi.ts 357-358) and `admitManagedGeneration(response.generation)` refuses late completions (ManagedDashboardView.tsx 1117). Per-control keys inherit both unchanged.
- *Applied is the only chart input* — `chartRequest` is built from `applied` (926-928) and charts carry `options: []`. Untouched.
- *Complete-relation validity* — every page's `validity` is produced by `_assemble_option_page` (2669-2691) from the complete set, never from the page. Untouched.
- *Request/response identity checks* — `data.options.length === request.options.length` plus positional `control_id/offset/limit` (431-435) already tolerate a strict subset.

---

## 4. Q3 — A declarative "which edit invalidates which vocabulary" model

### 4.1 The single table

Define the **option context slots** — the request fields that can appear in a control's own option *row predicate*:

```text
PREDICATE_SLOTS = { audience, category_ids, advertisers, date_interval }
```

(`category` is the V1 spelling of `category_ids`; keep it if V1 stays in scope.)

Then, per control, the declaration is a **set**, computed once:

```text
context_slots(control) = PREDICATE_SLOTS
                       - own_slot(control)          # the slot its binding/field/parameter names
                       - ALWAYS_DROPPED            # { profile_year, display_brands }
```

`own_slot` is already implemented twice and consistently: frontend `resolveRequestSlot` (128-170), backend `_own_selections` (2735-2756) + `_option_context` (2758-2783).

**The client rule then collapses to one membership test:**

```text
affected(editedSlot) = [c for c in declaredControls if editedSlot in c.context_slots]
```

with no `- own_slot` term, because `context_slots` already excludes it.

### 4.2 The derivation, applied to the shipped theiss package

`own_slot` per control (`filters.json`): category→category_ids, audience→audience, period→date_interval, entity_ids→entity_ids, profile-year→profile_year, rating→measure, dimension_mode→dimension_mode.

| Control | `context_slots` | Depends on |
| --- | --- | --- |
| category (multiselect) | {audience, date_interval} | audience, period |
| audience (select) | {category_ids, date_interval} | category, period |
| entity_ids (multiselect) | {audience, category_ids, date_interval} | audience, category, period |
| profile-year (segmented) | {audience, category_ids, date_interval} | audience, category, period |
| period (date_interval) | {audience, category_ids} | audience, category |
| rating (measure) | {} | nothing (static vocabulary, `_data_vocabulary_key` → `None`) |
| dimension_mode (select) | {} | nothing (static enum), *but* it is the `dim_key` source for entity_ids |

Cross-check against `_option_context`/`row_conditions`, case by case **[C]**:

- `rating` and `dimension_mode` are static (`_data_vocabulary_key` 2704-2706 returns `None`), so they run no SQL at all.
- `period`'s own context drops the date (2778-2779), so its candidate bounds do not move when the user picks a range — and, because `_observed_bounds` (1599-1611) returns only `[min, max]` and `option_page` treats that as the **complete** set (1384-1391), the *validity* of a period edit is decidable from the accepted page with **no new read**. (Flagged in §8 as needing backend confirmation before anyone relies on it.)
- A `dimension_mode` edit changes only the entity control's value expression (2727-2728) and resets `entity_ids` in the same transition (managedDashboardState.ts 435-441) — so it invalidates **exactly one** control.
- `profile-year`, `rating`, `active_week_threshold`, and (verified) `entity_ids` invalidate **no other** control.

**[I, high confidence]** After the key fix in §1.7 the declaration is not just a client hint; it is a *provable* statement about which SQL statements a slot edit can change, because `row_conditions` is the only place a slot becomes SQL.

### 4.3 The invalidation matrix this yields for theiss

| Edited control | Controls that must be re-read | Reads today | Reads in target |
| --- | --- | --- | --- |
| profile-year | profile-year | 5 stmts | **1** |
| rating (measure) | rating (static, no SQL) | 5 stmts | **0** |
| entity_ids | entity_ids | 5 stmts | **1** |
| dimension_mode | entity_ids (values change) | 5 stmts | **1** |
| period | period | 5 stmts | **0–1** (see §4.2) |
| category | category, audience, entity_ids, profile-year | 5 stmts | **4** |
| audience | audience, category, entity_ids, profile-year | 5 stmts | **4** |

The asymmetry is inherent, not a bug: "drop my own field" is the only asymmetry in a disjunctive facet model **[L, Algolia/ES]**. A category or audience toggle genuinely changes what the *other* facets can contain, so those four statements are earned. What is **not** earned is paying them synchronously on the way to the Apply gate — see §5.4.

### 4.4 Where the declaration should live

**Recommendation: the backend publishes it, once, in the response `context.controls`.**

Shape (additive, one property):

```python
class OptionContextSlot(StrEnum):
    AUDIENCE = "audience"
    CATEGORY_IDS = "category_ids"
    ADVERTISERS = "advertisers"
    DATE_INTERVAL = "date_interval"

class OptionControl(QueryContract):        # models/dashboard_query.py:669-680
    ...
    context_slots: list[OptionContextSlot] = Field(default_factory=list)
```

populated in `_context` (1139-1179) by **the same function that builds `_option_context`**, so drift is structurally impossible. It arrives on the very first options-only response (including the initial full store), needs no frozen-snapshot change, changes no fingerprint and no reset epoch.

Why not the alternatives:

- **Frontend derivation from `binding.snapshot.filters`** — cheapest (a ~20-line pure function next to `resolveRequestSlot`, zero schema churn), but it re-implements SQL semantics in TypeScript. This round found a case that reasoning alone gets wrong (`entity_ids` looks like a filter but is not a row predicate — §1.6), which is precisely the class of error a duplicate implementation makes. Acceptable **only** with an oracle: a parity test that reads the backend-derived table from `.ai/context/openapi.json`, exactly the pattern already used by `frontend/src/features/dashboards/__tests__/managedDashboardContractProjection.test.ts` (reads the committed document as an independent oracle, lines 42-60). If the schema route is rejected, take this route *with* that test.
- **Frozen snapshot field (`binding.snapshot.filters[].context_slots`)** — semantically the nicest (versioned with the definition fingerprint, available before any request), but it mutates the package definition model (`dashboard_packages/models.py`), which drives activation and fingerprinting, and would force republication of every activated dashboard. Rejected on churn.
- **Client-side inference from observed pressure** — rejected outright: a facet graph must be a declaration, not a heuristic.

**Fail-safe rule either way:** when the declaration is absent or unknown, the client must fall back to "affected = all controls" (full store). The failure mode is then slow-but-correct, never stale-authority.

---

## 5. Q4 — The incremental validity/options read

### 5.1 Request shape: none. It already exists.

```jsonc
POST /dashboards/{id}/package-query
{
  "chart_ids": [],                       // options-only, already legal (models:164-167, 210-212)
  "measure": "...", "audience": "...",   // the draft context, as today
  "date_interval": {...}, "entity_scope": {...},
  "options": [ {"control_id": "entity_ids", "offset": 0, "limit": 200} ],   // the subset
  "expected_generation": {...}
}
```

Response: `charts: []`, `options: [that one page]`, and — the only open question — `coverage`. `requestManagedV2Query`'s identity check (431-435) accepts a strict subset positionally, and the query key already includes the option list in its `shape` (351-355), so a scoped read cannot collide with the full store **[C]**.

### 5.2 What the client must keep, per control

Replace the single `{key, pages}` snapshot with one entry per control:

```text
entry[controlId] = {
  authorityKey,   // projection of the request onto context_slots(control)
                  //   + that control's own selected values
                  //   + search + page window
                  //   + generation id + authority (actor, session)
  page            // the accepted page (or the retained one)
}
```

- `optionStoreCurrent` becomes `every entry fresh` **or**, for the gate, the narrower rule in §5.5.
- `applyValidity` is fed `Object.values(entries).map(e => e.page)` — a partial set the model already tolerates (§1.4) — and its `accepts(selections)` predicate becomes per-entry: an entry is admissible iff its `authorityKey` equals the key the current draft would produce for that control.

This is where the profession's `keepPreviousData` semantics fit naturally: a *stale* entry stays on screen (labels, counts, paging) while its replacement loads, but it stops being an authority — which is exactly what `optionSnapshot` does today, only with one entry instead of one global flag.

### 5.3 Server changes

| # | Change | Why | Risk |
| --- | --- | --- | --- |
| S1 | **`_option_context_key`: key on the predicate only** — drop `entity_scope.entity_ids` and `entity_scope.dimension_mode` (2637-2667) | The key's own docstring says predicate identity; two currently-separate groups render identical SQL. Merges entity_ids + profile-year into one statement (5 → 4 per full store) and makes the published declaration truthful. | Low. Statement count changes; the doc sentence "a control whose own field is cleared has a different context and therefore its own statement" (docs/02-dashboards/dashboards-managed-query-api.md:346-351) must be amended. |
| S2 | **Scope by `request.options`** — already the behaviour (`_option_pages` iterates only requested controls, 2484-2495). No change; verify a one-control request returns one page in order. | Enables §5.1. | None. |
| S3a | **Cheapen `observed_range`** — use the text key `dims->>'date'` for min/max (index-supported; ISO text ordering is chronological, per the repo's own comment at repo:332-346), and compute the distinct count as `count(*)` over `SELECT DISTINCT dims->>'date'` restricted to `(dashboard_id, graph_id, audience)`, reparsing to `date` in Python | Removes the most expensive statement from **every** chart read too (Apply, and the capacity benchmark owned by task 365 — that task must be told the guard exists). The current `cast(... as date)` cannot use `idx_aggregated_data_dashboard_graph_date` by the table's own documentation. | Medium: the `DISTINCT`/index-only plan must be proven with `EXPLAIN (ANALYZE, BUFFERS)` before merging **[I, medium-high]**. Malformed-date behaviour changes: today the cast *raises* (repo:250-257), the text form would only fail in Python on parse. Must be handled explicitly, not silently. |
| S3b | **Cheapen `_observed_bounds`** the same way (repo 1603-1611): `min/max` the text key, cast the two scalars | Measured 8 258 ms → 2.5 ms on the same rows because the existing expression index becomes usable **[C, audit 17 §2]**. It is a third full scan on the *toggle* path, reached through the `period` control (§1.9). | Low: a one-line rewrite with a measured result; a test must pin that ISO text `min/max` equals the typed `min/max`. |
| S4 | **Gate coverage on `charts_requested`** (`chart_ids is None or bool(chart_ids)`) and make the omission explicit — see §5.6 | Removes the aggregate from the toggle path unconditionally, independent of S3a. | Low, but it is a contract edit (one enum member). |
| S5 | *(optional)* **Pick the graph by dimension coverage, not by layout order** (`common_graph_id = graphs[sections[0].chart_ids[0]]`, 2480, 2795) | A coarser stored graph carrying the same dimension keys would scan fewer rows. | **Off-target for this task**; listed only so that nobody "fixes" the vocabulary cost by quietly changing which graph is read. |

`_option_pages` itself needs **no change** to support the incremental read: it already takes the control list from the request, already clears each control's own predicate, already excludes own selections from candidates, and already returns complete-relation validity.

### 5.4 What the four-statement cases still cost, and why that is acceptable

A category or audience toggle genuinely invalidates four vocabularies (§4.3). Two mitigations make that bearable without weakening anything:

1. **One read per burst, not per click.** A coalescing window (P2/P6) turns "check Cat1, Cat2, Cat3" into a single four-statement read. The final draft state must always be the one issued (a dropped trailing run is a correctness bug, not an optimisation).
2. **Background refresh that never blocks Apply** — §5.5.

### 5.5 The gate: the part that must change, and the part that must not

Today the gate is `optionStoreCurrent`, i.e. "the *whole* store answered for this exact draft". The product contract in the brief is narrower and is worth quoting against itself: *"a selection reported invalid by the complete relation must never be dispatched; a page is never a validity authority."* The model's own documentation agrees — `invalidSelectionValues`' docstring (managedDashboardState.ts 1187-1193) says the caller "must first prove this is empty", and `audienceSelectionValidity` returns `null` — not `false` — for "not yet checked".

So the contract-preserving gate is a **two-tier** rule:

- **Tier A (blocking).** Block Apply iff any of:
  - a required audience is missing, or its validity under the *current* context is not `true` (keep this strict — an unauthoritative audience is what produces a plausible-but-wrong chart set);
  - `invalidSelectionValues(...) > 0` over the **fresh** pages only (a known-invalid value must never be dispatched);
  - any control **with a non-empty selection** whose `context_slots` contain the edited slot lacks a page whose `authorityKey` matches the current draft (this is the case the code's own `revalidateSelections` comment calls out: "Entity and year validity must be refreshed after the category changes", 618-619).
- **Tier B (non-blocking).** Refresh every other affected control for labels/counts/paging only. A stale page cannot cause a wrong dispatch because (i) it is not an authority, and (ii) checking a value inside it triggers that control's own read.

Two consequences worth stating explicitly:

- **The gate exists twice, and the model is the binding one.** `controls.apply()` independently refuses unless `validityRef.current.draft` equals the current draft (managedDashboardState.ts 1293-1312), and `validityRef` is written **only** by `applyValidity` (1375-1395), which the view calls only while `optionStoreCurrent` (1260-1268). Enabling the button is therefore a no-op — or a lie — on its own: `apply()` returns `'pending_validity'` and surfaces a notice. Any per-control relaxation **must** write a typed validity record for the new draft, not just stop disabling a button.
- **The gate often shrinks to one control.** Editing `entity_ids` or `profile-year` blocks on that control alone. Editing `category` blocks on `{category} ∪ {controls with a selection whose context includes category_ids}` — in practice `{category, entity_ids?, profile-year?}`.
- **This changes behaviour, and needs a product ruling.** Tier A is *strictly weaker* than `!optionStoreCurrent`, so `docs/07-frontend/architecture.md:517` ("the recorded option snapshot describes that exact draft") must be rewritten in the same change or it becomes a lie. In one respect Tier A is *stronger* than today: a partially-applied prune currently defers entity/year validity to the next snapshot via `break` (618-619), and Tier A makes that freshness explicit per control. The year slot is already a precedent for "dispatch a value whose validity is checked afterwards": `commitProfileYear` promotes into `applied` and dispatches a structure read with no option authority at all (managedDashboardState.ts 1314-1342, documented at docs/07-frontend/architecture.md:507-513). **Do not** take Tier A as authorised by this note — it requires the maintainer's confirmation.

**A third, stricter-evidence tier exists and is worth naming separately (audit 17, §2).** When the context provably cannot change, a value that the **accepted page for that control already offered** (`OptionPage.values`, or `validity.valid`) is evidence that the value is eligible in that very context — so such an edit needs **no read at all**. Two conditions, both load-bearing:

1. it applies only where the declaration says the edit cannot change that control's context (i.e. never for `category`, `audience` or `period`);
2. the evidence is the page's **candidate list**, not its `validity` — `_assemble_option_page` (2669-2691) validates only the *submitted* selection, so a newly checked value is by construction absent from `validity.valid`/`invalid`. Treating `validity` as the source would make every fresh check look unproven.

This is the cheapest possible version of the target model and it is the one that makes a "Бренд" checkbox instant end-to-end. It is also the one that most needs the typed validity record: without it, the model refuses the promotion (see the first bullet above).

### 5.6 May an options-only read omit or cheapen `coverage`?

Three honest answers; the current schema makes "just omit it" a lie:

1. **Keep it, make it cheap (S3a).** `CoverageMetadata` stays exact on every response; no contract edit; every read gets faster. **Preferred**, contingent on the `EXPLAIN` in S3a. Note the reported numbers need reconciling first: the Tech Lead's relayed 1.55 s vocabulary + 2.0 s coverage cannot both fit inside a 0.72 s POST **[T]**, so the *share* attributed to coverage is unproven even though its waste is not.
2. **Omit it with an explicit discriminator (S4).** `coverage: CoverageMetadata = Field(default_factory=CoverageMetadata)` (models 633-640, 732) means an omitted block serialises to `observed_start: null, observed_end: null, observed_date_count: 0, observed_gaps: false`. That is not "absent" — it is the affirmative claim *"zero dates observed"*. Since `DashboardQueryCoverage` currently has exactly one member, `OBSERVED_ONLY` (models/enums.py 719-722), the honest omission needs a second member (`NOT_COMPUTED`), which the client can then test. Cost: one enum member, `.ai/context/openapi.json` + `frontend/src/shared/api/generated/api.ts` regeneration, `docs/09-database/enums.md`, and the response-table description in docs/02. No UI change (nothing reads it on this path — §1.8).
3. **Silent default.** **Rejected.** It converts a cost optimisation into a false statement about the data, which is the exact failure mode this codebase's coverage vocabulary was built to prevent.

Note the schema question is not "does the field have to be there" but "what does *absent* mean". Today the answer is "zero dates", which is why option 2 needs a discriminator and option 1 needs no decision at all.

---

## 6. Answer to Q2 in one sentence

Between P1 (already done), P3 (already implemented server-side, one client hop away), P4 (missing, small, and the backend must own it), P6 (already present), and P7 (missing, tiny), **the only genuinely new machinery is an authority slot per control and a published dependency declaration** — no new endpoint, no new request field, no snapshot change, no fingerprint change.

---

## 7. Q5 — Risks and rejected alternatives

| # | Option | Reason |
| --- | --- | --- |
| R1 | **Client-side facet caching / local filtering** (fetch the vocabulary once, filter in the browser) | Rejected. (a) It makes the client a validity authority by accident: eligibility under a *new* context cannot be decided from a cached set built under another context, which is the "a page is never a validity authority" rule. (b) It needs an unbounded transfer of the distinct vocabulary, contradicting the bounded-transfer design and "no silent truncation". (c) Distinct values can be large (brands), and the GIN index on `dims` cannot serve a DISTINCT-only path anyway. |
| R2 | **Debounce only** | Rejected as *sufficient* (still P2-only): after the last click the gate waits ~1.5–2 s **[T]**. Also dangerous alone: a debounce that drops the trailing state applies a draft nobody validated — the window must be "final state always issued". |
| R3 | **Raise the managed timeout / allow parallel reads** | Excluded by the contract, and it treats the symptom: it makes the app wait longer, hides the SQL cost, and the per-scope mutex exists deliberately (`managedDashboardReadAdmission.ts:1-47`). The 30 s server budget stays as documented (docs/02:176-186). |
| R4 | **Drop the Apply gate / let a page be the validity authority** | Rejected. Violates contract (2) directly, and R1's failure mode is the same thing arrived at gradually. |
| R5 | **Frontend-only dependency table with no oracle** | Rejected *as stated*. Acceptable only with a parity test against `.ai/context/openapi.json` (precedent: `managedDashboardContractProjection.test.ts`), because §1.6 already shows a case where "obvious" reasoning about `entity_ids` is wrong. |
| R6 | **Optimistic checks that survive Apply unvalidated** | Rejected for every slot except the already-sanctioned year exception. The mitigation is Tier A (§5.5), not optimism. |
| R7 | **Materialised facet vocabulary table** (Algolia facet index / ES `doc_values` analogue) | Deferred, not rejected. It is the only lever that makes the SQL sub-100 ms regardless of context count, but it needs a migration, a write-path hook, a rebuild on publication, and its own generation fencing — a large change that per-control scoping makes unnecessary for the toggle path. Revisit only if S1–S4 leave the four-statement cases too slow. |
| R8 | **Merge all controls into one context / one statement** | Rejected. It would break disjunctive validity (a control's own selection would narrow its siblings' complete relation), i.e. it silently changes what "valid" means. |
| R9 | **`_option_context_key` change (S1) taken as a perf-only change** | Risk called out: it changes the number of statements and therefore the documented sentence at docs/02:346-351. Treat as a contract-visible change with a doc edit, not a silent refactor. |
| R10 | **Server keeps executing an aborted read** | Residual. Client cancellation (TanStack last-observer abort **[L]**) releases the *client's* lease, but the server may keep the statement running until it notices the disconnect. Under a fast burst this can put several concurrent heavy statements on the DB. Not addressed by any recommendation here; worth a separate look at whether the service observes client disconnects. |
| R11 | **The admission mutex has no priority** | Residual. An option read queued behind a market + structure chart read still waits. The module documents "no priorities" deliberately (`managedDashboardReadAdmission.ts:25-33`); adding priority is new machinery and is **not** proposed. With S3a/S3b the chart reads shrink, which reduces the queue's length as a side effect. |
| R12 | **Tier A is a behaviour change** | Flagged, not hidden: it loosens a gate. It must be a maintainer decision, and it must be paired with the per-control freshness check, or it becomes R4. |

---

## 8. What this note does **not** establish

- No measurement was taken in this round. Every number is **[T]** (relayed by the Tech Lead), **[C]** (read from source, including the plans and timings quoted from `.ai/audit/17-filter-interaction-latency.md`), or **[L]** (library documentation). The `EXPLAIN` needed for S3a/S3b, the per-statement cost after S1, and the render cost in §1.10 are **unproven here**.
- **The two measurements contradict each other and must be reconciled before Stage 3 is ordered**: a 1.55 s vocabulary statement plus a 2.0 s coverage statement cannot both sit inside a 0.72 s POST **[T]**. The most plausible reconciliation is that the options-only body carries the draft audience, so every scan is bounded to that audience's rows and uses the composite index path; the audit's unscoped reproductions therefore overstate the cost. Time the three statements with the real audience on one connection and reconcile against the endpoint's own duration.
- **§4.2's period claim** (a date edit needs no new read because the complete set is `[min, max]` under an unchanged context) is derived from source but not confirmed by the backend owner; `_observed_bounds` is also the source of the panel's slider domain, which comes from a *chart* response with a different audience scope (ManagedDashboardView.tsx 1654) — those two may not agree, and reconciling them is out of scope for task 367.
- The `coverage` omission question is analysed in terms of the wire contract only. Whether any *external* consumer (export snapshot, PDF pipeline, inspection fixtures) reads `coverage` from an options-only body was checked for the frontend **[C]** (§1.8) but not for server-side or tooling consumers.
- No alternative HTTP surface (e.g. a dedicated `POST .../options` endpoint) was designed in depth; §5.1 shows it is unnecessary, which is the point.

---

## 9. Ranked recommendations

Ranked by *user-visible stall removed per unit of risk*, and each one is independently shippable.

1. **Per-control option authority + scoped incremental reads, driven by a backend-published `context_slots` declaration.** (§4, §5.1–5.3, §5.5 Tier A.) Removes the "Checking filters…" stall for every slot that provably invalidates nothing or one thing (year, measure, threshold, entity selection, dimension mode — the *common* toggles in this product), and reduces the rest to the statements they actually earn. No request-contract change; the model layer already tolerates partial pages.
2. **Make both date aggregates index-supported** — `observed_range` (S3a) **and** `_observed_bounds` (S3b). A ~15-line repository change that removes the most expensive statements from *every* read: the toggle path loses two full scans and Apply loses one, because both chart scopes compute coverage. S3b is already measured end-to-end (8 258 ms → 2.5 ms on the same rows); S3a needs an `EXPLAIN` gate.
3. **Fix `_option_context_key` to the predicate identity.** (§1.7, S1.) One function, merges a statement group, and — critically — it is the precondition that makes the published declaration in (1) true rather than convenient.
4. **Restore render isolation and add a coalescing window.** (§1.10, P6/P7.) The full minimum set is larger than "memoise the card": the figure-input memo is defeated by a fresh `resolveFigureCaptions` literal, `exportCapture` is a fresh literal, `pairFramesFor` allocates per render, and `ManagedChartRenderer`/`PlotlyComponent` rebuild `layout`/`config`. See `.ai/audit/17-filter-interaction-latency.md` R1 for the exhaustive list and the acceptance test (a `Plotly.react` count of 0 per draft edit). Add the coalescing window here too. Independent of everything else, and **not optional**: without it the checkbox cannot paint until ~11 plots have finished, whatever the network does.
5. **Delete coverage from the options-only path** — cheapen-and-keep if (2) lands, otherwise skip it behind an explicit `NOT_COMPUTED` discriminator. (§5.6.) Removes the remaining heavy aggregate from the toggle path and never lets an omitted block read as "zero dates observed".

**Ordering note.** (4) is first in *user perception* and (2)/(3) are first in *risk-adjusted cost*, but (1) is the only one that changes what the UI has to wait for. If only one ships this cycle, ship (1); if two, add (4) — otherwise the freeze moves from the network to the main thread and the reporter will report the same symptom.

---

## 10. The single direction I would choose

> **Make option authority per-control, and ask only for the controls whose own row context the edit changed — with the dependency set declared by the backend, not re-derived by the client.**

Concretely, in one change:

- publish `context_slots` on `OptionControl` from the same function that builds `_option_context`, with a "no declaration ⇒ all controls" fail-safe;
- replace the single `{key, pages}` snapshot with one entry per control keyed by the projection of the request onto that control's `context_slots` plus its own selection;
- resolve the rest by asking `POST .../package-query` with `chart_ids: []` and **that subset** of `options` — the request shape that already exists and whose response identity check already accepts a subset;
- write a typed validity record for the promoted draft (the model refuses otherwise — §5.5), with the gate blocking on *fresh audient validity + no known-invalid value + fresh pages for controls whose context the edit touched and which carry a selection*, and everything else refreshing in the background.

Why this one and not the others: it is the only option that makes the *first* click instant rather than the second, it needs no new endpoint and no request-body change, it leaves every stated contract untouched (generation fencing is already in the key; complete-relation validity is already server-computed per control; `applied` already alone feeds charts), and it is the change that (2)–(5) plug into. Items (2)–(5) are worth doing on their own, but none of them removes the stall: they only make a wrong-shaped read faster.

**The two things to confirm before building it:** (a) whether Tier A (§5.5) is an acceptable re-reading of the Apply gate — if not, per-control authority still works, the gate simply becomes "all controls fresh" (`optionStoreCurrent` evaluated per control), and the win shrinks to the slots that invalidate nothing at all (year, measure, threshold, entity selection), which is still most toggles in this product; (b) whether the declaration may be a **new contract field** or must be a client-side rule with a parity test — that is the one explicit decision the sibling audit asks for too (§8 there), and it cannot be left implicit.

---

## 11. Reconciliation with `.ai/audit/17-filter-interaction-latency.md`

That audit was written against an earlier revision of this note and reaches the same target model; the two artefacts must not be read as alternatives. Where they differ, the correction is recorded here rather than silently absorbed.

| Point | Earlier draft of this note | Corrected position (verified this round) |
| --- | --- | --- |
| Nature of the freeze | "not a rendering problem" | **Both.** The rendering term dominates click-to-flip (≈1–2 s of `Plotly.react` per commit, two commits per click); the authority term owns the Apply window. §0 now says this. |
| Fresh figure identities | Attributed to `figureFor`/`pairFramesFor` alone | `figureFor`'s `frame === null` branch *does* return the memoised `figureInput` (`ManagedDashboardView.tsx:1706-1707`). The universal leak is earlier: `resolveFigureCaptions` returns a fresh literal (`managedDashboardLayoutState.ts:51-55`) so the `figureInput` memo (`1215`) never holds, and `exportCapture` is a fresh literal (`1613-1629`). §1.10 now says this. |
| Scans on the option path | Two (`option_vocabularies`, `observed_range`) | **Three**: `_option_page` for the `period` control reaches `_observed_bounds`, which also min/maxes the *typed* date and so also loses the index (repo 1603-1611). New §1.9 + S3b. |
| `observed_range` scope on an options-only read | "audience is `None` ⇒ whole graph" | **Wrong for the steady state.** The client sends the *draft* audience (`buildManagedV2OptionsRequest` → `normalizeManagedV2Context`, managedDashboardApi.ts 300-313), so the aggregate is audience-bounded; only the pre-audience discovery read is unscoped. `observed_range`'s docstring claiming otherwise is stale (repo 526-530). §1.8 now says this, and it is the reason the relayed 1.55 s + 2.0 s cannot be reconciled with a 0.72 s POST without measurement. |
| "Needs no contract change" | Stated flatly | Holds for the **request body**; the **declaration** is either a new contract field or a client rule with a parity oracle. §4.4 and §10(b). |
| Evidence for a locally proven toggle | Not considered | `OptionPage.values` (the candidate list) is the evidence, **not** `validity` — the server validates only the submitted selection (`_assemble_option_page`, 2669-2691). Added as the third tier in §5.5. |
| Retained-search amplification | Noted only as a paging detail | One awaited page read **per control with search text** (`1357-1389`), each through the same lease — a click can cost `1 + N` POSTs. §1.10. |
| Render-phase `setState` | Not noted | `983-987` buys one extra full render per context change. §1.10. |

Two items this note contributes that the audit does not: the **derivation** of the declaration itself (which slot reaches which control's predicate, per control, with the theiss matrix — §4.2) and the **materialised-vocabulary** analysis as an explicit deferral rather than an open question (§7 R7). Two items the audit contributes that this note does not: the plan-level timings (§1.9 quote) and the requirement that a relaxed gate write a typed validity record for the new draft (§5.5 first bullet) — both are now cross-referenced rather than duplicated.
