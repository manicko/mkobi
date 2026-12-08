# Theiss B05 preparatory code context

Independent Auditor, 2026-10-28. Static evidence only; no services started, no tests or builds executed. Root preserved the returned findings. This is preparatory context for THEISS-B05-GATE, not implementation evidence.

## What is already implemented

### Backend B04 (accepted, commits `ef225cb5`, `df73659f`, `e496604c`)

- **`POST /dashboards/{dashboard_id}/package-query`** endpoint in `src/mkobi/api/routes/dashboard_queries.py` — returns one coherent generation in a single Repeatable Read snapshot. Status codes: 200 (success), 403 (VIEW denied), 404 (dashboard/package not found), 409 (generation conflict), 422 (request validation), 503 (query timeout).
- **`DashboardPackageQueryRequest` / `DashboardPackageQueryResponse`** models in `src/mkobi/models/dashboard_query.py` (421 lines) — closed, frozen contract with `TypedValue` (value/reason XOR), `ChartResult`, `OptionPage`, `QueryContext`, `CoverageMetadata`, `DashboardQueryGeneration`, `QueryScope`, `GroupIdentity`, `ScatterPoint`/`ScatterSummary`.
- **`DashboardQueryService`** in `src/mkobi/services/dashboard_query_service.py` (982 lines) — owns the Repeatable Read snapshot, chart/option assembly, generation-conflict detection, 503 timeout mapping. Accepts the authenticated actor's UUID and re-authorizes VIEW inside its own snapshot.
- **`DashboardQueryRepository`** in `src/mkobi/db/repositories/dashboard_query_repo.py` (580 lines) — commit-free SQL reductions.
- **`managed_dashboard_guard.py`** (36 lines) — `package_binding()`, `package_data_state()`, `assert_readable_configuration()`.
- **`Dashboard` model** in `src/mkobi/models/dashboard.py` — `DashboardConfig` now carries `package_binding: DashboardPackageBinding | None` and `package_data_state: DashboardPackageDataState | None`.
- **Theiss resource definitions**: `src/mkobi/dashboard_packages/theiss/{manifest,filters,layout,charts,metrics,processing}.json` — these surface layout/controls/capability to the frontend via the package binding snapshot.
- **Backend enum additions** in `src/mkobi/models/enums.py`: `PackageChartKind`, `PackageControlKind`, `PackageScope`, `PackageBindingKind`, `PackageDefaultPolicy`, `PackageDenominator`, `PackageMeasureFamily`, `PackagePeriodPolicy`, `DashboardQueryGroupKind`, `DashboardQueryRowStatus`, `DashboardQueryCoverage`, `DashboardQueryValueReason`.

### Frontend (partial — no `managedDashboard*` files exist)

- **Package resource type definitions** exist in `frontend/src/shared/types/api.types.ts`: `DashboardPackageBinding` (382–393), `DashboardPackageDefinition` (411–418), `PackageChartDefinition` (449–467), `PackageFilterDefinition` (479–499), `PackageLayoutDefinition` (502–506), `PackageLayoutSection` (508–512), `PackageMeasureDefinition` (514–521), `DashboardPackageRuntimeIds` (441–445), `OptionControl`... (partially as `OptionControl` in B04 backend, not frontend yet).
- **Dashboard-query enums mirrored** as `as const` objects in `frontend/src/shared/types/enums.ts`: `DashboardQueryGroupKind` (209–213), `DashboardQueryRowStatus` (215–221), `DashboardQueryCoverage` (223–226), `DashboardQueryValueReason` (232–241).
- **Existing unmanaged dashboard UI**: `DashboardView.tsx` (367 lines, uses `GET /data/aggregated`), `DashboardFilters.tsx`, `ChartRenderer.tsx` (184 lines), `chartStates.ts` (120 lines), `dashboardApi.ts` (127 lines).
- **Shared infrastructure**: `axiosInstance.ts` (149 lines, RFC 7807 error surface with `skipErrorToast`), `errorHandler.ts`, `errorMessages.ts`, `errorSurfaces.ts`, `axiosRequestConfig.ts`, `refreshHandler.ts`, `PlotlyComponent.tsx` (ESM wrapper around CJS `react-plotly.js`).
- **Tests**: `frontend/src/shared/__tests__/layering.test.ts` (FSD `shared/` must not import `features/`/`app/`), `frontend/src/shared/types/__tests__/enums.test.ts` (cross-tier parity).

## Concrete findings

### CRITICAL-01 — Server-only enum classification incorrectly excludes consumed package families

**Zone** — THEISS-B05-GATE `accepted_interface_refresh` action ("Update server-only vocabulary classification only when now consumed; retain parity tests")

**Observation** — `SERVER_ONLY_FAMILIES` in `frontend/src/shared/types/enums.ts` (lines 92–121) lists 13 backend `StrEnum` families as "server-only": `PackageChartKind`, `PackageControlKind`, `PackageScope`, `PackageBindingKind`, `PackageParser`, `PackageMeasureFamily`, `PackagePeriodPolicy`, `PackageDenominator`, `PackageDefaultPolicy`, `PackageLabelMode`, `PackageSummaryKind`, `OrientationEnum`, `AggregationFunctionEnum`. These families ARE consumed by the frontend — they appear as inline TypeScript type aliases in `frontend/src/shared/types/api.types.ts` (e.g., `PackageChartKind` at line 468, `PackageControlKind` at line 469, `PackageScope` at line 576, etc.). Because they are classified as `SERVER_ONLY_FAMILIES` instead of being mirrored as `as const` objects, the cross-tier parity test (`enums.test.ts`, lines 80–131) does NOT validate them for drift.

**Evidence** — `frontend/src/shared/types/enums.ts:92-121` lists all 13 families in `SERVER_ONLY_FAMILIES`; `frontend/src/shared/types/api.types.ts:446-585` defines inline type aliases for `PackageChartKind`, `PackageControlKind`, `PackageDefaultPolicy`, `PackageDenominator`, `PackageMeasureFamily`, `PackagePeriodPolicy`, `PackageParser`, `PackageScope`, `PackageLabelMode`, `PackageSummaryKind`, `OrientationEnum`, `PackageBindingKind`, `AggregationFunctionEnum`. The parity test's `client` object (lines 83–101) excludes all of these families, so `mirroredFamilies()` (line 73) never includes them.

**Consequence** — If the backend adds, removes, or renames a member of any of these 13 enum families, the frontend will silently accept the unknown value (TypeScript inline type aliases are not exhaustively checked at runtime) and the parity test will not catch the drift. This is a silent contract-breaker waiting to happen.

**Recommendation** — Promote all 13 families to mirrored `as const` objects in `enums.ts` (matching the pattern of `DashboardQueryGroupKind`, etc.), remove them from `SERVER_ONLY_FAMILIES`, and update the `client` object in `enums.test.ts` to include them. Effort: small. Priority: recommended before B05-B/C implementation begins, since the package definition types feed layout/controls/capability rendering.

### CRITICAL-02 — No frontend types exist for `DashboardPackageQueryResponse` and its sub-models

**Zone** — THEISS-B05-A `typed_client` action ("Mirror accepted closed response unions without any blind Plotly casts or new unclassified enums")

**Observation** — The B04 response model `DashboardPackageQueryResponse` (`src/mkobi/models/dashboard_query.py:409-421`) and all its nested models — `DashboardQueryGeneration`, `QueryContext`, `DashboardMeasures`, `MeasureOption`, `OptionControl`, `ChartResult`, `TypedValue`, `TypedRow`, `GroupIdentity`, `ComparisonLine`, `ChartAnnotation`, `ScatterPoint`, `ScatterSummary`, `QueryScope`, `OptionPage`, `OptionValue`, `SelectedValueValidity`, `CoverageMetadata` — have NO corresponding TypeScript interfaces in `frontend/src/shared/types/api.types.ts`. The frontend has types for the package *definition snapshot* (`DashboardPackageBinding`, `DashboardPackageDefinition`, etc.) but NOT for the query *response*. B05-A explicitly calls for a new `frontend/src/shared/types/managedDashboard.types.ts` file for these unions.

**Evidence** — `frontend/src/shared/types/api.types.ts` defines `DashboardPackageBinding` (line 382), `DashboardPackageDefinition` (411), `PackageChartDefinition` (449), `PackageFilterDefinition` (479), `PackageLayoutDefinition` (502) — but grep for `DashboardPackageQueryResponse`, `ChartResult`, `TypedValue`, `GroupIdentity`, `OptionPage`, `OptionControl`, `DashboardQueryGeneration`, `QueryContext` in the frontend `src/` tree returns zero matches in production code. The B05-A task file (`THEISS-B05.yaml` lines 132–134) explicitly lists `frontend/src/shared/types/managedDashboard.types.ts` as a target file with "accepted managed query request/result/generation unions."

**Consequence** — B05 implementors have no typed contract to code against. Any hand-typed response parsing will be an untyped `any` assertion or blind Plotly cast, violating the B05-A acceptance criterion ("no blind Plotly casts or new unclassified enums"). The conversion from `TypedValue` (value/reason XOR with nullable `float`) to Plotly traces must be type-safe.

**Recommendation** — Create `frontend/src/shared/types/managedDashboard.types.ts` mirroring `DashboardPackageQueryResponse` and all nested response models from `dashboard_query.py` verbatim. Use `Finite = number` (no `Infinity`/`NaN` per `Field(allow_inf_nan=False)`), `boolean` for `current_partial_week`, and strict `null` handling for `TypedValue.value` vs `TypedValue.reason`. Effort: medium. Priority: mandatory before B05-A can proceed.

### CRITICAL-03 — Current DashboardView uses legacy `/aggregated` endpoint instead of B04 `/package-query`

**Zone** — THEISS-B05-A `additive_host_routing` action ("Managed view never requests `/data/aggregated` or legacy static filter values")

**Observation** — `frontend/src/features/dashboards/ui/DashboardView.tsx` (lines 146–156) uses `useDashboard` and `useAggregatedData` hooks from `frontend/src/features/dashboards/api/dashboardApi.ts`. These hit `GET /dashboards/{id}` (line 20–24, returns `DashboardDetail` with legacy `config`) and `GET /data/aggregated` (lines 27–35, returns `AggregatedDataResponse` with `GraphDataWithConfig[]`). The B04 `POST /dashboards/{dashboard_id}/package-query` endpoint is not called anywhere in the frontend. The data shape is fundamentally different: old = `GraphDataWithConfig[]` (server-prepared Plotly `Data[]` traces + flat rows); new = `DashboardPackageQueryResponse` (typed `ChartResult` rows with `TypedValue` value/reason XOR, `GroupIdentity`, scattered points, etc.).

**Evidence** — `dashboardApi.ts:27-35` shows `getAggregatedData` hitting `/data/aggregated`; `DashboardView.tsx:151-156` consumes it via `useAggregatedData`; git log shows `ef225cb5` added the B04 route but `dashboardApi.ts` was not updated to call it. The old `GET /dashboards/{id}/filter-values` route (lines 37–47 in `dashboardApi.ts`) is also used by `DashboardFilters.tsx` — B04 replaces this with contextual option pages inside the managed query response.

**Consequence** — The entire B05-A slice (managed query boundary, caching, routing) must replace this data pipeline. The B05-A task file (`THEISS-B05.yaml` lines 148–153) explicitly calls for `ManagedDashboardView.tsx` (new managed child) and `UnmanagedDashboardView.tsx` (preserved legacy child), with `DashboardView.tsx` becoming a host that selects between them.

**Recommendation** — This is the core task of B05-A, not a fixable discrepancy. The finding documents the gap: the current `DashboardView` is fully legacy and must be refactored into a host component. Effort: large (B05-A scope). Priority: this IS the B05 work.

### MEDIUM-04 — Legacy filter config shape is structurally incompatible with managed `PackageFilterDefinition`

**Zone** — THEISS-B05-B `ordered_responsive_layout` action ("Iterate snapshot top_filter_ids and section/chart references")

**Observation** — `DashboardView.tsx:172-185` derives `filterDetails` from `dashboard.config.filters` as `DashboardFilterConfig[]` with fields `{field, type, source, multi}[]` (matching the legacy `DashboardConfig` storage shape). The B04-managed `PackageFilterDefinition` (api.types.ts:479–499) uses different fields: `{id, label, kind, binding, scope, field?, parameter?, chart_ids, required, multiple, default, default_policy, minimum, options_from_data, exclude_own_selection_from_options, empty_means_all, unselected_label, select_all_and_clear, synchronized_slider}`. These are not structurally compatible.

**Evidence** — `frontend/src/shared/types/api.types.ts:115-122` (legacy `DashboardFilterConfig`: 5 fields) vs `frontend/src/shared/types/api.types.ts:479-499` (managed `PackageFilterDefinition`: 19 fields). The legacy type uses `type: string` while the managed type uses `kind: PackageControlKind`; the legacy uses `field` while the managed uses `id`/`label` with optional `field`.

**Consequence** — B05-B's `ManagedDashboardFilters` must source controls from `dashboard.config.package_binding.snapshot.filters`, not `dashboard.config.filters`. The existing `DashboardFilters.tsx` component reads the legacy shape and cannot be reused for managed dashboards without structural changes.

**Recommendation** — B05-B should implement `ManagedDashboardFilters.tsx` consuming `PackageFilterDefinition[]` from the package binding snapshot. The legacy `DashboardFilters.tsx` is preserved for unmanaged dashboards (per B05-A's `UnmanagedDashboardView.tsx` target). Effort: medium (B05-B scope). Priority: recommended within B05-B implementation.

### LOW-05 — `react-plotly.js` 2.6.0 ships as CommonJS, requiring ESM wrapper for B05 chart conversion

**Zone** — THEISS-B05-C `annual_and_weekly_traces` action ("Reuse PlotlyChart ESM wrapper without changing shared legacy conversion; report wrapper/type uncertainty to gate before broad edits")

**Observation** — `react-plotly.js` 2.6.0 is pure CommonJS (no `"type": "module"`, exposes `__esModule` + `exports["default"]`). The existing `PlotlyComponent.tsx` wrapper (`import Plot from 'react-plotly.js'`) handles this. B05-C's `ManagedChartRenderer` must convert `ChartResult` typed rows (with nullable `TypedValue`) into Plotly `Data[]` traces — a non-trivial transformation the current `ChartRenderer.tsx` does not face because it receives pre-shaped `Data[]`. The B05-C task explicitly notes to "report wrapper/type uncertainty to gate before broad edits."

**Evidence** — `package-lock.json` shows `react-plotly.js` 2.6.0 with no `type: module` field (checked via lockfile parser — `{"version":"2.6.0"}` with no `main`/`module`/`exports`). The `Data` type is imported from `react-plotly.js` at `frontend/src/shared/types/api.types.ts:3` (`import type { Data } from 'react-plotly.js'`). The B05-C task file (`THEISS-B05.yaml` line 362) says: "Reuse PlotlyChart ESM wrapper without changing shared legacy conversion; report wrapper/type uncertainty to gate before broad edits."

**Consequence** — The `ManagedChartRenderer` (`managedChartConversion.ts`) will need to convert `TypedRow`/`GroupIdentity`/`ScatterPoint` data into Plotly `Data[]` traces, preserving null-as-gap semantics. The existing `chartConversion.ts` helpers operate on `GraphDataWithConfig` (legacy shape) and cannot be reused directly.

**Recommendation** — B05-C should create `managedChartConversion.ts` as an isolated conversion module (per THEISS-B05.yaml line 314) that maps B04 response types to Plotly `Data[]`. The existing `PlotlyChart.tsx` wrapper is sufficient for rendering. This should be flagged to THEISS-B05-GATE for a research decision if the CJS/ESM interop causes issues. Effort: small (assessment) / medium (implementation in B05-C). Priority: advisory — flag to gate, not a blocker.

## Integration constraints

- The `DashboardPackageDefinition` on the frontend (`api.types.ts:411-418`) mirrors the backend's `DashboardPackageDefinition` from `src/mkobi/dashboard_packages/models.py`. The B04 response's `generation` field carries `fingerprint` and `data_contract_fingerprint` — the frontend must use these for cache identity and 409 conflict detection (per B05-A's `generation_safe_queries` action).
- The `ExpectedGeneration` model (`dashboard_query.py:60-72`) means the frontend must send `expected_generation` on every retry request — the frontend currently has no request model for the managed query. This needs to be in `managedDashboard.types.ts`.
- `DashboardView.tsx:218` derives `canEdit` from `['edit', 'admin'].includes(dashboard.permission)` — the managed view should be read-only per B05-A ("Keep managed configuration read-only in host"). The host routing in B05-A must not expose the upload/edit controls for managed dashboards.
- The `useAggregatedData` hook (`dashboardApi.ts:67-86`) includes `graphId` in the cache key — the managed query cache identity is fundamentally different (generation fingerprint + all filter inputs per B05-A `generation_safe_queries`). B05-A must define `managedDashboardQueryKey` separately (THEISS-B05.yaml line 141).
- The `useInvalidateDashboard` hook (`dashboardApi.ts:96-111`) currently invalidates `aggregatedData` and `filterValues` — B05-A must extend it with managed chart/options invalidation (THEISS-B05.yaml lines 189–192).

## Focused acceptance checks

Per THEISS-B05.yaml `verification_notes` (lines 384–389), the following verification steps apply:

- Frontend build includes TypeScript checking (no separate typecheck script). B05-C criteria explicitly runs `npm run build` and `npm run lint`.
- All npm commands run from `frontend/`.
- Backend parity check: `uv run pytest tests/dashboard_packages/test_resource_contracts.py tests/test_error_code_vocabulary_guards.py -q` — this validates the resource contracts and error code vocabulary that B05 depends on.
- The B05-C verification criteria explicitly requires independent presentation fixtures using "literal accepted B04 result fixtures, independently authored rather than production converters as expected-output builders" (line 371).
- B05-C includes 11 specific chart family fixtures (G01–G11) with exact values (lines 373–378).

## Open questions for THEISS-B05-GATE

1. **Q1**: Does B04's `GET /dashboards/{id}` response always include `config.package_binding` for managed dashboards, or only after B03 activation? The `DashboardRead` model (`dashboard.py:169-210`) always serializes `config` including `package_binding` and `package_data_state` (which default to `None`). The frontend must distinguish "unmanaged" (no binding) from "managed" (binding present) to route to `ManagedDashboardView` vs `UnmanagedDashboardView`. Confirm this is the intended discriminator.
2. **Q2**: The `OptionControl` type in B04's `QueryContext` (`dashboard_query.py:353-365`) differs from the frontend's `PackageFilterDefinition` (`api.types.ts:479-499`) — the response's `OptionControl` has `control_id`, `label`, `kind`, `scope`, `binding`, `default_policy`, `default`, `multiple`, `required`. The frontend's `PackageFilterDefinition` has additional fields (`field?`, `parameter?`, `chart_ids`, `options_from_data`, etc.). Which is the source of truth for rendering controls — the snapshot definition or the query response context?
3. **Q3**: The B04 response does not include chart *presentation* metadata (titles, orientations, periods, denominators, scatter config) beyond what's in the package definition snapshot. The `ChartResult` only carries `chart_id` and `scope`. Does B05 plan to join `chart_id` from `ChartResult` against `PackageChartDefinition` from the snapshot, or does the managed query service need to inline presentation fields into the response? This is the exact contract gap the B05-GATE `accepted_interface_refresh` action asks to verify.
4. **Q4**: React 19.2.5 is installed (confirmed in `package.json` + `package-lock.json`). MUI 9.0.0 (`@mui/material@9.0.0`, `@mui/icons-material@9.0.0`, `@mui/x-data-grid@9.0.4`). The B05-B task calls for "Use installed MUI9 APIs" — confirm no MUI v9 breaking changes affect the planned `ManagedDashboardFilters`/`ManagedDashboardLayout` components (segmented controls, slider, select).
5. **Q5**: The existing `errorSurfaces.test.ts` maps RFC 7807 codes to user-facing messages. B04 returns `DASHBOARD_PACKAGE_DATA_INCOMPATIBLE` and `DASHBOARD_PACKAGE_GENERATION_CONFLICT` — are these ErrorCode values present in the frontend `ErrorCode` enum (`enums.ts:174-175`)? (Confirmed: yes, both are present at `enums.ts:174-175`). The `errorMessages.ts`/`errorSurfaces.ts` mapping for these should be verified for B05-A's "incompatible" and "409" UI states.
