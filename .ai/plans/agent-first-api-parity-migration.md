# Agent-First / API Parity Migration Plan

Date: 2026-10-30.
Status: **plan only — no production code, tests, or configuration were modified by this task.**

Audience: implementing agents and their coordinator. Scope: turn the already
API-first mkobi BI Dashboard into a system whose meaningful functionality is fully
accessible, inspectable, executable, and verifiable by authorized coding agents
without browser automation, with the smallest reasonable set of changes.

Source specification: the user task "Agent-First Architecture & API Parity
Migration" (this document's requirements). Related in-flight plan:
[23-theiss-dashboard-implementation-execution.md](23-theiss-dashboard-implementation-execution.md)
(owns blocks B05–B07, including the batch-upload UI this plan must not duplicate).

**Revision 2 (2026-10-30)** — incorporates the independent validation report
[agent-first-api-parity-validation.md](agent-first-api-parity-validation.md)
(verdict: **APPROVED WITH CONDITIONS**). Mandatory corrections applied: P1-01
(the seven ingestion-batch routes are absent from the dashboard-scope-access
sweep's `EXEMPT_OPERATIONS` — added as GAP-8 and a Stage S4a prerequisite;
C-01/C-10), expanded S1 command-doc rewrite scope (C-02/P2-02), and T4.2 FE
URL-literal guard deferred with its matching rules recorded (C-03/F.4).
Cosmetic corrections applied: test-module counts 93 / 25 (C-04/C-05),
"form-encoded login" wording (C-06/P2-01), T1.1+T1.2 combined into one PR
(validation F.4), and MG-1/MG-2 inventory annotations. S1–S3 remain startable
immediately (validation §H); S4a remains blocked on P1-01 resolution.

---

## 0. Scope, method, and evidence policy

- Read-only audit of `src/mkobi`, `frontend/src`, `tests`, `docs`, `.ai/*`, and the
  repo's command entry points. No database writes, no uploads, no application runs.
- **Every "Confirmed" statement cites real files, symbols, or endpoints that were
  read during this audit.** Statements I could not verify are marked "Not
  verified" in §8.2 and carry no recommendation weight.
- This plan proposes no production-code changes at planning time. Stage tasks in
  §6/§7 are the implementation proposals, to be executed only after review and
  explicit approval.
- Terminology: by **agent** we mean an authenticated API client (CI job, coding
  agent, script) using the same JWT auth, RBAC, and rate limits as a human user.
  Agents receive **no** privileged access.
- Endpoint citations are relative to the shared prefix `API_PREFIX = "/api/v1"`
  declared once in `src/mkobi/app.py` (`API_PREFIX: Final[str] = "/api/v1"`).

---

## 1. Current Architecture Assessment

### 1.1 Architecture baseline (confirmed)

The backend is a FastAPI application with a strict API → Service → Repository
layering, enforced by the meta-test `tests/test_api_layering.py` (route modules
must not construct raw SQL and must hold no business logic; the request-boundary
`await db.commit()` pattern is the documented allowance). The frontend is a React
SPA with Feature-Sliced Design; every mutation in the shipped UI has been verified
to go through the REST API (login/auth flows, dashboard CRUD, admin panel, upload,
queries). The SPA is served by the same FastAPI application (`app.py
_setup_static_files`, SPA fallback for router-owned top-level segments).

**REST surface (confirmed by reading every route module):** 13 routers mounted in
`create_app()` (`src/mkobi/app.py` lines ~320–332), 69 route registrations across
18 route modules in `src/mkobi/api/routes/` (the package also holds the
`dashboards.py` sub-router aggregator, the intentional `filters.py` placeholder,
and `__init__.py`):

| Area | Endpoints (all under `/api/v1`) | Route module |
|---|---|---|
| Auth | `POST /auth/login`, `POST /auth/login/form`, `POST /auth/register`, `POST /auth/refresh`, `GET /auth/me`, `POST /auth/logout`, `POST /auth/change-password`, `POST /auth/register-request` | `auth.py` |
| Users | `POST /users/`, `GET /users/`, `GET/PUT/DELETE /users/{id}`, `DELETE /users/me` | `users.py` |
| Admin users | `GET /admin/users` (skip/limit), `PATCH /admin/users/{id}/role`, `PATCH /admin/users/{id}/active`, `DELETE /admin/users/{id}`, `POST /admin/users/{id}/reset-password`, `GET /admin/registration-requests`, `POST /admin/registration-requests/{id}/approve|reject`, `GET /admin/temp-passwords/{token}` (deprecated), `POST /admin/temp-passwords` | `admin.py` |
| Dashboards | `GET /dashboards/` (admin, skip/limit), `POST /dashboards/`, `GET /dashboards/my`, `GET/PUT/DELETE /dashboards/{id}` | `dashboards_crud.py` |
| Dashboard access | `POST/GET /dashboards/{id}/access`, `DELETE /dashboards/{id}/access/{user_id}` | `dashboards_access.py` |
| Dashboard filters (binding) | `POST/DELETE/GET /dashboards/{id}/filters` | `dashboards_filters.py` |
| Filter values | `GET /dashboards/{id}/filter-values?filter_name&skip&limit` | `filter_values.py` |
| Dashboard graphs | `POST/GET /dashboards/{id}/graphs` | `dashboards_graphs.py` |
| Graphs (global) | `POST/GET /graphs/`, `GET/PUT/DELETE /graphs/{id}` | `graphs.py` |
| Layouts | `POST/GET /layouts`, `GET/PUT/DELETE /layouts/{id}` | `layouts.py` |
| Package provisioning | `POST /dashboards/packages/{key}/preview`, `POST /dashboards/packages/{key}/apply` | `dashboard_packages.py` |
| Managed query | `POST /dashboards/{id}/package-query` | `dashboard_queries.py` |
| Ingestion batches | `POST /dashboards/{did}/ingestion-batches`, `GET /dashboards/{did}/ingestion-batches/{batch_id}`, `PUT .../members/{member_id}`, `POST .../finalize`, `POST .../load`, `POST .../cancel`, `DELETE /dashboards/{did}/data` | `ingestion_batches.py` |
| Legacy upload | `POST /upload/{dashboard_id}?mode=`, `GET /upload/status/{task_id}`, `GET /upload/result/{task_id}` | `upload.py` |
| Data read | `GET /data/aggregated?dashboard_id&graph_id?&filters` | `data.py` |
| Processing config | `GET/PUT/DELETE /processing-configs/{dashboard_id}` | `processing_configs.py` |
| Processing logs | `GET /admin/logs/` (dashboard_id, status_filter, date_from/to, skip/limit ≤1000), `GET /admin/logs/{log_id}` | `processing_logs.py` |
| Client errors | `POST /client-errors` (204) | `client_errors.py` |
| Health | `GET /health` (anonymous, DB-only), `GET /health/detailed` (admin: DB, static files, Redis, reconciler liveness/lease) | inline in `app.py` |

`src/mkobi/api/routes/filters.py` is an intentional placeholder: the global
`/filters` CRUD was removed as orphaned (no frontend consumer); filter binding
remains under `/dashboards/{id}/filters`, using the repository directly
(placeholder docstring, confirmed).

### 1.2 What already satisfies Agent-First principles (confirmed)

1. **Every shipped UI action is an API call.** The frontend API layer
   (`frontend/src/features/*/api/*.ts`, `frontend/src/shared/api/axiosInstance.ts`)
   contains no business endpoint invented outside the backend surface. Verified
   bindings include: `dashboardApi` (`/dashboards/my`, `/dashboards/{id}`,
   `/data/aggregated`, `/dashboards/{id}/filter-values`), `managedDashboardApi`
   (`POST /dashboards/{id}/package-query` + options-only requests),
   `uploadApi` (`POST /upload/{id}`, status/result polling), `adminApi`
   (users, registration requests, temp-password retrieval, dashboard CRUD,
   access grant, layouts, logs), `authApi` (login/refresh/logout/me/change-password).
2. **UI and programmatic consumers share one service layer.** The UI reaches
   dashboards, charts, ingestion, and admin behavior only through FastAPI routes
   that call the same application services (`src/mkobi/services/*`: 18 modules,
   including `dashboard_service.py`, `dashboard_query_service.py`,
   `ingestion_batch_service.py`, `dashboard_package_service.py`,
   `aggregation_service.py`, `processing_config_service.py`,
   `processing_log_service.py`, `user_service.py`, `auth_service.py`). No UI-side
   business logic was found in event handlers; presentation logic lives in pure,
   unit-tested functions (`frontend/src/features/dashboards/ui/charts/
   chartConversion.ts`, `managedChartConversion.ts`, `chartStates.ts`, and the
   managed state modules, each with vitest suites).
3. **All calculation happens server-side.** Legacy aggregates are computed by
   `AggregationService` (Polars per-graph GROUP BY, `_apply_chart_sorting`) and
   served by `GET /data/aggregated`. Managed (Theiss) dashboards are calculated
   end-to-end by `src/mkobi/services/dashboard_query_service.py`::`DashboardQueryService`
   (chart math, shares, AWW/scatter means, ISO-week comparisons, coverage,
   contextual options — interface verified from the module's symbol skeleton),
   including re-authorization inside its own Repeatable Read snapshot.
4. **Structured, machine-readable outcomes.** RFC 7807 Problem Details on every
   error path (`mkobi/utils/exceptions.py`, `mkobi/models/error_response.py`,
   `install_problem_json_openapi(app)` in `create_app()`), with a stable
   `code` field from the `ErrorCode` StrEnum (`src/mkobi/models/enums.py`).
   Success responses are typed Pydantic models (`UploadResponse`,
   `ProcessingStatusResponse`, `ProcessingResult`, `BatchStatus`,
   `DashboardsRead` schema family, `AccessGrantResponse`, etc. in
   `src/mkobi/models/*.py`). The frontend mirrors and parses these in
   `frontend/src/shared/types/api.types.ts` and
   `frontend/src/shared/api/errorHandler.ts`.
5. **Long-running state is inspectable.** Upload + processing state:
   `GET /upload/status/{task_id}` → `ProcessingStatusResponse` (with failure
   `error_code`), `GET /upload/result/{task_id}` → `ProcessingResult`
   (`src/mkobi/models/data.py` lines 133 and 228). Batches: `BatchStatus`
   with per-member statuses, row counts (`BatchCounts`: source/eligible/excluded/
   aggregate), `published_revision`, and reviewed failure detail (`BatchFailure:
   code + detail` in `src/mkobi/models/ingestion_batch.py`). Ops state:
   `/health/detailed` exposes the stale-processing reconciler's liveness, lease
   state, and counters. Truncation state on data reads is explicit
   (`returned_rows`, `total_rows`, `rows_truncated` in `GraphDataResponse`).
6. **Browserless verification is already the dominant test mode.**
   - Backend: 93 test modules at `tests/` root plus one module each in
     `tests/api/` and `tests/core/`, and 25 test modules in
     `tests/dashboard_packages/` (plus its `conftest.py` and
     `query_fixtures.py` support files; batch API, preparation, publication,
     recovery, transport, query API/calculations/options/snapshot/deadline,
     package lifecycle/managed guards/provisioning API, concurrency, Theiss
     preprocessing) — counts corrected per validation P3-01/P3-02. API tests
     drive `httpx.AsyncClient` over ASGITransport (per
     `docs/06-backend/testing.md`). A full browserless upload→process→read
     chain exists (`tests/test_e2e_upload.py`).
   - Isolation: every pytest process creates, migrates, and drops **its own**
     test database `bidb_test_<run token>` (`docs/06-backend/testing.md`,
     `tests/conftest.py`), so agent/CI runs cannot collide with each other.
   - Frontend: vitest covers the pure presentation logic listed above plus
     component-level tests under `frontend/src/**/__tests__`.
   - Meta-tests pin the contract surface: `tests/test_openapi.py` (error schema
     documentation), `tests/test_router_declarations.py`,
     `tests/test_collection_route_bounds.py`, `tests/test_api_layering.py`,
     `tests/test_dashboard_scope_access_sweep.py`,
     `tests/test_route_error_detail_vocabulary.py`,
     `tests/test_error_code_vocabulary_guards.py`.
7. **A machine-readable API description exists.** OpenAPI is served at
   `/openapi.json` (and `/docs`, `/redoc`) in every tier except production
   (`documents_enabled = config.environment != EnvironmentEnum.PRODUCTION` in
   `create_app()`). A cross-language parity test already pins the shared
   API prefix between `app.py` and the frontend env config
   (`frontend/src/shared/config/env.test.ts`, CFG-113).
8. **A programmatic delivery path for dashboards exists.** Trusted packaged
   definitions under `src/mkobi/dashboard_packages/theiss/` with a read-only
   validation CLI (`uv run python -m mkobi.dashboard_packages validate theiss`,
   `src/mkobi/dashboard_packages/__main__.py`) and authenticated preview/apply
   endpoints (`POST /dashboards/packages/{key}/preview|apply`). Managed-write
   guards reject direct mutation of package-owned fields
   (`src/mkobi/services/managed_dashboard_guard.py`), so UI and agents cannot
   drift the definitions by different rules.

### 1.3 What does not yet satisfy Agent-First principles (verified gaps)

- **GAP-1 (High, UI-behind-API): the upload UI still drives the legacy
  single-file flow.** `frontend/src/features/upload/ui/UploadModal.tsx` uploads
  each selected file as an **independent** `POST /upload/{dashboard_id}` job and
  polls only the **first** file's processing log (`processingLogId =
  fileStates[0].processingLogId`, line 59; sequential loop lines 138–187). No
  frontend code calls the ingestion-batches API (grep for `ingestion-batches`
  in `frontend/src` returns only test/mock-free hits in managed-dashboard
  query code; zero production upload usage). The batch API — create batch →
  upload members → finalize → Load/Cancel confirmation → poll truthful
  `BatchStatus` → cancel; `DELETE /dashboards/{id}/data` for clear-all — is
  complete on the backend and fully agent-testable today. This is the planned
  Theiss block B06 (blocked on B05 repair per plan 23). **Agents are not
  blocked; the UI is lagging its own API** — the asymmetry must be resolved by
  finishing B06, not by building anything new.
- **GAP-2 (High, agent-experience): broken agent entry points.** `AGENTS.md`
  links first to `C:\py_dev\mkobi\.ai\structure\map.md` and `.ai/structure**` —
  **no `.ai/structure` directory exists** (verified listing of `.ai/`:
  audit, config.json, context, mcp, plans, problems, researches, tasks, tmp).
  `.ai/context/commands.md` instructs "ALWAYS run `C:\py_dev\mkobi\.ai\
  builders\build.bat`" — **no `.ai/builders` exists**. A coding agent following
  the documented entry points dead-ends immediately; the repo answers exist
  (current: `docs/STRUCT.md`, `.kilo/rules/commands.md`, `docs/06-backend/
  testing.md`) but the canonical pointers are wrong.
- **GAP-3 (High, agent-experience): no capability inventory or browserless
  verification recipes.** The docs are thorough and human-organized
  (`docs/SPEC.md`, `docs/02-dashboards/`, `docs/04-admin/`, `docs/99-reference/
  swagger.md`, `docs/06-backend/testing.md`), but there is no single artifact
  that answers, for a coding agent: "here is every capability, its endpoint,
  its auth requirement, and the exact pytest module / command that verifies it
  without a browser."
- **GAP-4 (Low, deliberate): client-only state.** Unmanaged-dashboard filter
  selections are persisted in `sessionStorage`
  (`FILTER_STORAGE_KEY_PREFIX` in `UnmanagedDashboardView.tsx`), and the access
  token lives in memory (`frontend/src/shared/auth/tokenStore.ts`). This is
  presentation state; the **effective query is fully observable** because every
  data read re-sends the filter payload to the API. No change required
  (documented as a non-goal in §9).
- **GAP-5 (Low, deliberate): production tier serves no OpenAPI** (`documents_enabled`
  gating in `create_app()`). This is a deliberate security posture (the shipped
  production topology never asks the app for `/docs`). Agent verification
  targets dev/test tiers. Not a migration item.
- **GAP-6 (Low, potential State-Inspection gap): batches are only addressable by
  id.** `GET /dashboards/{did}/ingestion-batches/{batch_id}` is the only status
  read; there is no enumeration route for a dashboard's batches in
  `routes/ingestion_batches.py`. An agent that loses the `batch_id` cannot
  rediscover it through the API (processing logs remain available under
  `/admin/logs`). Deferred — see Stage S6.
- **GAP-7 (Observation): unpaginated list endpoints.** `GET /dashboards/my` and
  `GET /admin/registration-requests` (and DataGrid-facing admin lists generally)
  return full collections; pagination on admin grids is client-side MUI
  DataGrid (`initialState.pagination` in `UserManagement.tsx`,
  `RegistrationRequests.tsx`, `LogViewer.tsx`, `DashboardManagement.tsx`;
  no `paginationMode="server"` anywhere in `frontend/src`). The admin list
  endpoints that carry `skip/limit` (`GET /admin/users`, `GET /dashboards/`,
  `GET /admin/logs/`, `GET /dashboards/{id}/filter-values`) are sufficient for
  agent verification. Server-side pagination everywhere is **not** pursued
  (rule 10: no redundant endpoints merely for parity).
- **GAP-8 (High, S4a prerequisite — authorization auditability; added by
  validation P1-01): the seven ingestion-batch routes are not represented in
  the dashboard-scope-access sweep.** The batch routes (`POST
  /dashboards/{dashboard_id}/ingestion-batches`, `GET
  .../ingestion-batches/{batch_id}`, `PUT .../members/{member_id}`, `POST
  .../finalize`, `POST .../load`, `POST .../cancel`, and `DELETE
  /dashboards/{dashboard_id}/data`) declare only `Depends(get_db_dependency)`
  and `Depends(get_ingestion_batch_service)` on the route and enforce
  authorization inside the service
  (`IngestionBatchService.managed_target()` →
  `ManagedDashboardGuard.authorize(db, dashboard_id,
  DashboardPermission.EDIT, required=True)` at
  `src/mkobi/services/ingestion_batch_service.py` line ~144), while
  `tests/test_dashboard_scope_access_sweep.py`'s `EXEMPT_OPERATIONS` register
  holds only two entries (`GET /dashboards/{id}`, `POST /upload/{id}`).
  **This is not a security gap** — authorization IS enforced before any
  mutation (validation §D.4) — but it is an **auditability gap**: the sweep
  can no longer prove batch routes are gated, and whether it currently passes
  or fails on them is not verified (§8.2, validation C-10). Resolution is a
  mandatory prerequisite for Stage S4a (see Stage S4, P1-01 block).

### 1.4 Assessment verdict

The application is already **API-first for the surface agents need**. The
executed audit found **no user-facing business operation that exists only in the
UI**. The genuine remaining work is: (a) repair agent entry points, (b) produce
capability-inventory and verification-recipe artifacts, (c) add cheap drift
guards for parity, and (d) let the already-planned B06 converge the upload UI
onto the batch API. No new framework, no MCP server, no new layer.

Independent validation (2026-10-30,
[agent-first-api-parity-validation.md](agent-first-api-parity-validation.md))
approved this plan **WITH CONDITIONS** and confirmed all seven original gaps;
the one repository-level addition it found — the batch-route
under-representation in the dashboard-scope-access sweep, now GAP-8 — is
folded in as a mandatory Stage S4a prerequisite (validation C-01/F.2). Per
validation §H, Stages S1–S3 may start immediately; S4a is blocked until
GAP-8 is resolved.

---

## 2. UI-to-API Parity Matrix

Classification key: **BO** Business Operation · **DQ** Data Query · **SI** State
Inspection · **P** Presentation Interaction.
Parity key: **C** Complete · **P** Partial · **M** Missing · **R** reverse gap
(API exists, UI lags — benign for agents, must be closed for humans).

### 2.1 Authentication & session lifecycle

| # | Feature / UI action | Existing implementation | Programmatic interface | Parity | Required changes | Browserless verification | Priority |
|---|---|---|---|---|---|---|---|
| 1 | Log in with email/password (BO) | `features/auth/ui/LoginForm.tsx`; `features/auth/api/authApi.ts` | `POST /auth/login` → `TokenWithUser` (token + profile) | C | none | `tests/test_auth_api.py` | — |
| 2 | Form-encoded login for non-JSON clients, `application/x-www-form-urlencoded` (BO; wording corrected per validation P2-01) | none in UI | `POST /auth/login/form` → `TokenWithUser` | C | none | `tests/test_auth_api.py` | — |
| 3 | Silent refresh, keep session alive (BO) | `shared/api/refreshHandler.ts`; axios interceptor queue | `POST /auth/refresh` (httpOnly `mkobi_refresh_token` cookie) | C | none | `tests/test_auth.py` | — |
| 4 | Log out (BO) | Header menu → `authApi` | `POST /auth/logout` (clears cookie, revokes access+refresh JTI in Redis) | C | none | `tests/test_token_revocation.py` | — |
| 5 | Change own password (BO) | `features/users/ui/ChangePasswordPage.tsx` | `POST /auth/change-password`; rotation revokes sessions via user-level marker | C | none | `tests/test_force_password_change_backend.py`, `tests/test_user_token_revocation_marker.py` | — |
| 6 | Request account (self-registration) (BO) | `features/auth/ui/RegisterForm.tsx` | `POST /auth/register-request`; admin approve/reject via `/admin/registration-requests/{id}/approve\|reject` | C | none | `tests/test_registration_flow.py` | — |
| 7 | View own profile / session state (SI) | `features/users/ui/UserProfile.tsx`, Header | `GET /auth/me` → `UserRead` (incl. `force_password_change`) | C | none | `tests/test_auth_api.py` | — |

### 2.2 Dashboard management

| # | Feature / UI action | Existing implementation | Programmatic interface | Parity | Required changes | Browserless verification | Priority |
|---|---|---|---|---|---|---|---|
| 8 | List "my" dashboards (DQ) | `features/dashboards/ui/DashboardList.tsx` (`useMyDashboards`) | `GET /dashboards/my` | C | none | `tests/test_accessible_dashboard_filter.py` | — |
| 9 | Admin: list all dashboards (DQ) | `features/admin/ui/DashboardManagement.tsx` | `GET /dashboards/` (skip/limit ≤1000) | C | none | `tests/test_dashboards_api.py` | — |
| 10 | Create dashboard (BO) | `DashboardManagement.tsx` via `adminApi.createDashboard` (resolves layout by name first) | `POST /dashboards/` (`DashboardCreate`: name, description, layout_id, config) | C | none | `tests/test_dashboards_api.py` | — |
| 11 | Edit dashboard (BO) | `DashboardManagement.tsx` mutation → `adminApi.updateDashboard` | `PUT /dashboards/{id}` (resource-level access enforced) | C | none | `tests/test_dashboards_api.py` | — |
| 12 | Delete dashboard (BO) | `DashboardManagement.tsx` + `ConfirmDialog` | `DELETE /dashboards/{id}` (204) | C | none | `tests/test_dashboards_api.py` | — |
| 13 | Provision/refresh a packaged dashboard (BO) | UI: none (admin/API-driven by design) | `POST /dashboards/packages/{key}/preview` (diff) then `/apply`; guard `managed_dashboard_guard.py` blocks direct managed-field edits | C | none (a UI provisioning screen is not required for parity) | `tests/dashboard_packages/test_package_provisioning_api.py`, `test_package_lifecycle.py`, `test_package_managed_guards.py` | — |
| 14 | Distinguish managed vs legacy dashboard (DQ) | `features/dashboards/ui/DashboardView.tsx` discriminates on `config.package_binding` | `GET /dashboards/{id}` (binding in config) | C | none | `tests/test_dashboards_api.py` + FE tests `ManagedDashboardView.test.tsx` | — |

### 2.3 Graphs, layouts, filters, processing config

| # | Feature / UI action | Existing implementation | Programmatic interface | Parity | Required changes | Browserless verification | Priority |
|---|---|---|---|---|---|---|---|
| 15 | Create/list graphs for dashboard (BO/DQ) | Admin-created via API; consumed by view | `POST/GET /dashboards/{id}/graphs`; global `POST/GET /graphs/`, `GET/PUT/DELETE /graphs/{id}` | C | none | `tests/test_graphs.py`, `tests/test_graph_service.py` | — |
| 16 | Manage layouts (BO) | Admin API-driven | `POST/GET /layouts`, `GET/PUT/DELETE /layouts/{id}`; definition stored/served as-is | C | none | `tests/test_layouts.py`, `tests/test_layout_service.py` | — |
| 17 | Bind/unbind filters to dashboard (BO) | Admin API-driven | `POST/DELETE/GET /dashboards/{id}/filters` | C | none | `tests/test_dashboards_filters_api.py`, `tests/test_filter_persistence.py` | — |
| 18 | Configure processing (BO/DQ) | Admin (config drives parse/aggregate) | `GET/PUT/DELETE /processing-configs/{dashboard_id}` | C | none | `tests/test_processing_config_boundary.py` | — |

### 2.4 Viewing data, filters, charts

| # | Feature / UI action | Existing implementation | Programmatic interface | Parity | Required changes | Browserless verification | Priority |
|---|---|---|---|---|---|---|---|
| 19 | View legacy dashboard charts (DQ) | `UnmanagedDashboardView.tsx` → `useAggregatedData` | `GET /data/aggregated?dashboard_id[&graph_id]` → per-graph rows, metrics, dimensions, counts, truncation flags, stored config/layout | C | none | `tests/test_data_endpoint.py`, `tests/test_aggregated_read_path.py` | — |
| 20 | Apply/combine filters (legacy) (DQ) | `DashboardFilters.tsx` debounced → `handleFilterChange` → query refetch | same endpoint, `filters=<JSON>`; scalar = equality, list = membership union; unknown/incompatible values rejected 422 (`AggregatedFiltersRequest`, bounds in `models/data.py`) | C | none | `tests/test_filter_payload_bounds.py`, `tests/test_filter_values_consistency.py` | — |
| 21 | Discover filter options (legacy) (DQ) | `DashboardFilters.tsx` → `useFilterValues` | `GET /dashboards/{id}/filter-values?filter_name&skip&limit` → `FilterValuesResponse{filter_name, values, total_values}` | C | none | `tests/test_filter_values_consistency.py` | — |
| 22 | Filter state persistence across page loads (P) | `sessionStorage` in `UnmanagedDashboardView.tsx` | none (client-only presentation state) | C (by design) | none — the effective query is always re-derived from the API payload | FE unit tests `filter-persistence.test.tsx` | Low |
| 23 | View managed (Theiss) charts (DQ) | `managed/ManagedDashboardView.tsx` → `useManagedDashboardQuery` | `POST /dashboards/{id}/package-query` — charts, options, coverage, generation metadata; 409 generation/data-incompatibility handling | C | none | `tests/dashboard_packages/test_dashboard_query_api.py`, `test_dashboard_query_snapshot.py` | — |
| 24 | Global controls: measure, audience, category, advertisers, display brands, date interval, profile year, AWW threshold (DQ) | `managed/ManagedDashboardFilters.tsx` + context signature | same `package-query` body (`measure`, `audience`, `category`, `advertisers`, `display_brands`, `date_interval`, `profile_year`, `active_week_threshold`); folding/shares/AWW all server-side | C | none | `tests/dashboard_packages/test_dashboard_query_calculations.py` (worked examples) | — |
| 25 | Option discovery + paging + Select-all (managed) (DQ) | `ManagedDashboardFilters.tsx` + `enumerateAllOptionValues` | options-only `package-query` (`chart_ids: []`) with per-control `offset/limit`, `total_count`, validity sets; generation conflicts bounded-retried | C | none | `tests/dashboard_packages/test_dashboard_query_options.py` | — |
| 26 | Plotly trace/layout conversion (P) | `charts/chartConversion.ts`, `charts/managedChartConversion.ts` (+ `ChartRenderer`, `ManagedChartRenderer`) | pure functions — no API needed | C | none (already independently tested) | vitest `managedChartConversion.test.ts`, `ChartRenderer.test.tsx` | — |
| 27 | Truncated-data notice (SI) | `UnmanagedDashboardView.tsx` renders `returned_rows/total_rows` | server-supplied `rows_truncated`, `returned_rows`, `total_rows` per graph | C | none | `tests/test_aggregate_row_caps.py` | — |
| 28 | Table chart rendering & value formatting (P) | `charts/TableChart.tsx` (static, server order; absent-value markers) | data already queryable via #19/#23 | C | none | vitest `TableChart.test.tsx` | — |

### 2.5 Upload, ingestion, background processing

| # | Feature / UI action | Existing implementation | Programmatic interface | Parity | Required changes | Browserless verification | Priority |
|---|---|---|---|---|---|---|---|
| 29 | Single-file upload with mode (legacy/unmanaged) (BO) | `UploadModal.tsx` mode toggle → `uploadApi.uploadFile` | `POST /upload/{dashboard_id}?mode=OVERWRITE\|APPEND` → `UploadResponse{task_id,...}` (MIME sniffing, size streaming, per-user staging) | C | none | `tests/test_upload_api.py`, `tests/test_mime_*`, `tests/test_e2e_upload.py` | — |
| 30 | Multi-file batch upload (managed) (BO) | UI: **not shipped** — `UploadModal` still loops files sequentially and polls only the first log (GAP-1; Theiss B06) | `POST .../ingestion-batches` (declare members) → `PUT .../members/{member_id}` (stream) → `POST .../finalize` → period warning state → `POST .../load` (Load/Cancel, `BatchLoadRequest`) → poll `GET .../ingestion-batches/{batch_id}`; `POST .../cancel` | R (API complete, UI pending B06) | none for agents; UI convergence is B06's scope | `tests/dashboard_packages/test_batch_api.py`, `test_batch_preparation.py`, `test_batch_publication.py`, `test_batch_recovery.py` | High (B06) |
| 31 | Poll processing status/failure (SI) | `useProcessingStatus` 2s polling | `GET /upload/status/{task_id}` (status + `error_code` on failure), `GET /upload/result/{task_id}`; batch `BatchStatus` with member statuses/counts, `published_revision` | C | none | `tests/test_data_worker.py`, `test_upload_error_classification.py`, `test_processing_logs.py` | — |
| 32 | Load/Cancel confirmation on overlapping period (BO) | UI: pending B06 | finalize returns warnings state; `load` enforces confirmation; stale definitions/revisions rejected (generation guards) | R | none for agents | `tests/dashboard_packages/test_batch_api.py` (warning/confirmation cases) | High (B06) |
| 33 | Delete all data (clear) (BO) | UI: pending B06 | `DELETE /dashboards/{dashboard_id}/data` → `BatchClearResult` (data-only reset; epochs fence stale jobs) | R | none for agents | `tests/dashboard_packages/test_batch_api.py` | High (B06) |
| 34 | Admin processing logs w/ filters (DQ/SI) | `features/admin/ui/LogViewer.tsx` | `GET /admin/logs/` (dashboard_id, status_filter, date_from/to, skip/limit) + `GET /admin/logs/{id}` | C | none | `tests/test_processing_logs.py` | — |
| 35 | Report a client error (BO/SI) | `shared/components/ErrorBoundary.tsx` | `POST /client-errors` (204; bounded, truncated fields) | C | none | `tests/test_client_errors.py` | — |

> **Note (validation P1-01 → GAP-8):** the seven batch routes above (rows 30,
> 32, 33 plus the status/member/cancel paths) enforce authorization inside
> `IngestionBatchService` via `ManagedDashboardGuard.authorize`, not through
> route-level `Depends` gates, and are absent from
> `tests/test_dashboard_scope_access_sweep.py`'s `EXEMPT_OPERATIONS` register.
> Authorization **is** enforced — the gap is sweep auditability, closed as a
> mandatory Stage S4a prerequisite.

### 2.6 Users, administration, access control

| # | Feature / UI action | Existing implementation | Programmatic interface | Parity | Required changes | Browserless verification | Priority |
|---|---|---|---|---|---|---|---|
| 36 | Create/list/update/delete users (BO) | `features/admin/ui/UserManagement.tsx` via `adminApi` | `POST /users/`, `GET /users/`, `GET/PUT /users/{id}`, `DELETE /users/{id}`, `PATCH /admin/users/{id}/role`, `PATCH /admin/users/{id}/active` | C | none | `tests/test_users_api.py`, `tests/test_admin_user_management.py` | — |
| 37 | Reset user password / approve registration with temp password (BO) | `UserManagement.tsx`, `RegistrationRequests.tsx` + `ResetPasswordResultDialog.tsx` two-step retrieval | `POST /admin/users/{id}/reset-password` and approve → `CredentialIssuedResponse{retrieval_token,...}`; `POST /admin/temp-passwords{retrieval_token}` one-time retrieval (GET variant deprecated) | C | none | `tests/api/test_temp_password_retrieval.py`, `tests/test_registration_flow.py` | — |
| 38 | Reject registration request (BO) | `RegistrationRequests.tsx` | `POST /admin/registration-requests/{id}/reject` | C | none | `tests/test_registration_flow.py` | — |
| 39 | Grant/list/revoke dashboard access (BO) | `DashboardManagement.tsx` via `grantDashboardAccess` | `POST /dashboards/{id}/access` (`AccessGrant{user_id, permission view/edit/admin}`), `GET .../access`, `DELETE .../access/{user_id}` | C | none | `tests/test_dashboards_access_api.py`, `tests/test_dashboard_access.py`, `tests/test_access_grant_conflict.py` | — |
| 40 | Delete own account (BO) | Profile UI | `DELETE /users/me` | C | none | `tests/test_users_api.py` | — |
| 41 | Detect stale/crashed processing (SI) | Automatic reconciler (single lease holder) | `/health/detailed` reconciler component (status, lease_state, counters, last_success_at) | C | none | `tests/test_health.py` | — |
| 42 | Liveness/dependency probes (SI) | none (ops) | `GET /health` (nginx + Docker use it), admin `GET /health/detailed` | C | none | `tests/test_health.py` | — |

### 2.7 Presentation-only interactions (no parity obligation; listed for completeness)

| # | Interaction | Location | Status / rationale |
|---|---|---|---|
| 43 | DataGrid sorting, pagination, quick filter (admin grids, dashboard list) | `DashboardList.tsx`, `UserManagement.tsx`, `RegistrationRequests.tsx`, `LogViewer.tsx`, `DashboardManagement.tsx` (all client-side MUI DataGrid) | P — presentation over complete data lists; underlying queries covered by rows 8, 9, 34–37 |
| 44 | Filter panel debounce/Apply/Reset UX | `DashboardFilters.tsx` | P — every applied state becomes an API payload (row 20) |
| 45 | Toasts, `ConfirmDialog`, clipboard copy, short UUID display, date formatting | `useConfirmDialog.ts`, `shortUuid.ts`, `formatDate.ts` | P — pure presentation; utilities unit-tested |
| 46 | Protected route / role-based rendering | `ProtectedRoute.tsx`, `RoleBasedAccess.tsx` | P — server authorization is the security boundary; FE gating is cosmetic (verified by `tests/test_resource_access_control.py` server-side) |

**Matrix summary:** of the 42 operation rows — 41 classified BO/DQ/SI plus row 22, the
one presentation-classified client-state item retained for completeness —
**Complete 39 · Reverse gap (API ahead of UI, one B06 convergence) 3 (rows 30, 32, 33) · Missing 0**. Rows 43–46 enumerate further presentation-only interactions requiring no action. The only *agent-facing* capability gap found is batch rediscovery (GAP-6, deferred pending demonstrated need — Stage S6).

---

## 3. Proposed Target Architecture

The target is the current architecture, with the two access planes made explicit
and guarded; **no new layers or frameworks are introduced**:

```text
                 React UI (SPA, FSD)
                    |  axiosInstance (JWT, silent refresh)
                    v
             FastAPI REST API  ──── /openapi.json (non-prod tiers), RFC 7807 errors
                    |                    /health, /health/detailed
                    v
           Application Services  ──── CLI: python -m mkobi.dashboard_packages validate
           (dashboard_*, dashboard_query,
            ingestion_batch, aggregation,
            user/auth, processing_* services)
                    |
                    v
            Repository Layer ────── PostgreSQL (JSONB), Alembic
                    |                  Redis (rate limits, revocation,
                    v                  leases) ── RQ worker (batch processing)
             PostgreSQL

   Coding Agents / CI / API tests
        |  same JWT login, same RBAC, same rate limits
        |  httpx.AsyncClient (ASGITransport) in pytest, or any HTTP client
        v
   The SAME FastAPI REST API  ──> capability inventory (§6 S2)
        |                        └─ verification recipes + parity guards (§6 S3/S4)
        v
   The SAME Application Services
```

Key design decisions (and the alternatives rejected):

1. **Agents ride the REST API as first-class ordinary clients.** Rejected: a
   separate agent/MCP server, which would create a second authorization surface
   and duplicate business logic (Core Rules 6, 10). MCP/WebMCP remain **out of
   scope** — no verified requirement asks for them.
2. **Capability discovery via the existing OpenAPI contract** (`/openapi.json`,
   already gated out of production only) plus a curated, generated inventory
   artifact (S2). Rejected: full TS client codegen replacing the hand-maintained
   `api.types.ts` / `managedDashboard.types.ts` mirrors — a new build pipeline
   with weak demonstrated need; the inventory + drift guards achieve the parity
   guarantee more cheaply.
3. **Business logic stays in services** (already enforced by
   `tests/test_api_layering.py`); frontend keeps only pure presentation
   functions under vitest. No new abstraction seams.
4. **Verification uses the existing test gates.** `.\Makefile.ps1 test` /
   `test-select` (backend, container-hermetic), `.\Makefile.ps1 fe-test`
   (vitest), per-run isolated `bidb_test_<token>` databases. No new harness.
5. **Deliberate non-extensions** (§9 lists the full set): no admin CLI mirror,
   no direct DB access for agents (least-privilege `mkobi_app` role stays the
   only path), no production OpenAPI exposure, no server-side re-pagination of
   every list.

---

## 4. Browserless Verification Strategy

### 4.1 What agents can already do (all confirmed in §1–2)

- **Execute dashboard operations via HTTP:** login (`POST /auth/login`), create
  dashboard, provision package (`preview`/`apply` with diff), bind filters,
  graphs, layouts, processing config — all via the API with real JWTs.
- **Upload test datasets:** legacy one-file `POST /upload/{id}?mode=...` or the
  managed batch API (declare → stream members → finalize → load → poll). The
  per-user staging tree, MIME detection, size streaming limits, and the
  file-cleanup sweeper all run in tests today (`tests/test_e2e_upload.py`
  redirects `get_user_temp_dir` at a test-owned base).
- **Apply and combine filters and verify datasets:** `GET /data/aggregated`
  with JSON filters (equality/membership, payload-bounded, 422 on
  incompatible values) or `POST package-query` with the full managed context.
  Expected values are pre-computable because aggregation formulas are unit-
  tested against worked examples
  (`tests/dashboard_packages/test_dashboard_query_calculations.py`).
- **Test sorting and page windows:** chart ordering is decided server-side
  (aggregation-time `_apply_chart_sorting`, profile-row ordering in
  `DashboardQueryService`); data reads return explicit `returned_rows` /
  `total_rows` / `rows_truncated`, and option pages carry `offset/limit` +
  `total_count` + `validity`. Admin/log lists support `skip/limit` server-side.
- **Inspect graph data and aggregation results:** rows 19, 23 — flat typed
  rows with metric/dimension key lists; managed responses add coverage and
  generation metadata.
- **Trigger authorized processing and watch it:** rows 29–34; RQ is the sole
  executor; failure paths surface RFC 7807 codes (`error_code`) and structured
  batch failure detail; crashed jobs become observable via
  `/health/detailed`'s reconciler component and admin logs.
- **Verify permissions:** 403/404 dual-signal on dashboards, role gates, and
  resource-level guards are all covered in dedicated sweeps
  (`tests/test_dashboard_scope_access_sweep.py`,
  `tests/test_resource_access_control.py`) and reproducible by agents with
  viewer/editor/admin test accounts.
- **Validate contracts:** `tests/test_openapi.py`, error-format tests,
  error-code vocabulary guards, and `route_response_shapes` pin the wire
  contracts; parse responses with the OpenAPI schema.

### 4.2 Test-tier policy (existing, restated as the strategy)

1. **Tier 1 — service-level unit tests** with mocked repositories: business
   rules (auth, dashboard, graph, aggregation, batch math).
2. **Tier 2 — FastAPI integration tests** (`httpx.AsyncClient` over
   `ASGITransport`): auth, validation, response shapes, RFC 7807, RBAC, plus
   real-database API suites under `tests/dashboard_packages/` — the primary
   agent-mirror tier: an agent's plan reproduces exactly what these tests do.
3. **Tier 3 — direct API calls** against the dev stack (`.\Makefile.ps1 up`)
   or during a live session: authenticate, call, assert — for ad-hoc
   verification when the in-process tier is not enough.
4. **Tier 4 — front-end pure-function tests** (vitest) for presentation
   transforms that must remain independently testable (rows 26, 28, 45).
5. **Tier 5 — minimal browser E2E**, retained only for visual rendering,
   accessibility, keyboard interaction, and UI integration (the project's
   current practice: browser acceptance exists only as Theiss B05 visual
   acceptance and targeted FE interaction checks; plan 23 keeps that scope).

Agents use tiers 1–4 for **all business-logic verification**. Isolation and
safety are already provided: per-run databases (`bidb_test_<token>`), Redis
mocks, forced per-run `UPLOAD__TEMP_DIR`, and the test-database name gate
(`UnsafeTestDatabaseRecreationError`) that refuses to recreate non-test
databases. Agents must never pass a shared `MKOBI_TEST_RUN_ID` to concurrent
runs (documented foot-gun in `docs/06-backend/testing.md`).

### 4.3 Standard browserless verification commands (existing)

```powershell
.\Makefile.ps1 test-up                                  # test-db :5434, test-redis :6381
.\Makefile.ps1 test                                     # full backend gate (container)
.\Makefile.ps1 test-select -k test_dashboard_query -v  # forwarded verbatim to pytest
.\Makefile.ps1 lint ; .\Makefile.ps1 typecheck           # ruff + mypy
.\Makefile.ps1 fe-test ; .\Makefile.ps1 fe-lint         # vitest + eslint
uv run python -m mkobi.dashboard_packages validate theiss
```

`.\Makefile.ps1 check` runs the complete quality gate set. Host-side
`uv run pytest <module>` works for modules that do not import libmagic-dependent
code (`file_processing.py`); the canonical gate stays containerized.

### 4.4 Gaps this strategy closes

- A single map **capability → endpoint → test → command** (playbook, Stage S3)
  so agents stop re-deriving the verification path per task.
- Inventory drift guards (Stage S4) so "browserless-verifiable" stays true as
  the surface evolves.

---

## 5. Security and Reliability Posture (preserved, unchanged)

- **Agents authenticate exactly like users.** JWT (15-min access) + httpOnly
  refresh cookie (7-day); login returns `TokenWithUser`; `POST /auth/login/form`
  exists for form clients. No API keys, no service tokens, no bypasses are
  introduced by this plan.
- **Authorization parity is guaranteed by construction:** the same FastAPI
  dependency gates (`require_admin_role`, `require_dashboard_read|write|
  admin_access` in `src/mkobi/api/deps.py`) serve humans and agents; the managed
  query re-authorizes inside its Repeatable-Read snapshot; dashboard CRUD has
  resource-level checks; the 403/404 dual-signal prevents existence probing.
- **Auditability note (validation P1-01 → GAP-8):** the seven ingestion-batch
  routes authorize inside `IngestionBatchService.managed_target()` rather than
  via route-level `Depends`. Authorization is enforced before any mutation —
  no security reduction (validation §D.4) — but the dashboard-scope-access
  sweep does not yet account for this service-level pattern. Stage S4a's
  mandatory prerequisite closes the auditability gap: documented
  `EXEMPT_OPERATIONS` entries by default (per validation directive H.1);
  route-level `Depends` gates only if separately approved.
- **Rate limiting applies to agents.** Dual-bound per-peer/per-identifier
  limits (login 5/300s per identifier; refresh 10/300s; register-request 3/h)
  — an agent that hammers auth surfaces locks itself out like any client; the
  playbook documents retry/backoff expectations and the fail-closed limiter
  posture.
- **Destructive operations stay explicitly authorized and structured:**
  dashboard delete, user delete/deactivate, password reset (rotates sessions),
  registration reject, and `DELETE /dashboards/{id}/data` (data-only clear with
  stale-job fencing) all require admin or owner-level permissions and return
  typed results; batch loading requires an explicit confirmation step after the
  period warning.
- **No secret or DB exposure.** Agents never receive DB credentials; the
  least-privilege `mkobi_app` role is the only application path; admin DB roles
  are migration-only. Production credential enforcement (`CHANGE_ME_*`
  refusal), `_FILE` secrets, Redis-backed token revocation, and retrieval-token
  temp-password handling are untouched.
- **Reliability notes for agents:** idempotency is provided where the design
  already guarantees it (batch upsert-merge before publication, atomic
  publication, `reset_epoch`/generation fencing against stale jobs, advisory
  locks for migrations). Concurrent publications are serialized under the
  dashboard coordination boundary; package-query answers 409 with a distinct
  code for generation conflicts so clients rebind rather than loop. No new
  concurrency mechanism is proposed.
- **Auditability:** processing logs (uploader, dashboard, status, finished_at,
  error code) plus structured logging remain the audit trail; agent operations
  already produce log lines identical in shape to user operations.

---

## 6. Incremental Migration Roadmap

Ordering rationale: S1–S3 are documentation-only, independent, unblock agents
immediately, and carry zero runtime risk — per validation §H they may start
before P1-01 is resolved. S4 adds test-only guards and is **blocked on the
mandatory P1-01 prerequisite** (batch routes in the dashboard-scope-access
sweep; validation C-01/F.2 lists it as a missing prerequisite). S5 is a
coordination block owned by an in-flight plan. S6 is optional and gated
(validation C-07: keep deferred). Nothing here rewrites code, alters schemas,
or changes public behavior.

### Stage S1 — Repair the agent entry points

1. **Objective.** Make the repo's self-describing entry points true so a fresh
   coding agent lands on valid, current instructions.
2. **Verified problems solved.** GAP-2: `AGENTS.md` "Key links" reference
   `.ai/structure/map.md` and `.ai/structure/**`, which do not exist;
   `.ai/context/commands.md` demands the nonexistent
   `.ai/builders/build.bat`. The current truth lives in `docs/STRUCT.md`,
   `docs/SPEC.md`, `.kilo/rules/commands.md`, `docs/06-backend/testing.md`.
3. **Files affected.** `AGENTS.md` (link list only), `.ai/context/commands.md`
   (whole file — it predates `Makefile.ps1` and Docker-folder restructure; its
   raw `docker compose -f docker/...` guidance without `-p` project names and
   its `build.bat` ritual are stale). Optionally a one-line pointer in
   `docs/README.md`. No source code.
4. **Exact changes.**
   - Replace the missing `.ai/structure` links with existing anchors:
     `docs/STRUCT.md`, `docs/SPEC.md`, `.ai/context/commands.md` (after fix),
     `docs/00-overview/doc-maintenance-rules.md`.
   - Rewrite `.ai/context/commands.md` to mirror the current canonical targets
     (`.\Makefile.ps1` table from `.kilo/rules/commands.md`). Per validation
     C-02/P2-02 the rewrite must, explicitly: **(a)** delete the `build.bat`
     mandate (current lines 80–81); **(b)** replace **every** raw
     `docker compose -f docker/...` command (current lines 28–35 and the
     test-table rows) with `.\Makefile.ps1` targets, which already carry the
     explicit `-p mkobi` / `-p mkobi-test` project names — no raw compose
     invocation remains in the file; **(c)** verify every referenced local
     path exists in the checkout.
   - Conform to `docs/00-overview/doc-maintenance-rules.md` (read-first rule
     for doc changes). Keep the still-true DB/test tips (per-run
     `bidb_test_<token>` naming, port/password table, `MKOBI_TEST_RUN_ID`
     foot-gun note).
5. **API contracts.** None.
6. **Tests.** None required; optional cheap guard in S4 (a pytest asserting the
   local paths referenced by `AGENTS.md` exist — 20 lines, prevents recurrence).
7. **Dependencies.** None.
8. **Risks/compat.** None — documentation only.
9. **Rollback.** `git revert` of the doc commit.
10. **Acceptance criteria.**
    - Every local path linked from `AGENTS.md` and `.ai/context/commands.md`
      exists in the checkout.
    - Commands documented for backend/frontend testing match `Makefile.ps1`
      targets verbatim.
    - No `build.bat` reference and no raw `docker compose` invocation remain
      anywhere in `.ai/context/commands.md` (validation C-02).
    - A fresh agent session can go from `AGENTS.md` → structure → commands →
      running `.\Makefile.ps1 test-up` with zero dead ends.

Per validation F.4, tasks T1.1 and T1.2 ship as **one atomic PR**: the linked
entry points and the command text must change together so they cannot drift
apart between reviews.

### Stage S2 — Machine-readable API capability inventory

1. **Objective.** One generated+curated artifact enumerating every capability:
   endpoint, HTTP method, auth/role/permission gate, request/response models,
   classification (BO/DQ/SI/P), and the pytest module that verifies it.
2. **Verified problems solved.** GAP-3 (first half): agents must hand-audit 22
   route modules and 100+ test modules to learn what is callable and gated how;
   the OpenAPI schema alone carries no RBAC classification or test mapping.
3. **Files affected (new).** `docs/99-reference/api-capability-inventory.md`
   (curated human/machine-readable tables generated from the routers) and, if
   the drift guard (S4a) is approved, a committed compact
   `.ai/context/api-inventory.json` (route → {tags, auth dependency, response
   model}) produced by a documented one-liner (FastAPI `app.openapi()` dump via
   the same path `tests/test_openapi.py` uses). No production package changes:
   generation is a dev-side command documented in the playbook, not shipped
   runtime code.
4. **Exact changes.** Build the inventory from `create_app()`'s mounted routers
   and each route's dependency declarations (`require_admin_role`,
   `require_dashboard_*` in `src/mkobi/api/deps.py`), matching the tables in §1
   of this plan and the parity matrix in §2. For each row add "verified by"
   links into `tests/` (matrix rows 1–42 already carry these). Per validation
   §C.4, the inventory must also annotate: (MG-1) package-lifecycle
   provisioning and global graphs CRUD as **API-only admin surfaces by
   design** (no UI consumer — distinct from "missing"); (MG-2) the routing
   asymmetry that admin user creation lives at `POST /users/` (shared with
   the self-service path) while other admin user operations live under
   `/admin/users/{id}/*` — existing design, recorded to preempt false
   "gap" findings by future audits.
5. **API contracts.** None (describes existing contracts).
6. **Tests.** Optional S4a guard (next stage).
7. **Dependencies.** S1 (entry points must be correct so the inventory is
   linked as the canonical reference).
8. **Risks/compat.** Doc rot if the surface evolves without inventory updates —
   mitigated by the generator command + S4a guard; English-only rule applies.
9. **Rollback.** Delete the artifact commit.
10. **Acceptance criteria.**
    - 100% of mounted routes from `create_app()` appear in the inventory with
      method, path, response model, and auth classification.
    - The `"verified by"` column resolves to real pytest node paths.
    - Inventory generation is a single documented command run before commit
      (per doc-maintenance rules).

### Stage S3 — Browserless agent verification playbook

1. **Objective.** Recipe-style doc that lets an agent execute and verify each
   capability without any exploration: credentials bootstrap, auth, dashboard
   lifecycle, provisioning, upload (legacy + batch with Load/Cancel), filter
   combinations, chart assertions against worked numeric examples, permission
   probes (403 as viewer across surfaces), state inspection (status endpoints,
   logs, `/health/detailed`), clear-data, and cleanup — mirroring Phase 4 of the
   governing task.
2. **Verified problems solved.** GAP-3 (second half): knowledge of the
   verification path lives in test files nobody points to; each agent currently
   rediscovers fixtures, run-token DBs, rate-limit budgets, and the CLi.
3. **Files affected (new).** `docs/99-reference/agent-verification-playbook.md`
   (or `.ai/context/` per workspace-cleanliness rule 17 — final location decided
   at review; default: docs/99-reference with link from AGENTS.md).
4. **Exact changes.** One recipe per capability group (~12 recipes), each with:
   environment preconditions (`test-up`), identity bootstrap (create disposable
   test users via `POST /users/` — never reuse the bootstrap admin in a shared
   dev stack), exact HTTP calls with JSON bodies, expected status codes and
   RFC 7807 failure codes, and the twin pytest module(s) proving the pathway
   (per §2 matrix). Include the agent-side rules distilled from §4–5: identical
   RBAC, rate-limit backoff, never share `MKOBI_TEST_RUN_ID`, temp-data
   cleanup, libmagic host-run limitation, no direct DB access.
5. **API contracts.** None.
6. **Tests.** None new; existing suites are normative references.
7. **Dependencies.** S2 (recipes link to the inventory), S1 (linked entry).
8. **Risks/compat.** Recipe drift vs. endpoint change — mitigated by S4a guard
   and doc-maintenance rules.
9. **Rollback.** Delete the doc commit.
10. **Acceptance criteria.** Recipes cover all 10 attention areas of the
    governing task; the recipe's request examples were validated by hand against
    the live dev API once (one-time smoke, test stack only); AGENTS.md links it.

### Stage S4 — Parity drift guards (tests only; S4a blocked on P1-01)

Sub-stage **S4a (Medium)**; **S4b (Low)** only if the playbook reveals an
unchained gap. Neither touches production code. S4a **cannot begin until the
mandatory P1-01 prerequisite below is resolved** (validation C-01/F.1/F.2).

**P1-01 prerequisite (mandatory — validation P1-01/C-01, gap GAP-8):
represent the ingestion-batch routes in the dashboard-scope-access sweep.**

The seven batch routes authorize inside `IngestionBatchService.managed_target()`
(GAP-8) and are absent from `EXEMPT_OPERATIONS` in
`tests/test_dashboard_scope_access_sweep.py` (the register currently holds only
`GET /dashboards/{id}` and `POST /upload/{id}`). Before any S4a guard ships:

1. **First, establish current state** (unverified, §8.2/C-10): run
   `.\Makefile.ps1 test-select tests/test_dashboard_scope_access_sweep.py -v`
   and record whether the sweep passes or fails against the batch routes.
2. **Default resolution — exemption with documentation** (validation directive
   H.1): add the seven batch-route `(path, method)` pairs to
   `EXEMPT_OPERATIONS`, **each entry citing its enforcement site**
   (`IngestionBatchService.managed_target()` →
   `ManagedDashboardGuard.authorize(db, dashboard_id,
   DashboardPermission.EDIT, required=True)`) **and the refusing-side
   evidence** (permission-denial cases in
   `tests/dashboard_packages/test_batch_api.py`). This documents reality with
   zero runtime risk and keeps this plan's no-behavior-change constraint
   intact. **No bulk or automatic exemptions**: every future exemption entry
   carries its own citation.
3. **Alternative — route-level `Depends` gates**
   (`require_dashboard_write_access` / `require_dashboard_admin_access` per
   route, matching the service's own gate choice): architecturally valid, but
   it modifies route files, so it requires separate explicit approval outside
   this plan's default scope; if chosen, the service **keeps** its internal
   authorize call (defense in depth).

The chosen resolution (validation F.5 blocking decision) is recorded by the
coordinator before S4a implementation begins; **the sweep must be green before
S4a guards are meaningful**.

**S4a — inventory/route-link meta-guards.**
1. **Objective.** Make parity regressions fail CI instead of hide.
2. **Verified problems solved.** Drift already happened once in this repo's
   history (orphaned global `/filters` CRUD removed by hand,
   `routes/filters.py` placeholder) and its cost was manual discovery; the
   cross-language prefix parity test guarding `app.py`'s `API_PREFIX` against
   the frontend env config (CFG-113, `frontend/src/shared/config/env.test.ts`)
   shows this repo already pays for guards on exactly this failure class.
   The GAP-8 sweep under-representation is the second observed instance.
3. **Files affected (tests only + the P1-01 sweep fix above).**
   - `tests/test_dashboard_scope_access_sweep.py`: the P1-01 resolution
     (documented `EXEMPT_OPERATIONS` entries by default).
   - `tests/test_agent_entry_documentation.py`: asserts paths referenced by
     `AGENTS.md` / `.ai/context/commands.md` exist; asserts inventory covers
     every mounted route (iterate `app.routes`, compare against the committed
     inventory JSON; the same technique used by `test_router_declarations.py`
     and CFG-113 parity test precedents).
4. **Exact changes.** Test additions; committed inventory JSON from S2; no
   runtime code.
5. **API contracts.** None.
6. **Tests.** The guards are themselves tests; they run inside
   `.\Makefile.ps1 test`.
7. **Dependencies.** S2; S1; **P1-01 resolution (mandatory — validation
   C-01/F.2 lists it as a missing prerequisite)**.
8. **Risks.** Guard brittleness (renamed routes require inventory regeneration —
   that is the point); false confidence if inventory is hand-edited to satisfy
   the guard — mitigate by requiring regeneration via the documented command;
   exemption entries masking a future batch-like route that lacks
   service-level auth — mitigated by the per-entry enforcement-site citation
   and refusing-test reference required in the P1-01 block (no bulk/auto
   exemptions).
9. **Rollback.** Remove the test files (and, if the alternative route-gate
   option was taken, its route changes in their own separate commit).
10. **Acceptance criteria.** Adding (or renaming) a route without updating the
    inventory fails the suite; the dashboard-scope-access sweep is green with
    the seven batch routes represented per the recorded P1-01 decision
    (documented exemptions or explicit gates); `.\Makefile.ps1 test` green.

**T4.2 — FE URL-literal guard: DEFERRED** (validation C-03/F.4). The backend
guard T4.1 is sufficient for drift detection, and every frontend call flows
through the single `axiosInstance`, so the FE guard duplicates T4.1's purpose
with added complexity. It is **not part of the S4a delivery**. If frontend
drift is ever demonstrated after T4.1 ships and the guard is then explicitly
re-approved, its matching rules are: literals are **relative** paths
(`axiosInstance` carries `baseURL: '/api/v1'`, so compare against inventory
paths with the shared prefix stripped); parameterized paths must be normalized
to route templates (`/dashboards/${id}` → `/dashboards/{dashboard_id}`)
before comparison.

**S4b — consolidated agent scenario test (only if S3 finds an unchained flow).**
A single pytest module walking the canonical chain (login → provision theiss →
batch upload → finalize → load → poll → package-query assert → clear) with
disposable identities. Must reuse `tests/dashboard_packages/conftest.py` and
`query_fixtures.py`; it must not re-implement fixtures, or it will be rejected
as duplication (Core Rule 6/constraints). Skip if `test_batch_api.py` +
`test_dashboard_query_api.py` already chain auth through clear (that finding is
part of S3's evidence collection).

### Stage S5 — Converge the upload UI onto the batch API (coordination block)

1. **Objective.** Close GAP-1 so the human UI and agents exercise the *same*
   multi-file ingestion operation for managed dashboards.
2. **Verified problems solved.** GAP-1: sequential per-file legacy jobs with
   first-log-only polling (`UploadModal.tsx` line 59) is the exact defect the
   Theiss spec §"Upload and publication workflow" called out and the reason
   batch endpoints exist.
3. **Files affected.** As planned by block B06 in
   [23-theiss-dashboard-implementation-execution.md](23-theiss-dashboard-implementation-execution.md):
   `frontend/src/features/upload/**` (batch driver UI), managed invalidation
   seams (`dashboardApi.ts` already exposes `invalidateManagedCharts` /
   `invalidateManagedOptions` prepared for publication/reset), plus the
   plan-23 task graph's B-controller/QA chain. **No backend work is required
   for parity**; the seven batch routes are already shipped (§1.1) and their
   tests green.
4. **Exact changes.** UI-only convergence, as specced by plan 23's B06:
   create batch with declared members (client filenames as declared text only),
   stream members, finalize (single logical operation / truthful per-file progress via
   `BatchStatus` members), period warning Load/Cancel mapped from finalize/load,
   cancel, and the separate `Delete all data` action mapped to
   `DELETE /dashboards/{id}/data`. The legacy `POST /upload/{dashboard_id}`
   remains for unmanaged dashboards (both are API-complete; the UI will now use
   each where appropriate).
5. **API contracts.** None new — UI consumes the existing batch API as a client.
6. **Tests.** Owned by B06 per plan 23: FE interaction tests mapping UI events
   onto exact batch endpoints (asserting URL/method bodies, as the repo's FE
   tests already do for package-query in `ManagedDashboardView.test.tsx` —
   those patterns are the requested UI↔API parity verification style).
7. **Dependencies.** B05 repair acceptance, per plan 23's task graph (B06 is
   explicitly "Blocked on repaired B05 acceptance").
8. **Risks/compat.** Owned by plan 23 (lifecycle confirmed by that plan; B04/B05
   acceptance gates already recorded post-repair).
9. **Rollback.** Per implementing plan (feature-revert; the API surface is
   untouched by UI work).
10. **Acceptance criteria.** UploadModal drives the batch API with zero
    dedicated endpoints; a viewer sees 403s in the UI exactly as an agent
    would; parity assertion tests (frontend) prove the UI emits exactly the
    documented/canned batch endpoint sequence.

### Stage S6 — Batch enumeration route (OPTIONAL, GATED — do not implement without approval)

1. **Objective.** Allow a dashboard-scoped actor to list its ingestion batches
   (id, status, created, revision) rather than only address them by remembered
   UUID.
2. **Verified problems being solved.** GAP-6: `GET
   /dashboards/{did}/ingestion-batches/{batch_id}` is today the only status
   route (route file confirmed); the frontend does not need enumeration to
   finish B06 (it holds its own batch id), and agents can audit via
   `/admin/logs`. **No verified consumer currently needs this**
   → deferral, not implementation, is the plan's position.
3. **Files that would be affected if approved.**
   `src/mkobi/api/routes/ingestion_batches.py`,
   `src/mkobi/services/ingestion_batch_service.py`, a repository method
   (`ingestion_batch_repo` already exists per service wiring),
   `src/mkobi/models/ingestion_batch.py` (list response model),
   `tests/dashboard_packages/test_batch_api.py`.
4. **Exact changes if approved.** One read-only path
   `GET /dashboards/{dashboard_id}/ingestion-batches?status&skip&limit`
   authenticated with the same dashboard-level permission gate the existing
   batch member routes already enforce (re-read
   `src/mkobi/services/ingestion_batch_service.py` at implementation time and
   match its gate exactly); sorted by creation DESC; reuses
   `IngestionBatchStatus`.
5. **API contracts.** Additive, response-model-typed; no schema migration
   expected (reads existing batch rows); consult the batch repository schema at
   implementation time to confirm.
6. **Tests if approved.** API tests: pagination bounds, permission denial
   (viewer), cross-dashboard isolation, status filter; mirror the existing
   `test_collection_route_bounds.py` conventions.
7. **Dependencies.** Explicit user approval + verified need (from B06 reviews
   or agent workflows hitting the blind spot twice).
8. **Risks.** Minor new public surface; mitigated by paging caps and the
   existing collection-bound conventions.
9. **Rollback.** Remove route + service method + associated tests in one commit.
10. **Acceptance criteria.** A dropped batch id no longer strands monitoring
    for an authorized dashboard editor; no other route behavior changed.

---

## 7. Implementation Task Breakdown

Tasks sized for a coding agent; all are docs/tests unless marked otherwise.
Verification commands are given where fixed by the repo.

| Task | Stage | Scope & files | Required changes | Acceptance criteria | Verification |
|---|---|---|---|---|---|
| **T1.1** | S1 — one atomic PR with T1.2 (validation F.4) | `AGENTS.md` | Fix "Key links" to existing artifacts (`docs/STRUCT.md`, `docs/SPEC.md`, `.ai/context/commands.md`, `docs/00-overview/doc-maintenance-rules.md`); drop `.ai/structure*` | All referenced local paths exist | `Test-Path` spot check; S4a guard (later) |
| **T1.2** | S1 — one atomic PR with T1.1 | `.ai/context/commands.md` | Full rewrite per validation C-02: (a) delete the `build.bat` mandate (current lines 80–81); (b) replace **all** raw `docker compose -f docker/...` commands (current lines 28–35 and the test table) with `.\Makefile.ps1` targets (`-p mkobi` / `-p mkobi-test` built in) — zero raw compose invocations left; (c) verify every referenced local path exists; keep the still-current DB/test tips | Zero `build.bat` / raw-compose remnants; commands match `.kilo/rules/commands.md` verbatim for shared targets | Manual diff; link check |
| **T2.1** | S2 | `docs/99-reference/api-capability-inventory.md` (+ `.ai/context/api-inventory.json` for the S4a guard) | Generate from `create_app()` + `api/deps.py`; include method, path, auth gate, response model, classification, "verified by" tests (source: §1.1/§2 tables); annotate API-only surfaces (MG-1: package provisioning, global graphs CRUD) and the `POST /users/` admin-creation routing asymmetry (MG-2) as by-design | 100% coverage of mounted routes; every test path resolves; MG-1/MG-2 annotated | Manual count vs. route list; S4a guard |
| **T3.1** | S3 | `docs/99-reference/agent-verification-playbook.md` | ~12 recipes covering auth, user admin, dashboard CRUD, provisioning, filters/options, managed queries, legacy upload, batch upload (Load/Cancel), status/logs/health, clear-data, permission negatives, cleanup rules (per §4.2 rules for agents) | A new agent can execute each recipe end-to-end against the test/dev stack; requested examples validated once | One-time live smoke on `test-up` stack, documented in task report |
| **T4.0** | S4a prerequisite — **blocks T4.1** (validation C-01) | `tests/test_dashboard_scope_access_sweep.py` | (1) Run the sweep and record its current pass/fail state on the seven batch routes (§8.2/C-10); (2) add the seven `(path, method)` pairs to `EXEMPT_OPERATIONS`, each citing its enforcement site (`IngestionBatchService.managed_target()` → `ManagedDashboardGuard.authorize`) and the refusing tests (`tests/dashboard_packages/test_batch_api.py`); route-level `Depends` gates only if separately approved | Sweep green with the batch routes represented; the P1-01 resolution decision recorded by the coordinator (validation F.5) | `.\Makefile.ps1 test-select tests/test_dashboard_scope_access_sweep.py -v` |
| **T4.1** | S4a (after T4.0) | `tests/test_agent_entry_documentation.py` | File-existence assertions for paths referenced by AGENTS.md/commands.md; inventory-coverage assertion over `app.routes` | New/renamed route without inventory update fails the suite; missing doc paths fail | `.\Makefile.ps1 test-select -k agent_entry` |
| **T4.2** | S4a — **DEFERRED** (validation C-03/F.4) | FE vitest guard under `frontend/src/shared/api/__tests__/` | Not shipped. Revisit only on demonstrated frontend drift after T4.1, using the matching rules recorded in Stage S4 (relative literals, `/api/v1` prefix stripped, `${id}` interpolation normalized to route templates) | n/a while deferred | n/a |
| **T4.3** | S4b (conditional; kept conditional per validation F.4) | `tests/agent_parity_scenarios.py` | ONLY if S3 finds a chain not covered end-to-end: scenario test reusing existing fixtures/logins; else RETIRED | Single-agent flow covers login→provision→batch→query→clear | `test-select -k agent_parity` |
| **T5.x** | S5 | Owned by plan 23 / Theiss B06 | UI convergence tasks as defined there; tracked here for the **approval-relevant scope rule**: this plan's reviewers must confirm no separate agent-side upload paths are invented in parallel | UploadModal drives batch API; FE parity tests assert endpoint sequence | QE26 of plan-23 B06; FE tests |

Splitting rule honored (per system instructions to keep tasks atomic, semantic
and dependency-safe): S-stages isolate doc-only vs test-only vs UI-convergence,
separate semantic targeting (documents as appendixes to the modules they
describe, tests as named tests not line numbers), and each is
independent — except as explicitly marked (S4 → S1+S2+**T4.0/P1-01** per
validation C-01/F.1; S5 → B05 acceptance). T1.1+T1.2 are deliberately combined
into one atomic PR (validation F.4). Global note: all Stage S1–S4 tasks are
English-only, marked for placement by the repo's doc-maintenance rules; no
migration of tests' formats is involved.

---

## 8. Testing Strategy (Stage-level summary of §4 + verification of the stages themselves)

Verification ladder for each Stage, minimal but sufficient:

1. **S1 (docs):** existence checks (manual or one-liner `Test-Path`); no runtime.
2. **S2 (inventory):** count routes in `create_app()` vs inventory rows; every
   test path bibliographically resolves.
3. **S3 (playbook):** treat the playbook itself as a test fixture — validate
   each recipe once on the live test stack (login via `POST /auth/login` with a
   disposable user, expected 2xx or documented 4xx, exact bodies). One-time
   evidence goes into the PR/task result notes. No remaining fix needed unless
   the recipes reveal a live contract mismatch — any such mismatch is
   **redirected to a dedicated defect task**, never fixed by editing tests in
   the doc PR.
4. **S4 (meta-guards):** the guards are self-verified by running the gates
   after intentionally mutating one route name in a scratch branch (temporary
   change, rolled back before commit; only for local validation).
5. **S5 (UI convergence):** verify per plan-23 B06 conventions; report against
   the frontend tests asserting endpoint sequences.
6. **All stages:** final gate — `.\Makefile.ps1 test`, `. lint`, `. typecheck`,
   `. fe-lint`, `. fe-test` are green before completion signoff (for stages
   that change code at all — only S4/S5 need lint gates; S1–S3 are
   doc/lint-free Markdown).

**Environment and data isolation for verification runs:** use only the test
stack (`test-up`, ports 5434/6381); each pytest run creates **its own**
`bidb_test_<token>` drop-after database; never reuse a bootstrap admin in a
stack another process may inspect; cell tests never need live dev data;
browser-required checks stay limited to visual/a11y per existing acceptance
processes.

### 8.1 Ratios kept (Anti-overengineering guardrails)

Verification effort is proportionate to change risk: S1–S3 ship zero new tests;
S4 adds meta-tests for a failure class this repo **already observed and paid
real cost for** (the removed orphan `/filters` CRUD; drift is why the CFG-113
prefix parity test exists); S5 adds contract-parity tests along existing repo
patterns; S6 (optional) adds standard bounded-route tests.

### 8.2 Unverified assumptions carried in this plan's inputs, and non-goals re-asserted

For honesty to reviewers (and to bound compliant implementation), the
following remain **not verified at planning time** (speculative additions are
out of scope):

- Whether `tests/test_dashboard_scope_access_sweep.py` currently passes or
  fails on the seven ingestion-batch routes — they authorize inside
  `IngestionBatchService` and are absent from `EXEMPT_OPERATIONS` (validation
  P1-01/C-10; gap GAP-8). This directly affects S4a readiness and is T4.0's
  first action.
- Exact pagination shape of `GET /admin/registration-requests` (maintained as
  DQ row 38 client-side; agent-usable either way; not pursued).
- Whether `tests/dashboard_packages/test_batch_api.py` already chains
  auth→provision→batch→query→clear within one test (decides T4.3's execution or
  retirement).
- Full per-field OpenAPI output of every route (inventory generation must dump
  and diff the schema during S2 implementation).

---

## 9. Risks and Non-Goals

### 9.1 Compatibility and execution risks

| Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|
| Doc artifacts rot as the API evolves | High (doc-only stages) | Medium | Regeneration command + S4a CI guards + doc-maintenance rules |
| Upload-S3/S4 tools accidentally exclude a router in inventory generation | Medium | Medium | S4a coverage assertion cross-counts `app.routes` with inventory |
| S5 blocked indefinitely by B05 acceptance (plan 23) | Medium | Low for agents (API already usable) | No agent-facing deliverable depends on S5; record status in each stage report |
| S4a guard mis-fires during routine refactors | Low | Low | Guard failure is a one-line instruction (regenerate inventory) |
| Sweep exemptions (P1-01 default resolution) mask a future batch-like route that lacks service-level authorization | Low | High | Every `EXEMPT_OPERATIONS` entry cites its enforcement site + refusing test; no bulk/auto exemptions; T4.1's inventory guard still counts every mounted route |
| Duplicate upload paths risk (UI implements its own multi-file logic while agents use batch API) | Low (B06 already anchored on the batch API) | Medium | S5 acceptance explicitly requires UI↔API parity tests |
| Adding S6 (batch enum route) pulls performance-surface concerns into a test-crud module under active in-flight work | Low (deferred by default) | Medium | S6 stays gated on explicit approval after B06 lands |

### 9.2 Non-goals (explicit)

- **No MCP/WebMCP server** in this migration — nothing in the verified findings
  requires a dedicated agent protocol; REST + OpenAPI + recipes are sufficient.
- **No CLI mirroring the admin API** — the existing targets are docs+runbooks only;
  an admin CLI would duplicate the API layer without a demonstrated need.
- **No OpenAPI-driven TS codegen pipeline** — the hand-maintained mirrors in
  `api.types.ts` / `managedDashboard.types.ts` remain the pattern; replaced only
  if a future measured need arises.
- **No server-side pagination for every list endpoint** — admin grids remain
  client-side MUI DataGrid; the underlying collections are bounded and
  agent-usable.
- **No relaxation of authorization/security for automation** (no service tokens,
  no IP-based bypasses, no per-agent rate-limit changes, no direct DB access).
- **No OpenAPI exposure in production tiers** — deliberate gating stays.
- **No change to managed/unmanaged view split, RQ/task queue, layout free-form
  `definition`, APPEND upsert semantics, filter binding design, or any existing
  public API behavior.**
- **Session filter persistence (sessionStorage), toasts, dialogs, Plotly
  presentation layers stay UI-only** (they are presentational and their data
  flows are already API-driven).
- **No data migrations, schema changes, or new environment knobs across
  S1–S5** (S6, if ever approved, targets only reads of existing rows and needs
  explicit migration review at that time).

### 9.3 Security review note

All stages are parity-positive or neutral for security posture: S1–S4
docs/tests only; S5 UI-only; S6 adds authenticated, permission-gated
read-only candidates. Agents gain nothing not already available to a human with
the same role; humans gain a UI that exercises agents' access paths.

---

## 10. Definition of Done (Agent-First compliance)

The project is Agent-First compliant when **all** of the following are
measurably true in one integration report (as a final verification task)
approved by the coordinator:

1. **Operation coverage.** For every row classified BO/DQ/SI in the §2 matrix
   (41 rows today — see the §2 matrix summary), there exists a documented,
   verified programmatic interface, and the inventory (S2) enumerates the
   implementing endpoint. Agents can complete the canonical flows:
   authenticate, manage users/access, provision, upload (legacy + batch),
   query/fold/filter charts, inspect status, clear, and read logs/health —
   none of which involve a browser.
2. **State observability.** Every long-running or asynchronous operation
   (upload, batch members/publication/recovery, reconciliation) is inspectable
   through typed, documented endpoints (`ProcessingStatusResponse`,
   `ProcessingResult`, `BatchStatus`, `/health/detailed`) with all statuses
   expressible as enums (per StrEnum rule).
3. **Authorization parity.** Agents authenticate with real JWTs; all 403
   unauthorized probes (viewer role enumerated across protected endpoints) and
   all rate-limit 429 budgets observed identical for a scripted client as for a
   human API session; no skipped auth path added, no audit difference between
   agent and user actions.
4. **Browserless functional test coverage.** The recipe set (S3) satisfies
   Phase 4 of the governing task, and each recipe either executes as written
   during its live smoke validation or names the existing pytest module that
   proves the intended behavior — all runnable with the two canonical commands
   (backend `test`, frontend `fe-test`). Browser UI checks remain only for
   visual/accessibility/interaction acceptance (existing split maintained).
5. **Parity drift guards.** S4a guards ship green: a renames-or-adds-route
   change without inventory update fails CI. The dashboard-scope-access sweep
   is green with the seven ingestion-batch routes represented — documented
   `EXEMPT_OPERATIONS` entries citing `IngestionBatchService.managed_target()`
   (default resolution, validation H.1) or explicitly approved route-level
   `Depends` gates — with the P1-01 decision recorded (validation C-01). The
   deferred FE URL-literal guard (T4.2) is explicitly **not** required.
6. **Agent entry points.** AGENTS.md and `.ai/context/commands.md` contain zero
   dead paths, verified by the S4a guard run in CI, and link to the inventory
   and playbook.
7. **Zero scope-creep ledger.** No public API behavior changes outside the
   explicitly approved exception list (S6 if approved); no schema migrations;
   no new runtime dependencies or frameworks; lint/typecheck/test gates all
   green; compliance confirmed via `.\Makefile.ps1 test` and `.\Makefile.ps1 check`.
8. **Parallel-plan coherence.** Plan 23's B06 completion (S5) is recorded as
   the moment human-UI and agent ingestion paths converge on the identical
   batch contract — verified by the FE endpoint-sequence assertions — with
   the recorded API never having branched to serve agents separately.

---

## 11. Prioritized Implementation Checklist

Order is start-to-finish sequencing as shipped; each item is a reviewable,
independent PR/task unit. Checkbox order = recommended execution order.

```markdown
- [ ] P1 · S1/T1    One atomic PR (validation F.4 combines T1.1+T1.2):       [docs only; may start
      fix AGENTS.md key links + full .ai/context/commands.md rewrite          immediately — zero
      (C-02 scope: no build.bat mandate, zero raw docker compose,             runtime risk]
      Makefile.ps1 targets only, every referenced path verified to exist)
- [ ] P1 · S2/T2.1  Generate + commit API capability inventory (+ JSON form;  [docs + dev command;
      annotate API-only surfaces and MG-1/MG-2 asymmetries as by-design)     may start immediately]
- [ ] P1 · S3/T3.1  Write agent verification playbook; run + record          [docs + one-time smoke;
      live validation of each recipe on the test stack                        may start immediately]
- [ ] P2 · S4a/T4.0 MANDATORY blocker for T4.1 (validation C-01/GAP-8):      [tests only; the P1-01
      run the dashboard-scope-access sweep, record its state, then            resolution approach is
      exempt-with-documentation the 7 batch routes (route-level Depends       recorded by the
      gates only if separately approved)                                     coordinator (validation F.5)]
- [ ] P2 · S4a/T4.1 Add test_agent_entry_documentation.py +                   [tests only; after T4.0]
      inventory-coverage guard (backend)
- [ ] —  · S4a/T4.2 (DEFERRED per validation C-03/F.4) FE URL-literal guard   [not shipped; revisit
      — matching rules recorded in Stage S4                                   only on demonstrated FE drift]
- [ ] P3 · S4b/T4.3 (conditional) consolidated agent scenario test —          [tests only]
      RETIRE if test_batch_api.py already chains the full flow
      auth-through-clear (kept conditional per validation F.4)
- [ ] P2 · S5/T5.x  B05-repair → B06 UI convergence onto batch API            [owned by plan 23;
      (confirm parity assertions wired at each step)                           this plan tracks only]
- [ ] P4 · S6       (GATED, default SKIP per validation C-07) batch           [needs explicit
      enumeration route                                                         user approval + need evidence]
- [ ] P0 · Final    Integration report against Definition of Done §10         [coordinator]
```

**Priority key:** P0 = acceptance; P1 = entries that unblock every future agent
session with zero runtime risk — per validation §H they start immediately,
independently of P1-01; P2 = durable parity guarantees, with **T4.0 first**
(the mandatory P1-01 resolution) and T4.1 after it; P3/P4 = conditional or
deferred items. Post-approval, expected review order: T1 (one PR) → T2.1 →
T3.1 → T4.0 → T4.1 → (S5 per plan 23's cadence) → final acceptance. T4.2
stays deferred unless frontend drift is demonstrated after T4.1 ships.
