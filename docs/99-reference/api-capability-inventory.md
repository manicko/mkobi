---
id: api-capability-inventory
domain: reference
tags:
  - api
  - agent-first
  - capability-inventory
  - authorization
  - reference
related:
  - swagger-guide
  - error-handling-guide
  - agent-verification-playbook
  - testing
  - access-control
  - backend-architecture
---

# API Capability Inventory

## Purpose

This is the single map from a capability to its endpoint, authorization gate,
response contract, and the pytest module that verifies it without a browser. A
coding agent should never have to hand-audit the route modules or the test tree
to learn what is callable, how it is gated, or how to verify it. Every mounted
operation of the FastAPI application is listed here, grouped by API area. The
client-side capabilities that have **no** backend operation (managed export, the
managed batch controller, and the Theiss verification harnesses) are mapped in
[Client-Side Capabilities](#client-side-capabilities-no-backend-operation) so
the parity question — "what can an agent call instead of a click?" — has an
answer here too.

The tables are curated from a generator that walks the live application
(`mkobi.main.app`); the companion machine-readable file
[`.ai/context/api-inventory.json`](../../.ai/context/api-inventory.json) is
produced by the same tracked generator
([`.ai/tools/generate_api_inventory.py`](../../.ai/tools/generate_api_inventory.py))
and must be regenerated, never hand-edited.

## Main Concepts

- **Complete coverage.** Every operation returned by the application's route
  table (`app.routes` of `APIRoute` instances) appears here; there is no
  capability reachable only through the UI.
- **Raw path templates.** Paths are the raw FastAPI route templates exactly as
  registered, including the shared `/api/v1` prefix and the exact path-parameter
  spellings (`{dashboard_id}`, `{batch_id}`, `{member_id}`, `{user_id}`,
  `{graph_id}`, `{layout_id}`, `{log_id}`, `{task_id}`, `{package_key}`,
  `{request_id}`, `{filter_id}`).
- **Single authorization surface.** Humans and agents use the same JWT auth,
  RBAC, and rate limits. Agents receive no privileged access.
- **Browserless verification.** The "verified by" column names the pytest
  module(s) that exercise each capability without a browser.

## Classification Key

| Code | Meaning |
|---|---|
| **BO** | Business Operation — creates, mutates, or deletes state |
| **DQ** | Data Query — reads or derives data |
| **SI** | State Inspection — exposes runtime/processing state |
| **P** | Presentation Interaction — client-side only; no API parity obligation |
| **CL** | Client Callable — a frontend module function or hook, not an HTTP operation; listed in [Client-Side Capabilities](#client-side-capabilities-no-backend-operation) so the parity question is answerable from this file |

## Authorization Gates

The gate column uses the classifications derived from each route's resolved
dependency graph (see `.ai/context/api-inventory.json`). The mapping from the
dependency callables in `src/mkobi/api/deps.py` is:

| Gate | Resolved dependency |
|---|---|
| `anonymous` | no auth callable in the dependency graph; rate limiting only |
| `authenticated` | `get_current_user_dependency`, or `require_editor_role` (editor or higher) |
| `admin` | `require_admin_role` (the `/admin`, `/users`, dashboard-create and package-catalog routes) and the layout-scoped `require_layout_admin_role` — the same admin role prerequisite, refused by the first with `INSUFFICIENT_PERMISSIONS`. They share the `admin` class, and only the layout writes use the scoped guard, which answers `403 PERMISSION_DENIED` instead (register row `DP-12-C`). |
| `dashboard:view` | `require_dashboard_read_access` (VIEW) |
| `dashboard:edit` | `require_dashboard_write_access` (EDIT) |
| `dashboard:admin` | `require_dashboard_admin_access` (ADMIN) |
| `service:ingestion-batch(edit)` | `get_ingestion_batch_service`; EDIT enforced inside `IngestionBatchService.managed_target()` / the shared `_batch(...)` default; `clear()` authorizes EDIT directly |
| `service:ingestion-batch(view)` | `get_ingestion_batch_service`; the batch status read enforces VIEW via `_batch(..., DashboardPermission.VIEW)` |

> Of the eight ingestion-batch operations, the capabilities read is gated on the
> route by `require_dashboard_write_access` (`dashboard:edit`). The other seven
> declare only the batch service on the route; authorization is enforced inside
> the service, before any mutation. That is the service-level pattern documented
> as GAP-8 in the migration plan and recorded as tracked debt in
> [`tests/test_dashboard_scope_access_sweep.py`](../../tests/test_dashboard_scope_access_sweep.py).

## Capability Inventory

### Auth

| Method | Path (relative to the host) | Gate | Response model | Class | Verified by |
|---|---|---|---|---|---|
| POST | `/api/v1/auth/login` | anonymous | `TokenWithUser` | BO | `tests/test_auth_api.py` |
| POST | `/api/v1/auth/login/form` | anonymous | `TokenWithUser` | BO | `tests/test_auth_api.py` |
| POST | `/api/v1/auth/register` | admin | `Token` | BO | `tests/test_auth_api.py` |
| POST | `/api/v1/auth/refresh` | anonymous | `Token` | BO | `tests/test_auth.py` |
| GET | `/api/v1/auth/me` | authenticated | `UserRead` | SI | `tests/test_auth_api.py` |
| POST | `/api/v1/auth/logout` | authenticated | `SuccessResponse` | BO | `tests/test_token_revocation.py` |
| POST | `/api/v1/auth/change-password` | authenticated | `SuccessResponse` | BO | `tests/test_force_password_change_backend.py`, `tests/test_user_token_revocation_marker.py` |
| POST | `/api/v1/auth/register-request` | anonymous | `RegistrationRequestResponse` | BO | `tests/test_registration_flow.py` |

### Users

| Method | Path (relative to the host) | Gate | Response model | Class | Verified by |
|---|---|---|---|---|---|
| POST | `/api/v1/users/` | admin | `UserRead` | BO | `tests/test_users_api.py` |
| GET | `/api/v1/users/` | admin | `list[UserRead]` | DQ | `tests/test_users_api.py` |
| GET | `/api/v1/users/{user_id}` | authenticated | `UserRead` | DQ | `tests/test_users_api.py` |
| PUT | `/api/v1/users/{user_id}` | admin | `UserRead` | BO | `tests/test_users_api.py` |
| DELETE | `/api/v1/users/{user_id}` | admin | — | BO | `tests/test_users_api.py` |
| DELETE | `/api/v1/users/me` | authenticated | — | BO | `tests/test_users_api.py` |

> **MG-2** — admin user creation is routed through `POST /users/` (the same path
> the self-service/admin user-management flow uses; see
> [`docs/04-admin/admin-api.md`](../04-admin/admin-api.md)), while every other
> admin user operation lives under `/admin/users/{user_id}/*`. This asymmetry is
> the existing design, recorded here to preempt false "missing capability"
> findings.

### Admin users, registration, temp passwords

| Method | Path (relative to the host) | Gate | Response model | Class | Verified by |
|---|---|---|---|---|---|
| GET | `/api/v1/admin/users` | admin | `list[UserRead]` | DQ | `tests/test_admin_user_management.py` |
| PATCH | `/api/v1/admin/users/{user_id}/role` | admin | `UserRead` | BO | `tests/test_admin_user_management.py` |
| PATCH | `/api/v1/admin/users/{user_id}/active` | admin | `UserRead` | BO | `tests/test_admin_user_management.py` |
| DELETE | `/api/v1/admin/users/{user_id}` | admin | — | BO | `tests/test_admin_user_management.py` |
| POST | `/api/v1/admin/users/{user_id}/reset-password` | admin | `CredentialIssuedResponse` | BO | `tests/test_admin_user_management.py` |
| GET | `/api/v1/admin/registration-requests` | admin | `list[RegistrationRequestItem]` | DQ | `tests/test_registration_flow.py` |
| POST | `/api/v1/admin/registration-requests/{request_id}/approve` | admin | `CredentialIssuedResponse` | BO | `tests/test_registration_flow.py` |
| POST | `/api/v1/admin/registration-requests/{request_id}/reject` | admin | `SuccessResponse` | BO | `tests/test_registration_flow.py` |
| POST | `/api/v1/admin/temp-passwords` | admin | `TempPasswordResponse` | BO | `tests/api/test_temp_password_retrieval.py` |

### Dashboards

| Method | Path (relative to the host) | Gate | Response model | Class | Verified by |
|---|---|---|---|---|---|
| GET | `/api/v1/dashboards/` | admin | `list[DashboardAdmin]` | DQ | `tests/test_dashboards_api.py` |
| POST | `/api/v1/dashboards/` | admin | `DashboardRead` | BO | `tests/test_dashboards_api.py` |
| GET | `/api/v1/dashboards/my` | authenticated | `list[DashboardSummary]` | DQ | `tests/test_accessible_dashboard_filter.py` |
| GET | `/api/v1/dashboards/{dashboard_id}` | authenticated | `DashboardRead` | DQ | `tests/test_dashboards_api.py` |
| PUT | `/api/v1/dashboards/{dashboard_id}` | dashboard:edit | `DashboardRead` | BO | `tests/test_dashboards_api.py` |
| DELETE | `/api/v1/dashboards/{dashboard_id}` | dashboard:admin | — | BO | `tests/test_dashboards_api.py` |

> The `GET /api/v1/dashboards/{dashboard_id}` route enforces VIEW inside
> `DashboardService.get_dashboard` rather than through a route-level `Depends`
> gate; the service is the enforcement site (tracked debt in the access sweep).
> `PUT` and `DELETE` resolve the shared `require_dashboard_write_access` /
> `require_dashboard_admin_access` gates.

### Dashboard access control

| Method | Path (relative to the host) | Gate | Response model | Class | Verified by |
|---|---|---|---|---|---|
| POST | `/api/v1/dashboards/{dashboard_id}/access` | dashboard:admin | `AccessGrantResponse` | BO | `tests/test_dashboards_access_api.py`, `tests/test_access_grant_conflict.py` |
| GET | `/api/v1/dashboards/{dashboard_id}/access` | dashboard:admin | `list[dict]` | DQ | `tests/test_dashboards_access_api.py` |
| DELETE | `/api/v1/dashboards/{dashboard_id}/access/{user_id}` | dashboard:admin | `SuccessResponse` | BO | `tests/test_dashboards_access_api.py`, `tests/test_dashboard_access.py` |

### Dashboard filters (binding)

| Method | Path (relative to the host) | Gate | Response model | Class | Verified by |
|---|---|---|---|---|---|
| POST | `/api/v1/dashboards/{dashboard_id}/filters` | dashboard:admin | `DashboardFilterBindResponse` | BO | `tests/test_dashboards_filters_api.py` |
| DELETE | `/api/v1/dashboards/{dashboard_id}/filters/{filter_id}` | dashboard:admin | `SuccessResponse` | BO | `tests/test_dashboards_filters_api.py`, `tests/test_filter_persistence.py` |
| GET | `/api/v1/dashboards/{dashboard_id}/filters` | dashboard:view | `list[dict]` | DQ | `tests/test_dashboards_filters_api.py` |

### Filter values

| Method | Path (relative to the host) | Gate | Response model | Class | Verified by |
|---|---|---|---|---|---|
| GET | `/api/v1/dashboards/{dashboard_id}/filter-values` | dashboard:view | `FilterValuesResponse` | DQ | `tests/test_filter_values_consistency.py` |

### Dashboard graphs

| Method | Path (relative to the host) | Gate | Response model | Class | Verified by |
|---|---|---|---|---|---|
| POST | `/api/v1/dashboards/{dashboard_id}/graphs` | dashboard:admin | `GraphRead` | BO | `tests/test_graphs.py` |
| GET | `/api/v1/dashboards/{dashboard_id}/graphs` | dashboard:view | `list[GraphRead]` | DQ | `tests/test_graphs.py` |

### Graphs (global)

| Method | Path (relative to the host) | Gate | Response model | Class | Verified by |
|---|---|---|---|---|---|
| POST | `/api/v1/graphs/` | authenticated | `GraphRead` | BO | `tests/test_graphs.py`, `tests/test_graph_service.py` |
| GET | `/api/v1/graphs/` | authenticated | `list[GraphRead]` | DQ | `tests/test_graphs.py` |
| GET | `/api/v1/graphs/{graph_id}` | authenticated | `GraphRead` | DQ | `tests/test_graphs.py` |
| PUT | `/api/v1/graphs/{graph_id}` | authenticated | `GraphRead` | BO | `tests/test_graphs.py` |
| DELETE | `/api/v1/graphs/{graph_id}` | authenticated | — | BO | `tests/test_graphs.py` |

> **MG-1** — global graphs CRUD (`/graphs/...`) is an API-driven admin surface by
> design. It has no UI consumer; that absence is intentional and is distinct
> from a missing capability.

### Layouts

| Method | Path (relative to the host) | Gate | Response model | Class | Verified by |
|---|---|---|---|---|---|
| POST | `/api/v1/layouts` | admin | `LayoutRead` | BO | `tests/test_layouts.py`, `tests/test_layout_service.py` |
| GET | `/api/v1/layouts` | authenticated | `list[LayoutRead]` | DQ | `tests/test_layouts.py` |
| GET | `/api/v1/layouts/{layout_id}` | authenticated | `LayoutRead` | DQ | `tests/test_layouts.py` |
| PUT | `/api/v1/layouts/{layout_id}` | admin | `LayoutRead` | BO | `tests/test_layouts.py` |
| DELETE | `/api/v1/layouts/{layout_id}` | admin | — | BO | `tests/test_layouts.py` |

### Package provisioning

| Method | Path (relative to the host) | Gate | Response model | Class | Verified by |
|---|---|---|---|---|---|
| GET | `/api/v1/dashboards/packages` | admin | `DashboardPackageCatalogPage` | DQ | `tests/dashboard_packages/test_package_catalog_api.py` |
| POST | `/api/v1/dashboards/packages/{package_key}/preview` | authenticated | `DashboardPackagePreview` | DQ | `tests/dashboard_packages/test_package_provisioning_api.py`, `tests/dashboard_packages/test_package_lifecycle.py`, `tests/dashboard_packages/test_agent_parity_scenarios.py` |
| POST | `/api/v1/dashboards/packages/{package_key}/apply` | authenticated | `DashboardPackageApplyResult` | BO | `tests/dashboard_packages/test_package_provisioning_api.py`, `tests/dashboard_packages/test_package_managed_guards.py`, `tests/dashboard_packages/test_agent_parity_scenarios.py` |

> **MG-1** — package provisioning (`preview`/`apply`) is an API-only admin surface
> by design (no UI provisioning screen; the packaged definitions are provisioned
> by callers, not by a frontend screen). It is not a "missing" capability.
> Managed-field mutation is blocked by `ManagedDashboardGuard`. The Python
> package CLI (`python -m mkobi.dashboard_packages`) is **not** a provisioning
> path: it accepts only the `validate` subcommand (`__main__.py`), which validates
> a packaged definition without opening a database. Programmatic provisioning is a
> `DashboardPackageService.preview` / `.apply` call or the two routes above.
> The packaged Theiss resource is version `2.0.0` and declares
> `entity_scope_v2`; its processor is `theiss_v1` at `processor_version` `2`
> (blank declared numeric cells become missing observations). The resource files
> are
> `src/mkobi/dashboard_packages/theiss/{manifest,charts,filters,layout,processing,metrics}.json`.
> Moving `processor_version` across the v1/v2 boundary changes
> `data_contract_fingerprint`, so the apply is data-invalidating; see
> [Dashboards API → Operational consequence of a data-invalidating upgrade](../02-dashboards/dashboards-managed-query-api.md#operational-consequence-of-a-data-invalidating-upgrade).
> The processor version is one instance: any definition change that moves the
> fingerprint — for example the `source_channel` grain drop of
> [ADR-008](../90-adr/adr-008-theiss-row-reduction-grain-and-collapse.md) — takes
> the identical reset-and-re-import path.

### Managed query (per-dashboard package query)

| Method | Path (relative to the host) | Gate | Response model | Class | Verified by |
|---|---|---|---|---|---|
| POST | `/api/v1/dashboards/{dashboard_id}/package-query` | authenticated | `DashboardPackageQueryResponse` | DQ | `tests/dashboard_packages/test_dashboard_query_api.py`, `tests/dashboard_packages/test_dashboard_query_snapshot.py`, `tests/dashboard_packages/test_dashboard_query_calculations.py`, `tests/dashboard_packages/test_dashboard_query_options.py`, `tests/dashboard_packages/test_agent_parity_scenarios.py` |

### Ingestion batches (managed, eight operations)

| Method | Path (relative to the host) | Gate | Response model | Class | Verified by |
|---|---|---|---|---|---|
| POST | `/api/v1/dashboards/{dashboard_id}/ingestion-batches` | service:ingestion-batch(edit) | `BatchStatus` | BO | `tests/dashboard_packages/test_batch_api.py`, `tests/dashboard_packages/test_agent_parity_scenarios.py` |
| GET | `/api/v1/dashboards/{dashboard_id}/ingestion-batches/capabilities` | dashboard:edit | `BatchCapabilities` | SI | `tests/dashboard_packages/test_batch_api.py` |
| GET | `/api/v1/dashboards/{dashboard_id}/ingestion-batches/{batch_id}` | service:ingestion-batch(view) | `BatchStatus` | SI | `tests/dashboard_packages/test_batch_api.py`, `tests/dashboard_packages/test_agent_parity_scenarios.py` |
| PUT | `/api/v1/dashboards/{dashboard_id}/ingestion-batches/{batch_id}/members/{member_id}` | service:ingestion-batch(edit) | `BatchStatus` | BO | `tests/dashboard_packages/test_batch_api.py`, `tests/dashboard_packages/test_batch_transport.py`, `tests/dashboard_packages/test_agent_parity_scenarios.py` |
| POST | `/api/v1/dashboards/{dashboard_id}/ingestion-batches/{batch_id}/finalize` | service:ingestion-batch(edit) | `BatchStatus` | BO | `tests/dashboard_packages/test_batch_api.py`, `tests/dashboard_packages/test_batch_preparation.py`, `tests/dashboard_packages/test_agent_parity_scenarios.py` |
| POST | `/api/v1/dashboards/{dashboard_id}/ingestion-batches/{batch_id}/load` | service:ingestion-batch(edit) | `BatchStatus` | BO | `tests/dashboard_packages/test_batch_api.py`, `tests/dashboard_packages/test_batch_publication.py`, `tests/dashboard_packages/test_batch_recovery.py`, `tests/dashboard_packages/test_agent_parity_scenarios.py` |
| POST | `/api/v1/dashboards/{dashboard_id}/ingestion-batches/{batch_id}/cancel` | service:ingestion-batch(edit) | `BatchStatus` | BO | `tests/dashboard_packages/test_batch_api.py`, `tests/dashboard_packages/test_agent_parity_scenarios.py` |
| DELETE | `/api/v1/dashboards/{dashboard_id}/data` | service:ingestion-batch(edit) | `BatchClearResult` | BO | `tests/dashboard_packages/test_batch_api.py`, `tests/dashboard_packages/test_agent_parity_scenarios.py` |

> **Who calls these routes.** Three client layers share them, in increasing
> abstraction: the raw HTTP routes (this table, Recipe 8 of the
> [playbook](agent-verification-playbook.md)), the typed callables in
> `frontend/src/features/upload/api/ingestionBatchApi.ts`, and the single-owner
> controller `createManagedBatchController` in
> `frontend/src/features/upload/model/useManagedBatchController.ts`. All three
> observe the same server authority; only the controller applies the UI's timing
> policy (bounded polling, one create, sequential member uploads, one finalize,
> single-send Load/Cancel, explicit clear). No operation was added or renamed by
> the Theiss V2 resource work — the backend was already complete.

> **Load is the warning confirmation; no endpoint was added.** `GET
> …/ingestion-batches/{batch_id}` returns a typed `BatchStatus.overlap` (level
> `none` / `date_overlap` / `key_overlap`, dates, aggregate rows and a `digest`).
> A date-only template (the admitted `date_only` manifest policy used by Theiss
> and Demo) compares stored/incoming date bounds first and exact represented dates
> only inside an intersection; a shared represented date stops the batch in
> `AWAITING_CONFIRMATION` with `level=date_overlap` and
> `confirmation_required=true`. A `date_overlap` with
> `confirmation_required=false` keeps the informational notice and publishes
> without a confirmation. A key-checking policy (reserved future `full_key`
> contract; no current template declares it) uses `level=key_overlap`.
> `POST …/{batch_id}/load` is the confirmation and its body carries
> `report_digest` beside `generation` and `warning_revision`. A missing or stale
> digest is a problem+json `400` `INVALID_TRANSITION` carrying
> `details.current_report`. The API name stays Load; the UI labels the warning
> action **Append anyway**, and **Cancel upload** sends the server-side terminal
> `POST …/{batch_id}/cancel` request. No operation was added. See
> [Processing API → Processing Modes](../03-processing/processing-api.md#the-append-overlap-contract-product-wide-standard).

> **Member blank-cell diagnostics.** Member preparation persists
> `{counts, blank_numeric_cells}` into the member `counts` JSONB. The `BatchStatus`
> projection reads both that wrapper and the legacy bare-counts payload, and
> exposes an optional `blank_numeric_cells` object per member
> (`BatchMemberStatus.blank_numeric_cells`). The diagnostics are a **separate
> counter from `BatchCounts`**: the `eligible_rows + excluded_rows == source_rows`
> invariant is unchanged, and the blank-cell totals are not folded into any of
> those fields. The evidence is bounded to **50 columns** and **3 sample records**
> per member; the exact totals (`affected_rows`, `blank_cells`) stay exact, and a
> `details_truncated` flag states when the details were cut. Columns and records
> carry **header labels and one-based record ordinals only** — never cell values
> and never a path. Header labels are single-line and capped at 120 characters. An
> empty object or a legacy payload carries `null`. The contract lives in
> `src/mkobi/models/ingestion_batch.py` (`BlankNumericCellDiagnostics`) and needs
> no schema migration.

> **Observation-window hint.** `BatchStatus.observation_window_seconds` is an
> optional, positive hint the server derives as its managed `job_timeout_seconds`
> plus `OBSERVATION_SETTLEMENT_ALLOWANCE_SECONDS` (**300 s**) — 2700 s under the
> B07 overlay's 2400 s deadline. The model
> (`BatchStatus.observation_window_seconds`, `src/mkobi/models/ingestion_batch.py`)
> accepts `null` so an older or partial projection stays valid, and the service
> (`src/mkobi/services/ingestion_batch_service.py`) sets it on the same
> projection the status `GET` returns. It starts no server timer and promises no
> completion: it is a recommendation for the observer only. The client consumes
> it defensively — a usable value replaces the 900 s legacy window, clamped to 60
> minutes — and no route is added by it. See
> [Upload UI → Observation window](../07-frontend/upload-ui.md#observation-window).

### Legacy upload and processing status

| Method | Path (relative to the host) | Gate | Response model | Class | Verified by |
|---|---|---|---|---|---|
| POST | `/api/v1/upload/{dashboard_id}` | authenticated | `UploadResponse` | BO | `tests/test_upload_api.py`, `tests/test_mime_validation.py`, `tests/test_e2e_upload.py` |
| GET | `/api/v1/upload/status/{task_id}` | authenticated | `ProcessingStatusResponse` | SI | `tests/test_data_worker.py`, `tests/test_upload_error_classification.py` |
| GET | `/api/v1/upload/result/{task_id}` | authenticated | `ProcessingResult` | SI | `tests/test_upload_error_classification.py` |

### Data read

| Method | Path (relative to the host) | Gate | Response model | Class | Verified by |
|---|---|---|---|---|---|
| GET | `/api/v1/data/aggregated` | authenticated | `AggregatedDataResponse` | DQ | `tests/test_data_endpoint.py`, `tests/test_aggregated_read_path.py`, `tests/test_filter_payload_bounds.py`, `tests/test_aggregate_row_caps.py` |

### Processing config

| Method | Path (relative to the host) | Gate | Response model | Class | Verified by |
|---|---|---|---|---|---|
| GET | `/api/v1/processing-configs/{dashboard_id}` | dashboard:view | `ProcessingConfigRead` | DQ | `tests/test_processing_config_boundary.py` |
| PUT | `/api/v1/processing-configs/{dashboard_id}` | dashboard:edit | `ProcessingConfigRead` | BO | `tests/test_processing_config_boundary.py` |
| DELETE | `/api/v1/processing-configs/{dashboard_id}` | dashboard:edit | — | BO | `tests/test_processing_config_boundary.py` |

### Processing logs

| Method | Path (relative to the host) | Gate | Response model | Class | Verified by |
|---|---|---|---|---|---|
| GET | `/api/v1/admin/logs/` | admin | `list[ProcessingLogRead]` | DQ | `tests/test_processing_logs.py` |
| GET | `/api/v1/admin/logs/{log_id}` | admin | `ProcessingLogRead` | DQ | `tests/test_processing_logs.py` |

### Client errors

| Method | Path (relative to the host) | Gate | Response model | Class | Verified by |
|---|---|---|---|---|---|
| POST | `/api/v1/client-errors` | anonymous (rate-limited) | — | SI | `tests/test_client_errors.py` |

### Health and root (inline application routes)

| Method | Path (relative to the host) | Gate | Response model | Class | Verified by |
|---|---|---|---|---|---|
| GET | `/health` | anonymous | — | SI | `tests/test_health.py` |
| GET | `/health/detailed` | admin | `dict[str, Any]` | SI | `tests/test_health.py` |
| GET | `/` | anonymous | `dict[str, str]` | SI | `tests/test_health.py` |

> All three inline routes are `APIRoute` objects and are documented in the
> OpenAPI schema (`/openapi.json` in non-production tiers) because they are
> registered with `@application.get` and carry the `health` tag. They are listed
> in the machine-readable companion exactly as the router-owned operations are.
> The SPA is served by a post-routing fallback installed on
> `application.router.default`, not by a route: it is neither an `APIRoute` nor a
> catch-all `Mount`, and it is therefore outside this inventory. Because the
> fallback runs only after the router has dispatched every real route and every
> partial (method-mismatch) match, a known API path called with an unsupported
> method answers RFC 9457 `405` with the framework `Allow` header, while an
> unknown or unowned path answers RFC 9457 `404`. It is the client-side
> landing surface, not an API capability.

## Client-Side Capabilities (no backend operation)

These capabilities are implemented in `frontend/src/` and verified by Vitest, not
pytest. They are listed because the Agent-First rule is about the *capability*,
not the transport: the same module function is what the UI button calls and what a
headless test calls, so every behaviour below is testable without a browser. No
HTTP operation is added by any of them; the only network traffic is the
already-listed managed routes.

| Capability | Callable (module) | Class | Backend operations used | Verified by |
|---|---|---|---|---|
| Capture the versioned export snapshot | `captureManagedExportSnapshot` (`features/dashboards/model/managedDashboardExportSnapshot.ts`) | CL | none — projects already-accepted query state; issues no request | `frontend/src/features/dashboards/model/managedDashboardExportSnapshot.test.ts` |
| Export one chart as PNG | `createManagedExportCommands(...).exportManagedChartPng` (`features/dashboards/model/managedDashboardExport.ts`); wired by `useManagedChartPngAction` (`ui/managed/useManagedChartPngAction.ts`) | CL | none — reads cached query results | `managedDashboardExport.test.ts`, `ui/managed/ManagedChartPngAction.test.tsx`, `__tests__/ManagedChartCard.test.tsx` |
| Export the dashboard as PDF | `createManagedExportCommands(...).exportManagedDashboardPdf` (`model/managedDashboardExport.ts`); wired by `useManagedDashboardPdfAction` (`ui/managed/useManagedDashboardPdfAction.tsx`) | CL | none — client-side encoding | `ui/managed/useManagedDashboardPdfAction.test.tsx`, `ui/managed/managedDashboardPdf.test.ts`, `model/managedDashboardPdfPlan.test.ts`, `model/managedDashboardExport.boundedPopulation.test.ts` |
| Render a chart image offscreen | `createManagedChartExportRenderer` (`ui/charts/managedChartExportRenderer.ts`) | CL | none | `ui/charts/managedChartExportRenderer.test.ts` |
| Select figure typography (screen/PNG vs PDF) | `MANAGED_SCREEN_FIGURE_TYPE` / `MANAGED_PDF_FIGURE_TYPE` (`ui/charts/managedChartFigureType.ts`); the figure builder takes a `ManagedFigureTypography` parameter | CL | none | `ui/managed/managedDashboardPdfTypography.test.ts` |
| Write PNG snapshot metadata (iTXt `mkobi.export.snapshot.v2`) | `insertManagedPngSnapshotMetadata` (`model/managedPngMetadata.ts`) | CL | none | `model/managedPngMetadata.test.ts` |
| Inspect an exported chart PNG (framing, CRC, one uncompressed iTXt under the key, exact expected snapshot bytes, expected chart id; bounded inputs) | `inspectManagedChartPng` (`inspection/png/inspectManagedChartPng.ts`); CLI `npm --prefix frontend run inspect:png -- --png <file> --expect-snapshot <file> --chart-id <id> [--evidence <file>]` (exit 0 pass · 1 refusal · 3 usage/IO), evidence fields limited to digest, byte count and IHDR dimensions | CL | none — reads files; imports no production module (its import allow-list is asserted) | `inspection/png/inspectManagedChartPng.test.ts` |
| Plan PDF pages (A3 landscape, measured title/context/caption lines, 9pt label floor, ≤24 pages) | `planManagedPdfPages` (`model/managedDashboardPdfPlan.ts`) | CL | none | `model/managedDashboardPdfPlan.test.ts` |
| Encode dashboard PDF in the browser (`pdfmake@0.3.13`) | `createManagedDashboardPdfEncoder` (`ui/managed/managedDashboardPdf.ts`); PDF `info` key `mkobi.export.snapshot.v2` = the same snapshot string | CL | none | `ui/managed/managedDashboardPdf.test.ts` |
| Project a plan into the PDF inspection expectation (`*.expect.json`: page count, A3 box, line digests, label digests, planned label sizes) | `pdfExpectationFromPlan` / `pdfExpectationJson` (`inspection/pdf/pdfExpectation.ts`) — **fixture side only**, never the oracle; CLI `npm --prefix frontend run fixture:pdf -- [--out <file.pdf>] [--expect <file.expect.json>]` | CL | none | `inspection/pdf/inspectManagedDashboardPdf.test.ts` |
| Inspect an exported dashboard PDF with Poppler (`pdfinfo` page count/A3 box, `pdfinfo -custom` snapshot, `pdffonts` embedding, `pdftotext` text and per-word boxes) | `inspectManagedDashboardPdf` (`inspection/pdf/inspectManagedDashboardPdf.ts`); CLI `npm --prefix frontend run inspect:pdf -- --pdf <file> --expect <file.expect.json> [--evidence <file>]` (exit 0 pass · 1 refusal · 2 typed unavailable naming the tool · 3 usage/IO); evidence keeps what Poppler measured (`measured.geometry`, `measured.fonts` — the font rows) apart from the planned layout (`layout_expected`), records raster typography as `unverified` for the `G-EXPORT` gate, and carries no labels or identity. Input bounds restate the export ceilings: a PDF past 64 MiB is refused `pdf_too_large` and an expectation past 256 KiB `expectation_too_large` before more than one byte past the ceiling is read | CL | none — reads files and runs Poppler; imports no production module (its import allow-list is asserted). Poppler is absent from every image the repo builds, so a missing tool is the ordinary `unavailable` answer; the operator installs it on `PATH` or points `MKOBI_POPPLER_BIN` at a bin directory. Resolution is directory-coherent: the probe uses the first `PATH` directory that carries all three tools, so a host with several Poppler-derived builds (for example Git for Windows' Xpdf `pdftotext`, which lacks `-bbox-layout`) never mixes them, and falls back to a per-tool `PATH` lookup only when no directory has the whole set; `MKOBI_POPPLER_BIN`, when set, is authoritative. `pdfinfo`, `pdffonts` and `pdftotext` are all required; a host with only `pdfinfo` stops at `pdffonts`, still exit 2. The real end-to-end suite is gated on the full toolchain; parser, checker and availability tests cover the shaped-output and partial-host cases | `inspection/pdf/inspectManagedDashboardPdf.test.ts` |
| Drive the managed ingestion batch | `createManagedBatchController` (`features/upload/model/useManagedBatchController.ts`), exported from `features/upload/index.ts`; the observation-window policy is `OBSERVATION_LIMITS` and `advertisedWindowMs` (`model/managedBatchObservationPolicy.ts`) | CL | the seven [managed ingestion operations](#ingestion-batches-managed-eight-operations) the controller calls (all but the capability read) | `features/upload/model/__tests__/useManagedBatchController.test.ts` + `managedBatch{Admission,Clear,Observation,OverlapAndStop,State,Persistence}.test.ts`, `managedBatchController.repeatedAdmission.test.ts`, `features/dashboards/__tests__/managedDashboardActions.test.tsx` |
| Read the effective upload policy | `batchCapabilitiesApi.read` (`readBatchCapabilities`) / `capabilityPolicy` (`features/upload/api/batchCapabilitiesApi.ts`); the host hook `useManagedBatchLane` owns the read and announces it through `applyCapability` | CL | `GET …/ingestion-batches/capabilities` | `features/upload/api/__tests__/batchCapabilitiesApi.test.ts`, `features/upload/model/__tests__/managedBatchCapability.test.ts`, `features/dashboards/__tests__/useManagedBatchLane.test.tsx` |
| Type the ingestion-batch routes | `ingestionBatchApi` (`features/upload/api/ingestionBatchApi.ts`) — one callable per write/status/data route, no retry, no replay | CL | the seven non-capability managed ingestion operations | `features/upload/api/__tests__/ingestionBatchApi.test.ts` |
| Project, filter and describe the shared managed Import Monitor | `resolveImportMonitor`, `resolveImportMonitorDiagnostics` (`features/upload/model/managedBatchState.ts`); `filterImportMonitorRows`, `importMonitorRowHasError`, `importMonitorStatusTitle`, `isManagedDraftFrozen` (`features/upload/ui/importMonitorFormat.ts`, the last four re-exported from `features/upload/index.ts`) | CL | none — projects accepted controller views and retained draft/transfer state; issues no request | `features/upload/model/__tests__/managedBatchState.test.ts`, `features/upload/__tests__/ImportMonitor.test.tsx` |
| Fence the dashboard after a data write | `refreshAfterBatch`, `acceptClearResult`, `reconcileCurrentData` (`features/dashboards/api/managedDashboardApi.ts`) | CL | `POST …/package-query` (forced refetch) | `__tests__/managedDashboardFence.test.tsx`, `__tests__/dashboardApi.queryKey.test.tsx` |
| Scope saved V2 control selections | `readManagedV2SavedControls` / `writeManagedV2Selections` / `restoreManagedV2Selections` (`model/managedDashboardState.ts`), keyed by actor + dashboard + epoch; legacy fingerprint-only records are ignored | CL | none | `model/__tests__/managedV2SelectionScope.test.ts` |
| Stage, apply and restore V2 filter selections | `useManagedV2DashboardControls` (`model/managedDashboardState.ts`) — `draft` / `applied`, `apply`, `settleRestore`, `discard`, with the pure `audienceSelectionValidity` and `invalidSelectionValues`; only an accepted Apply or restore writes the saved record, and chart reads derive from `applied` | CL | `POST …/package-query` (scoped chart reads plus the options-only validity read) | `model/__tests__/managedV2DraftState.test.tsx`, `__tests__/ManagedDashboardView.test.tsx` |

Notes:

- **Export is client-side.** PNG rendering is a Plotly `toImage` call against an
  offscreen `-5000px` host the library owns; the snapshot metadata is written into
  the PNG `iTXt` chunk (uncompressed, keyword `mkobi.export.snapshot.v2`) and
  into the PDF `info` key `mkobi.export.snapshot.v2`. The PDF is encoded in the
  browser by `pdfmake@0.3.13` with the bundled Roboto fonts (format-4 cmap, as
  shipped). There is no server-side export endpoint, none is planned as part of
  this surface, and no route in this file performs an export. `pdfmake` is a
  frontend-only dependency and is imported lazily, so the PDF chunk and its font
  bundle stay out of the dashboard's initial graph.
- **One in-flight export.** The commands hold a single browser-work reservation;
  a second request is refused `busy` unless it asks to be `deferred`. Every
  refusal is a typed reason returned without bytes — never a partial PNG or PDF.
- **Batch parity.** The controller is the single owner of one
  actor/dashboard/session-revision lane; a second creation is refused
  `already_owned`. `byte 100` of a local member transfer is not completion:
  completion comes only from the server `BatchStatus`. Load, Cancel and clear are
  explicit commands, never issued on hide or navigation. A settled terminal
  attempt is retired before a new draft or an explicit Start, so a new attempt is
  never refused as the previous batch's id; `awaiting_confirmation` and every
  unsettled attempt release nothing.
- The controller and the export commands are framework-agnostic cores; the React
  hooks and components above are thin wiring over them.

## Verification harnesses without an HTTP client

`tests/dashboard_packages/` also carries headless Python modules that prove package
behaviour or drive an operator run. They are not API operations; the test modules run
in-container via `.\Makefile.ps1 test-select tests/dashboard_packages -q` (the Windows
host lacks `libmagic`), and the operator entries are host-driven where noted.

| Harness | What it proves | Entry point / test |
|---|---|---|
| `theiss_v2_live_fixture.py` | Emits a deterministic DV2 live fixture (CSV + `expected.json` + the four trusted overrides) with no DB, service or network; also stages the reproducible two-origin presentation handoff (`python -m tests.dashboard_packages.theiss_v2_live_fixture --workspace … --frozen-v1 …`, see [Testing → DV2 live probe](../06-backend/testing.md#dv2-live-probe-two-isolated-origins)). | `test_theiss_v2_live_fixture.py` |
| `theiss_v2_live_checks.py` | Headless scoped HTTP probe over the public batch and query routes; drives requests through an injected client so request construction is proved without a socket. | `test_theiss_v2_live_checks.py` |
| `theiss_installed_release_check.py` | The installed release gate. Builds the wheel from a copy, installs it into a fresh venv **offline** from an operator wheelhouse, and asserts the runtime entry points, the Theiss processor and the six JSON resources load **outside** the checkout; it also compares the API and worker role evidence. The real build/install is explicit and refuses to start without the wheelhouse, and the documented bootstrap runs the derived `tools` image under `--network none`. Its container is named per invocation (`mkobi-release-bootstrap-<artifact slug>.inv-<8 hex token>`), carries the `mkobi.bootstrap.ownership` / `mkobi.bootstrap.invocation` labels written by `docker run`, and is removed only by a settle that reads those labels back — so a name conflict leaves the holder untouched, a failed removal fails the run, and a parallel run of one artifact cannot settle another's container (see [Testing → Installed release acceptance is explicit](../06-backend/testing.md#installed-release-acceptance-is-explicit)). | `test_theiss_installed_release_check.py` |
| `theiss_measure_sources.py` | Read-only capacity probe over a bounded source inventory; reuses `ManagedBatchSettings` limits and adds no production constant. The real 35-file inventory is present at `data/tmp_uploads/theiss/data/` (35 files, 352,112,434 bytes), but running it stays Codex-authorized and requires the owned candidate identity, so the default tests drive a **synthetic** corpus; real capacity evidence stays Codex-owned (`G-SIZING`). Its `theiss_sizing_cli.py` consumer refuses a container envelope that is incomplete or looser than approved and renders the matching `docker run` argv (`operator_command`); see [Testing → Worker sizing run](../06-backend/testing.md#worker-sizing-run-is-a-bounded-manifest-validated-cli). | `test_theiss_measure_sources.py`, `test_theiss_sizing_cli.py` |
| `theiss_v2_value_oracle.py` | **Historical fixture reference — not the current V2 real-data gate.** An independent arithmetic oracle for the **legacy G01–G11 chart vocabulary**: it imports no production reduction path (its import allow-list is asserted) and re-derives the expected **row and annotation** numbers in plain grouped arithmetic over Polars. It does **not** qualify current named capability IDs (`annual-brand-volume` … `weekly-weight-scatter`), null-aware ratings, or the current `profile_scatter` payload: its scatter branch uses older positive-threshold/two-period semantics and it never checks expected scatter points or centres. Before task 152 a missing or changed G11 capture could still report success (`expected 1, captured 0, compared_rows 0, ok true`); task 152 now refuses any unverified scatter payload with an explicit non-empty diagnostic and `ok: false` (a missing scatter point, a missing summary, or a nested `profile_scatter` capture is named, never silently skipped). Whole-dashboard real-data acceptance is **not** obtained through this helper. | `test_theiss_v2_value_oracle.py` |
| `theiss_v2_managed_batch_rehearsal.py` (+ `…_stage.py`) | Rehearses the managed batch API lifecycle — publication, Cancel, Load and Clear — and retires terminal batches through the production cleanup. The stage module renders the candidate check; the live run is operator-driven. | `test_theiss_v2_managed_batch_rehearsal.py` |
| `theiss_v2_package_rollback.py` (+ `…_stage.py`) | Rehearses a genuine **V2 → V1** definition change on the **same** upgraded dashboard through the public preview/apply route: it starts from the observed V2 fingerprint and revision, finishes at the frozen V1 fingerprint with an increased revision, and refuses a stale pre-rollback generation. The in-process run covers the transition and the fences; the live candidate render is operator-driven. The live route is the two-image deploy in the next row. | `test_theiss_v2_package_rollback.py` |
| `theiss_v2_live_rollback_stage.py` | Drives the **live** same-dashboard rollback: builds the two resource variants at the fixed `"theiss"` anchor (`mkobi/theiss-rollback:v1`/`:v2`), starts the 088 disposable project, settles the worker, recreates only `app` + `rq-worker` with the next pinned variant, and advances **one** dashboard revision **1 → 2 → 3** through the public preview/apply routes over real HTTP, retaining the database and named volumes. After both transitions a stale generation is refused `409` `DASHBOARD_PACKAGE_GENERATION_CONFLICT` with `definition_only: true`. The prepared-batch fence is cited to the 088 in-process tests, not claimed live; the run closes no gate and is not release approval. Recipe: [Agent verification playbook → Recipe 15](../99-reference/agent-verification-playbook.md#recipe-15--same-dashboard-rollback-across-two-image-variants-live); operator entry `python -m tests.dashboard_packages.theiss_v2_live_rollback_stage` (Docker host). | `test_theiss_v2_live_rollback_stage.py` |
| `theiss_v2_browser_stage.py` (+ `theiss_v2_browser_targets.py`, `theiss_v2_browser_seeding.py`, `theiss_v2_browser_lifetime.py`, `theiss_v2_browser_stage_driver.py`) | Stages the owned browser acceptance target: one disposable Compose project serving the candidate bundle over a populated owned V2 dashboard, a genuinely retained frozen-V1 binding and an unmanaged dashboard, seeded in-process and published through the public batch API and worker, verified over the staged socket. The target is **retained** for a recorded `lifetime` (`started_at`, `expires_at`, `lifetime_minutes`) and retired when a reader writes the `browser-handoff.consumed.json` sidecar or at `expires_at`; a second stage is refused while an expired, unconsumed project still owns resources. Recipe: [Agent verification playbook → Recipe 14](../99-reference/agent-verification-playbook.md#recipe-14--staged-browser-acceptance-target-populated-v2-retained-v1-unmanaged); operator entry `python -m tests.dashboard_packages.theiss_v2_browser_stage_driver --workspace … [--consume BY] [--teardown] [--verify-only]`. | `test_theiss_v2_browser_stage.py`, `test_theiss_v2_browser_targets.py`, `test_theiss_v2_browser_seeding.py`, `test_theiss_v2_browser_lifetime.py` |



These two annotations are recorded so future audits do not misreport existing
design as a gap (migration plan validation §C.4).

## Design Annotations Required by the Audit

These two annotations are recorded so future audits do not misreport existing
design as a gap (migration plan validation §C.4).

- **MG-1 — API-only admin surfaces by design.** Package provisioning
  (`POST /api/v1/dashboards/packages/{package_key}/preview|apply`) and the global
  graphs CRUD (`/api/v1/graphs/...`) have no UI consumer. Their absence from the
  UI is deliberate; they are API-only admin surfaces, not missing capabilities.
- **MG-2 — admin user-creation path asymmetry.** Admin user creation lives at
  `POST /api/v1/users/`, shared with the user-management flow, while the other
  admin user operations live under `/api/v1/admin/users/{user_id}/*`. This is the
  existing routing design, recorded to preempt false gap findings.

## Test-Module Counts

Current counts (for cross-reference; corrected per the migration plan validation):

| Location | Count |
|---|---|
| `tests/test_*.py` (root) | 95 |
| `tests/dashboard_packages/test_*.py` | 44 (plus `conftest.py`, `query_fixtures.py`, `fixtures/`, and the headless harness and operator modules listed under [Verification harnesses](#verification-harnesses-without-an-http-client)) |
| `tests/api/` | 1 |
| `tests/core/` | 1 |

The installed-release harness is green: the wheel it builds and installs carries
every package, the handlers and all six Theiss resources, and the empty-artefact
case stays as a negative unit test. No module in `tests/dashboard_packages/` is a
deliberate red any more (see
[Testing → Historically known deliberate red signals](../06-backend/testing.md#historically-known-deliberate-red-signals)).

> The operation tables above are **not** affected by that defect and were not
> changed by the Theiss V2 resource work: no route was added, renamed or removed
> by the 025–029 tasks. The client-side export and batch-controller surface they
> added is recorded in
> [Client-Side Capabilities](#client-side-capabilities-no-backend-operation).

## Machine-Readable Companion

[`.ai/context/api-inventory.json`](../../.ai/context/api-inventory.json) carries
the same operation set: `schema_version`, `generated_at`, `generator`, and an
`operations` array sorted by `(path, method)` for stable diffs. Each record holds
the raw path template (with the `/api/v1` prefix), HTTP method, tags, `auth`
classification, and `response_model` class name (or `null`).

## Maintenance

The JSON is generated, never hand-edited. Whenever a route is added, renamed, or
removed, regenerate it and commit the result; the drift guard
`tests/test_agent_entry_documentation.py` asserts that every mounted `APIRoute`
appears in the committed inventory, that every inventory entry corresponds to a
real route, and that the tracked generator reproduces the committed document
in-process.

The generator is tracked at
[`.ai/tools/generate_api_inventory.py`](../../.ai/tools/generate_api_inventory.py).
It must run inside the `test-app` container image because the Windows host has
no `libmagic` (importing `mkobi.main` fails on the host). From the repository
root after `.\Makefile.ps1 test-up`:

```powershell
# Regenerate and write .ai/context/api-inventory.json.
.\Makefile.ps1 api-inventory

# Verify the committed inventory matches the live application.
# Writes nothing; exits non-zero on drift.
.\Makefile.ps1 api-inventory -Check
```

The Makefile mounts `.ai/context` writable over the compose file's read-only
`.ai` tree, runs the generator against the live `mkobi.main.app`, and forwards
`SOURCE_DATE_EPOCH` when it is set. The generator sets `ENV` and
`JWT__SECRET_KEY` defaults before the first application import (the same
in-process recipe [`tests/test_openapi.py`](../../tests/test_openapi.py) uses),
walks `app.routes` for `APIRoute` objects, classifies each operation's
authorization from the resolved `route.dependant` graph (the technique
[`tests/test_dashboard_scope_access_sweep.py`](../../tests/test_dashboard_scope_access_sweep.py)
uses), reads the Pydantic `response_model`, and emits the operation list sorted
by `(path, method)`. `generated_at` is the current UTC time unless
`SOURCE_DATE_EPOCH` pins it, so two runs with the same value produce
byte-identical output.

## Related Docs

- [Swagger UI guide](swagger.md) — the interactive OpenAPI surface per tier.
- [Error handling guide](error-handling-guide.md) — RFC 9457 error contracts, with the
  canonical shape in [Error Format](../08-security/error-format.md).
- [Agent verification playbook](agent-verification-playbook.md) — the executable
  recipes for calling each capability end-to-end without a browser.
- [Testing](../06-backend/testing.md) — the browserless verification tiers,
  per-run test databases, the closed packaging defect, the sizing and DV2
  operator procedures and the 028 blocker.
- [Deployment → Package artefact](../10-deployment/deployment.md#package-artefact-installed-release-gate)
  — the installed release gate the harness runs before a publish.
- [Frontend Architecture → Managed V2 surface](../07-frontend/architecture.md#managed-v2-surface)
  — the export commands, the managed batch controller and the cache fence that
  back the client-side table above.
- [Upload UI](../07-frontend/upload-ui.md) — the legacy upload modal and the
  managed batch dialog over the managed ingestion-batch routes.
- [Access control](../08-security/access-control.md) — the authorization model
  behind the gates above.
