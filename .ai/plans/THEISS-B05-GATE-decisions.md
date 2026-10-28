> Historical handoff record, preserved for traceability. Its control-action, selected-option and pagination-coherence decisions are superseded by THEISS-B05-REPAIR.yaml and the 2026-10-28 handoff review. This document is not current acceptance evidence; browser validation remains required.
# THEISS-B05-GATE — Structured Decision Record

Status: **FINAL**  |  Date: 2026-10-28  |  Owner: Kilo (research agent)

## Purpose

This record resolves the six technical decisions that must be settled before any B05
implementation edit. Each is backed by code evidence or verified external docs.

---

## 1. Layout & Presentation Metadata Binding

**Status:** DECIDED  |  Confidence: **HIGH**

| Question | Answer |
|---|---|
| Where does layout data come from? | `DashboardPackageBinding.snapshot` → `DashboardPackageDefinition.layout` (`PackageLayoutDefinition`: `top_filter_ids`, `sections[]`, `stack_on_narrow_screens`). No separate presentation-metadata endpoint exists. |
| Where do chart results come from? | POST `/dashboards/{id}/package-query` response `DashboardPackageQueryResponse`. |
| How are results joined to layout? | `ChartResult.chart_id` (local ID, e.g. `"annual-brand-volume"`) == `PackageChartDefinition.id` in the binding snapshot. |
| Identity coherence? | `DashboardPackageBinding.fingerprint` == `DashboardQueryGeneration.fingerprint` (both = full-definition SHA-256). The response's `generation` block is the single source of truth for whether results are stale/coherent relative to the binding. |

**Evidence:**
- `src/mkobi/models/dashboard_query.py:268` — `class ChartResult` with `chart_id: str`
- `src/mkobi/services/dashboard_query_service.py:786,798,808` — `chart_id=chart.id` confirms chart_id is the local `PackageChartDefinition.id`
- `src/mkobi/models/dashboard_query.py:367` — `class DashboardQueryGeneration` with `fingerprint: str`
- `src/mkobi/models/dashboard_package.py:58` — `class DashboardPackageBinding` with `fingerprint: str`
- Frontend `api.types.ts:382` — `DashboardPackageBinding` mirrors the binding with `fingerprint: string`
- Frontend `api.types.ts:449` — `PackageChartDefinition` with `id: string`
- `src/mkobi/dashboard_packages/theiss/layout.json` — contains `top_filter_ids`, `sections`, `stack_on_narrow_screens`

**Constraint:** If the response `generation.fingerprint` != the binding `fingerprint` at the time the request was issued, the response is a `409` (generation conflict) — discard and rebind. Never render a response whose generation does not match the accepted binding.

**Contract gap to parent:** None. All layout and presentation-metadata fields are available from the binding snapshot + the query response. No backend contract gap exists.

---

## 2. react-plotly.js CJS / ESM Interop with React 19

**Status:** DECIDED  |  Confidence: **HIGH**

| Aspect | Value |
|---|---|
| `react-plotly.js` version | 2.6.0 |
| Is it CJS or ESM? | Pure CJS (`__esModule` flag + `exports["default"]`) |
| React peer dep | `>0.13.0` → React 19.2.5 is accepted |
| Plotly.js source | `plotly.js-dist-min` v3.5.1 (in `optimizeDeps.include`) |
| Types | `@types/plotly.js` v3.0.10 provides `Data`, `Layout`, `Config`, `PlotData`, `PieData`, `AxisType`, `Template` |
| Existing ESM wrapper | `frontend/src/shared/components/PlotlyComponent.tsx` — unwraps Vite dev-vs-prod interop by checking `typeof raw === "object"` → `.default` |
| Ambient types | `frontend/src/react-plotly.d.ts` — declares `react-plotly.js` module with `default` export |

**Decision:** Use the existing `PlotlyComponent.tsx` ESM wrapper and `react-plotly.d.ts` ambient declaration. No new interop workaround is needed. B05-C's `ManagedChartRenderer.tsx` should import `PlotlyChart` from the existing `frontend/src/features/dashboards/ui/charts/PlotlyChart.tsx` re-export (which re-exports from `PlotlyComponent.tsx`).

**Constraint:** The wrapper must not be modified during B05. B05-C's `ManagedChartRenderer.tsx` imports the same `PlotlyChart` symbol and passes capability-driven trace data (converted from `TypedRow`/`GroupIdentity`/`ScatterPoint` — see `dashboard_query.py:224-287`).

---

## 3. MUI v9 Control APIs

**Status:** DECIDED  |  Confidence: **HIGH**

| Control kind | Component | API | Notes |
|---|---|---|---|
| `select` (single) | `Select` + `MenuItem` (`@mui/material`) | `value`/`onChange` with `SelectChangeEvent` | Existing code in `DashboardFilters.tsx:147`; no v9 breaking changes |
| `segmented` | `ToggleButtonGroup` + `ToggleButton` (`@mui/material`) | `exclusive` + `value` | v9 adds roving tabindex (v9.3.0); no API break |
| `date_interval` | Two `DatePicker` (`@mui/x-date-pickers/DatePicker`) + `Slider` (`@mui/material`) | range `value: [start, end]`, `onChange(event, value, activeThumb)` | Does NOT use `DateRangePicker` (Pro component, not in installed `@mui/x-date-pickers@9.0.4` free package). Uses separate `DatePicker` × 2 + range `Slider` per spec "two date inputs and synchronized range slider" |
| `multiselect` | `Select` + `MenuItem` with `multiple` + `Checkbox` (`@mui/material`) | `MenuProps` + `renderValue` | Existing code in `DashboardFilters.tsx:166`; v9 still supports `MenuProps` on `Select` |
| `number` | `TextField` with `type="number"` (`@mui/material`) | `value`/`onChange`, `inputProps` for `min`/`max` | `NumberField` is NOT in `@mui/material@9.0.0` (it is a Base UI component; the MUI v9 docs page requires separate `@mui/base` install). Use `TextField type="number"` to match existing pattern. |

### MUI v9 Breaking Changes That Apply

| Component | Breaking change | Migration |
|---|---|---|
| `Slider` | `onMouseDown` → `onPointerDown` for drag prevention | Use `onPointerDown={(e) => e.preventDefault()}` if preventing drag start |
| `Autocomplete` | `*Component` props → `slots`/`slotProps`; `renderTags` → `renderValue`; `getTagProps` → `getItemProps` | Avoid Autocomplete for multiselect; use `Select` + `MenuItem` + `Checkbox` |
| `TextField` | Legacy `InputProps` → `slotProps` | Already migrated in existing code (`slotProps={{ inputLabel: ... }}`) |
| `Select` | None for `multiple`/`MenuProps` | Existing code is compatible |

**Evidence:**
- `@mui/material@9.0.0` confirmed in `package-lock.json`
- `@mui/x-date-pickers@9.0.4` (free) confirmed — no `-pro` subpackage installed
- MUI v9 migration guide: "Slider component uses pointer events instead of mouse events... `onMouseDown` → `onPointerDown`"
- `DashboardFilters.tsx:147-186` — existing `Select` with `multiple` + `Checkbox` pattern, compatible with v9
- `DashboardFilters.tsx:198` — existing `slotProps` usage, v9-native
- MUI v9 docs: `DateRangePicker` listed under "MUI X" → requires Pro license (`@mui/x-date-pickers-pro`)

### Autocomplete v9 Breaking Changes (if used instead of Select)

If the implementor prefers `Autocomplete` for the multiselect (to get search/filter capabilities):

| Old (v5–v8) | New (v9) |
|---|---|
| `componentsProps={{ checkbox: {...} }}` | `slotProps.checkbox` |
| `renderTags={(value, getTagProps) => ...}` | `renderValue={(value, getItemProps) => ...}` |
| `CheckboxComponent={Checkbox}` | `slots.checkbox={Checkbox}` |
| `MenuProps={{...}}` | `slotProps.popper` (for Autocomplete) |

**Decision:** Use `Select` with `multiple` + `MenuItem` + `Checkbox` for the multiselect control. This matches the existing codebase pattern, avoids Autocomplete v9 breaking API migration, and is sufficient for the B05 paged-select-all requirement (custom `MenuItem`s at the top of the menu for "Select all page" / "Clear all").

---

## 4. Paged "Select All" / "Clear All" Multiselect Reconciliation

**Status:** DECIDED  |  Confidence: **HIGH**

**Decision:** Paged select-all uses `Select` with `multiple` + `MenuProps`. The dropdown menu's `ListboxComponent` (or `MenuProps.component`) is a custom wrapper that:
1. Renders a "Select all on current page" checkbox `MenuItem` at the top.
2. Renders the current page's options as checkbox `MenuItem`s below.
3. Renders a "Clear all" checkbox `MenuItem` at the bottom.

The "page" is defined by the `OptionPage` returned from the query response (`OptionPage.control_id`, `OptionPage.values`, `OptionPage.total_count`, `OptionPage.offset`, `OptionPage.limit`). The server returns one `OptionPage` per `control_id` in the response's `options` list.

**Cache identity (see Q5):** The option page query key is `['managedOptionPage', dashboardId, fingerprint, controlId, offset, limit, contextSnapshot]` where `contextSnapshot` encodes the full set-valued selection context (measure, audience, category, advertisers, date_interval, display_brands, profile_year, threshold).

**Reconciliation rule:** When the user clicks "Select all on current page", the client merges the current page's values into the existing selection array (up to `MAX_SELECTION_VALUES` from `dashboard_query.py`). The merge is a set union; the array is sorted for deterministic cache keys. A 409 on the next chart query discards the partial selection and restarts with the server's `valid` list from `SelectedValueValidity`.

**Evidence:**
- `src/mkobi/models/dashboard_query.py:342` — `class OptionPage` with `control_id`, `total_count`, `offset`, `limit`, `values`, `validity`
- `src/mkobi/models/dashboard_query.py:334` — `class SelectedValueValidity` with `valid`/`invalid` lists
- `frontend/src/shared/types/enums.ts` — no `PackageControlKind` mirror yet (see Q6)
- `dashboard_packages/theiss/filters.json` — 9 filter controls with `select_all_and_clear` flag
- `DashboardPackageQueryRequest` (`dashboard_query.py:98`) — has `options: list[QueryOptionControl]` with `expected_generation`

---

## 5. Managed-Query Cache Identity

**Status:** DECIDED  |  Confidence: **HIGH**

**Decision:** The TanStack Query cache key for a managed chart query is:

```
['managedQuery', dashboardId, generationFingerprint, contextSignature]
```

Where `contextSignature` is a deterministic JSON string of:
- `measure` (resolved measure ID)
- `audience` (selected audience ID or null)
- `category` (selected category ID or null)
- `advertisers` (sorted array)
- `display_brands` (sorted array)
- `date_interval` ({ start, end } or null)
- `profile_year` (int or null)
- `active_week_threshold` (float or null)

**Design details:**
1. `dashboardId` and `generationFingerprint` are the first two elements so that cache invalidation by dashboard or generation is O(1) — `queryClient.invalidateQueries({ queryKey: ['managedQuery', dashboardId] })` wipes all of a dashboard's cache entries.
2. `generationFingerprint` (not the full `DashboardQueryGeneration` object) is used to avoid cache-key inflation and to keep keys stable when only `published_revision`/`reset_epoch` change without the definition fingerprint changing.
3. All set-valued selections (`advertisers`, `display_brands`) are **sorted** before serialization so `["a","b"]` and `["b","a"]` produce the same key.
4. The `expected_generation` field on `DashboardPackageQueryRequest` is a **staleness signal**, not part of the cache key. It is sent with the request; a 409 response triggers a rebind + retry, but the cache key remains the same (the new response replaces the old one atomically).
5. Option-page queries are keyed separately: `['managedOptionPage', dashboardId, fingerprint, controlId, offset, limit, contextSignature]` — the `contextSignature` ensures option pages are invalidated when the selection context that scopes them changes.

**Evidence:**
- `DashboardPackageQueryResponse` (`dashboard_query.py:409`) — `generation`, `charts`, `options`, `coverage`
- `DashboardQueryGeneration` (`dashboard_query.py:367`) — `fingerprint: str` is the canonical identity
- `useAggregatedData` (`dashboardApi.ts:67`) — existing legacy key pattern: `['aggregatedData', dashboardId, graphId ?? null, filters]`
- `useInvalidateDashboard` (`dashboardApi.ts:96`) — `invalidateAggregatedData` uses prefix match on `['aggregatedData', dashboardId]`

**Out-of-order / cancellation policy:** Use `AbortSignal` from `axiosInstance` requests (already supported — see `AbortSignal` import in `axiosInstance.ts:1`). The latest request for a given cache key is tracked via a per-key ref; superseded responses are discarded before `queryClient.setQueryData` is called.

---

## 6. `SERVER_ONLY_FAMILIES` Drift Handling

**Status:** DECIDED  |  Confidence: **HIGH**

**Finding:** `PackageControlKind` is currently in `SERVER_ONLY_FAMILIES` (`frontend/src/shared/types/enums.ts:110`), but B05 needs to branch on control kind server-side to render `Select`, `Select+Checkbox`, `DatePicker+Slider`, `ToggleButtonGroup`, or `TextField type="number"`.

**Decision:** Remove `PackageControlKind` from `SERVER_ONLY_FAMILIES` and add a client-visible const object:

```typescript
export const PackageControlKind = {
  SELECT: 'select',
  MULTISELECT: 'multiselect',
  DATE_INTERVAL: 'date_interval',
  SEGMENTED: 'segmented',
  NUMBER: 'number',
} as const
export type PackageControlKind = (typeof PackageControlKind)[keyof typeof PackageControlKind]
```

**Why:** This preserves type safety for the control-kind dispatch in `ManagedDashboardFilters.tsx`. Without it, the frontend would hardcode string literals (`'select'`, `'multiselect'`, ...), violating the project's StrEnum convention (Rule 10) and the `SERVER_ONLY_FAMILIES` comment's own intent ("a missing mirror is an explicit decision, not an undocumented absence").

**No other families need mirroring for B05.** The remaining server-only families (`PackageChartKind`, `PackageScope`, `PackageBindingKind`, `PackageParser`, `PackageMeasureFamily`, `PackagePeriodPolicy`, `PackageDenominator`, `PackageDefaultPolicy`, `PackageLabelMode`, `PackageSummaryKind`) are all resolved server-side into typed values on `ChartResult`, `OptionControl`, `QueryScope`, etc. The frontend receives fully resolved typed data and does not need to branch on these raw families.

**Evidence:**
- `frontend/src/shared/types/enums.ts:92-121` — `SERVER_ONLY_FAMILIES` array
- `PackageControlKind` is `select | multiselect | date_interval | segmented | number` (backend: `src/mkobi/models/enums.py`)
- `PackageFilterDefinition.kind: PackageControlKind` (`api.types.ts:481`) — the field is already declared but the enum family is not mirrored
- `OptionControl.kind: PackageControlKind` (`dashboard_query.py:358`) — served in the response context

**Parity-test impact:** Adding `PackageControlKind` to the client requires updating `frontend/src/shared/types/__tests__/enums.test.ts` (the B05-GATE step-0 audit file `theiss-b05-code-context.md` already flags this). The parity test should verify that `PackageControlKind` values match the backend StrEnum.

---

## Contract Gaps to Parent

| Gap | Description | Mitigation |
|---|---|---|
| (none at present) | All layout, presentation, query, generation, and control-kind contracts are fully specified in the accepted B04 implementation. | If B04 is revised before acceptance, this gate must be re-run. |

## Residual Uncertainties (to be resolved during implementation)

| # | Uncertainty | Resolution path |
|---|---|---|
| 1 | MUI v9.0.0 Slider `onChange` TypeScript signature: does `value` param accept `number[]` for range mode with strict types? | Check at compile time; the MUI v9 Slider API page confirms range mode via array value. If strict types complain, cast through a typed handler. |
| 2 | Whether `@mui/x-date-pickers` DatePicker in v9.0.4 supports `slotProps.input` for label shrink on date inputs. | Verify against installed types during B05-B; the existing `DashboardFilters.tsx` already uses `slotProps` on `TextField` successfully in v9. |
| 3 | Whether the existing `PlotlyComponent.tsx` ESM wrapper handles React 19's component type correctly under Vite 8 dev server. | The wrapper uses `ComponentType<PlotlyChartProps>` typing — React 19 compatible. Existing `ChartRenderer.tsx` already uses it without issues. |
| 4 | Whether `NumberField` from `@mui/base` should be added as a dependency for the numeric threshold, or `TextField type="number"` suffices. | Decision recorded in Q3: use `TextField type="number"` — no new dependency. If UX requirements demand spinner buttons, revisit. |
