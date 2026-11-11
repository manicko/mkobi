---
id: agent-verification-playbook
domain: reference
tags:
  - api
  - agent-first
  - verification
  - browserless
  - playbook
  - reference
related:
  - api-capability-inventory
  - error-handling-guide
  - swagger-guide
  - testing
---

# Agent Verification Playbook

## Purpose

This is the executable companion to the
[API capability inventory](api-capability-inventory.md). The inventory answers
*what* an agent can call and *which test proves it*; this playbook answers *how*
to run each capability end-to-end against a live stack without a browser.

Every recipe gives: preconditions, a disposable-identity bootstrap, the exact
HTTP calls (method, raw path with the shared `/api/v1` prefix, JSON body where
applicable), the expected success status and response model, the expected
RFC 9457 error `code` for the key negative cases, and the twin pytest module(s)
that prove the same pathway. An agent following a recipe should never have to
read the route or test tree to get a call right.

A coding agent is an ordinary API client: identical JWT auth, identical RBAC,
identical rate limits — no privileged access, no API keys, no bypasses.

## Main Concepts

- **Capability map is the inventory.** Endpoint, gate, response model, and twin
  test come from [api-capability-inventory.md](api-capability-inventory.md);
  recipes cite it and do not restate the full table.
- **Error contract is RFC 9457.** Every failure is `application/problem+json`
  with a stable `code` from the `ErrorCode` `StrEnum`. See
  [error-handling-guide.md](error-handling-guide.md).
- **Verification is browserless.** Recipes use `httpx` (any HTTP client works)
  against the live ASGI app; the twin pytest modules do the same over
  `ASGITransport`.
- **Isolation is per run.** Each pytest run creates and drops its own
  `bidb_test_<token>` database; the smoke recipe below does the same.

---

## Recipe 1 — Environment, conventions, and cleanup rules

**Purpose.** State the preconditions and the rules every other recipe assumes,
so agents stop rediscovering fixtures, run-token databases, and rate-limit
budgets.

**Preconditions.**

- Test stack up: `.\Makefile.ps1 test-up` (test-db on host port 15434, test-redis
  on 6381). The canonical gate is containerised: `.\Makefile.ps1 test` /
  `test-select`.
- **libmagic limitation.** The image installs `libmagic1`; the Windows host does
  not. Any module whose import graph reaches
  `src/mkobi/services/file_processing.py` fails to collect on the host with
  `ImportError: failed to find libmagic`. Canonical execution is therefore in the
  `test-app` container. Host-side `uv run pytest` works only for modules that do
  not reach that import.
- **No direct database access for agents.** The least-privilege `mkobi_app` role
  is the only application path; agents never receive DB credentials. Recipes
  reach state only through the API.

**Isolation rules.**

- Every pytest process resolves its own test database name
  `bidb_test_<run token>` (token from `MKOBI_TEST_RUN_ID` when set, otherwise a
  fresh `uuid4().hex[:8]`). The starter's name gate
  `^bidb_test(_[A-Za-z0-9]+)?$` refuses anything else.
- **Never share `MKOBI_TEST_RUN_ID` between concurrent runs**: they would share
  one database and the first to finish would drop it out from under the second.
- The test stack must be up for a host run (`tests/conftest.py` points at
  `localhost:15434` by default; export `TEST_DB_HOST_PORT` to move it, or set an
  explicit `DATABASE__PORT`, which always wins).

**Rate-limit budgets (dual-bound, fail-closed).** The limiter applies to agents
exactly as to humans; a scripted client that hammers auth surfaces locks itself
out. Per-identifier bounds (the peer ceiling is 10x, so a shared egress address
is not locked out by one user):

| Site | Path | Per-identifier bound | TTL |
|---|---|---|---|
| Login | `POST /api/v1/auth/login`, `/auth/login/form` | 5 | 300s |
| Refresh | `POST /api/v1/auth/refresh` | 10 | 300s |
| Register request | `POST /api/v1/auth/register-request` | 3 | 3600s |
| Upload | `POST /api/v1/upload/{dashboard_id}` | 100 (per uploader) | 3600s |
| Client errors | `POST /api/v1/client-errors` | 100 (per peer) | 3600s |

**Backoff expectation.** A `429` carries the RFC 9457 `code`
`RATE_LIMIT_EXCEEDED` and, when known, a `Retry-After` header. Scripted clients
must back off for at least `Retry-After`; identifiers are digested (SHA-256
prefix), so rotating accounts does not escape the per-peer bound.

**Temp-data cleanup.** Uploads stage under the per-user `platformdirs` tree; the
test harness redirects both staging bases under a per-run root and sweeps them
at session end. Agents must clean their own scratch; recipes never write outside
`.ai/tmp` for scratch artifacts.

**Error chain.** Parse failures via [error-handling-guide.md](error-handling-guide.md)
(the same RFC 9457 chain the frontend uses).

**Twin tests.** [docs/06-backend/testing.md](../06-backend/testing.md) is the
SSOT for the per-run database; `tests/conftest.py`; `Makefile.ps1` targets.

---

## Recipe 2 — Auth and session lifecycle

**Purpose.** Obtain and refresh a real JWT, read the session's identity, and end
the session. All later recipes use the access token minted here.

**Preconditions.** A user exists. Bootstrap a disposable admin with
`POST /api/v1/users/` (Recipe 3) from an existing admin; **never reuse a shared
stack's bootstrap admin** — mint your own identities per run.

**Calls.**

| # | Method and raw path | Body | Success | Response model |
|---|---|---|---|---|
| 1 | `POST /api/v1/auth/login` | `{"email": "...", "password": "..."}` | 200 | `TokenWithUser` |
| 2 | `POST /api/v1/auth/login/form` | form fields `username`, `password` | 200 | `TokenWithUser` |
| 3 | `GET /api/v1/auth/me` | — (Bearer) | 200 | `UserRead` |
| 4 | `POST /api/v1/auth/refresh` | — (httpOnly `mkobi_refresh_token` cookie) | 200 | `Token` |
| 5 | `POST /api/v1/auth/change-password` | `{"current_password","new_password","confirm_password"}` | 200 | `SuccessResponse` |
| 6 | `POST /api/v1/auth/logout` | — (Bearer + cookie) | 200 | `SuccessResponse` |

`login` sets the refresh cookie and returns the access token in the body. Send it
as `Authorization: Bearer <access_token>`. A successful `refresh` rotates the
cookie. `change-password` revokes every outstanding session for the user.

**Negative cases (RFC 9457 `code`).**

- `POST /auth/login` with a wrong password → 401 `AUTHENTICATION_FAILED`.
- `POST /auth/refresh` with no cookie → 401 `AUTHENTICATION_FAILED`.
- `POST /auth/refresh` with a revoked cookie → 401 `TOKEN_REVOKED`.
- `POST /auth/logout` then reuse of the access token → 401 `TOKEN_REVOKED`.

**Twin tests.** `tests/test_auth_api.py`, `tests/test_auth.py`,
`tests/test_token_revocation.py` (see the inventory's Auth section).

---

## Recipe 3 — Admin user management, temp passwords, registration

**Purpose.** Create users, change roles, activate/deactivate, trigger a password
reset, and read back the one-time temporary credential; plus the self-service
registration approve/reject flow.

**Preconditions.** An admin JWT (Recipe 2).

**Calls.**

| # | Method and raw path | Body | Success | Response model |
|---|---|---|---|---|
| 1 | `POST /api/v1/users/` | `{"email","password","role"}` | 201 | `UserRead` |
| 2 | `GET /api/v1/admin/users` | `?skip&limit` | 200 | `list[UserRead]` |
| 3 | `PATCH /api/v1/admin/users/{user_id}/role` | `{"role": "editor"}` | 200 | `UserRead` |
| 4 | `PATCH /api/v1/admin/users/{user_id}/active` | `{"is_active": false}` | 200 | `UserRead` |
| 5 | `POST /api/v1/admin/users/{user_id}/reset-password` | — | 200 | `CredentialIssuedResponse` |
| 6 | `POST /api/v1/admin/temp-passwords` | `{"retrieval_token": "<from #5>"}` | 200 | `TempPasswordResponse` |
| 7 | `POST /api/v1/auth/register-request` | `{"email"}` | 201 | `RegistrationRequestResponse` |
| 8 | `POST /api/v1/admin/registration-requests/{request_id}/approve` | — | 200 | `CredentialIssuedResponse` |
| 9 | `POST /api/v1/admin/registration-requests/{request_id}/reject` | — | 200 | `SuccessResponse` |

Notes for correct calls:

- **MG-2:** admin user *creation* lives at `POST /users/` (shared with the
  user-management flow); every *other* admin user operation lives under
  `/admin/users/{user_id}/*`. Use `PATCH` for role/active — `POST` to those paths
  answers `405`.
- A successful reset/approve returns `retrieval_token`; the temporary password
  is read back once via `POST /admin/temp-passwords` and then deleted. The GET
  variant `GET /admin/temp-passwords/{retrieval_token}` is deprecated (removed in
  release 1.0.9); prefer the POST.
- **Reset and deactivation revoke all of that user's tokens.** Re-login the
  target afterward before using its token.

**Negative cases.** `POST /auth/register-request` duplicate/rate → 422/429;
approve/reject a non-pending request → 409 `DUPLICATE_RESOURCE`; retrieval token
unknown or already used → 404 `NOT_FOUND`.

**Twin tests.** `tests/test_admin_user_management.py`,
`tests/api/test_temp_password_retrieval.py`, `tests/test_registration_flow.py`.

---

## Recipe 4 — Dashboard CRUD, access grants, managed/legacy discrimination

**Purpose.** Create and edit a dashboard, grant a viewer access, and tell a
managed (packaged) dashboard from a legacy one.

**Preconditions.** An admin JWT; for the viewer probe, a second (viewer) JWT and
a grant.

**Calls.**

| # | Method and raw path | Body | Success | Response model |
|---|---|---|---|---|
| 1 | `POST /api/v1/dashboards/` | `{"name","description?","config?","layout_id?"}` | 201 | `DashboardRead` |
| 2 | `GET /api/v1/dashboards/my` | `?skip&limit` | 200 | `list[DashboardSummary]` |
| 3 | `GET /api/v1/dashboards/{dashboard_id}` | — | 200 | `DashboardRead` |
| 4 | `PUT /api/v1/dashboards/{dashboard_id}` | `{"name"|... }` | 200 | `DashboardRead` |
| 5 | `POST /api/v1/dashboards/{dashboard_id}/access` | `{"user_id","dashboard_id","permission":"view"}` | 200 | `AccessGrantResponse` |
| 6 | `GET /api/v1/dashboards/{dashboard_id}/access` | — | 200 | `list[dict]` |
| 7 | `DELETE /api/v1/dashboards/{dashboard_id}/access/{user_id}` | — | 200 | `SuccessResponse` |
| 8 | `DELETE /api/v1/dashboards/{dashboard_id}` | — | 204 | — |

Notes:

- `POST /dashboards/` and `GET /dashboards/` are admin-gated; the current admin
  becomes the dashboard owner. `name` must be 3–100 chars of letters, numbers,
  spaces, and hyphens.
- The grant body's `dashboard_id` must match the path `{dashboard_id}` or the
  call answers 422 `VALIDATION_ERROR`.
- **Managed vs legacy:** a managed dashboard's `config.package_binding` is
  populated (Recipe 5); a legacy dashboard has no binding. Discriminate on that
  field, not on a separate endpoint.

**Negative cases.** `PUT /dashboards/{id}` as a viewer without an edit grant →
403 `PERMISSION_DENIED`; `GET`/`PUT` an unknown `dashboard_id` → 404 (the read
path also hides a foreign dashboard as 404, the 403/404 dual-signal).

**Twin tests.** `tests/test_dashboards_api.py`,
`tests/test_dashboards_access_api.py`; `tests/test_accessible_dashboard_filter.py`
for `/dashboards/my`.

---

## Recipe 5 — Package provisioning (preview / apply) and managed-write guards

**Purpose.** Provision or refresh the trusted Theiss packaged dashboard
definition, and confirm managed-field mutation is blocked.

**Preconditions.** An authenticated JWT. **MG-1:** package provisioning is an
API-only admin surface by design (no UI provisioning screen).

**Calls.**

| # | Method and raw path | Body | Success | Response model |
|---|---|---|---|---|
| 1 | `POST /api/v1/dashboards/packages/theiss/preview` | `{}` or `{"dashboard_id": "<uuid>"}` | 200 | `DashboardPackagePreview` |
| 2 | `POST /api/v1/dashboards/packages/theiss/apply` | `{}` (first time) | 200 | `DashboardPackageApplyResult` |
| 3 | `POST /api/v1/dashboards/packages/theiss/apply` | `{"dashboard_id": "<bound uuid>"}` | 200 | `DashboardPackageApplyResult` |

Notes:

- **First-time provisioning omits `dashboard_id`.** Apply then creates a *new*
  managed dashboard and returns its `dashboard_id`. Supplying a `dashboard_id`
  for a dashboard not already bound to the same package is refused with 422
  `VALIDATION_ERROR` (`"Only an existing instance of the same package can be
  synchronized"`). Subsequent applies pass the bound `dashboard_id` to sync; the
  result's `changed` is `false` when nothing moved.
- `preview` issues no `apply` commit; it returns the diff for the target dashboard.
  `apply` owns the single commit.
- **Programmatic provisioning is a service call or the two routes above — never a
  CLI.** `python -m mkobi.dashboard_packages` accepts only the `validate`
  subcommand (`src/mkobi/dashboard_packages/__main__.py`); it validates a packaged
  definition without opening a database and does not provision anything. In Python
  use `DashboardPackageService.preview` / `DashboardPackageService.apply`. The
  integration test
  `tests/dashboard_packages/test_package_v2_resource.py` uses that service path to
  assert the packaged Theiss resource is version `2.0.0`, that its definition hash
  changed, that the retained-data hash did **not**, and that a second apply reports
  `changed: false`.
- `acknowledge_data_invalidation` must be `true` when a retained-semantics change
  would invalidate published data; otherwise the apply is refused.
- **Managed-write guards:** direct `PUT /dashboards/{id}` of a package-owned
  field on a managed dashboard is blocked by `ManagedDashboardGuard`.

**Twin tests.** `tests/dashboard_packages/test_package_provisioning_api.py`,
`tests/dashboard_packages/test_package_lifecycle.py`,
`tests/dashboard_packages/test_package_managed_guards.py`.

---

## Recipe 6 — Processing config, graphs, layouts, filter binding, filter values

**Purpose.** Configure processing, create graphs and layouts, bind/unbind
dashboard filters, and enumerate a filter's distinct values with paging.

**Preconditions.** An admin/dashboard editor JWT (gates noted per call).

**Calls.**

| # | Method and raw path | Body | Gate | Success | Response model |
|---|---|---|---|---|---|
| 1 | `GET /api/v1/processing-configs/{dashboard_id}` | — | dashboard:view | 200 | `ProcessingConfigRead` |
| 2 | `PUT /api/v1/processing-configs/{dashboard_id}` | config body | dashboard:edit | 200 | `ProcessingConfigRead` |
| 3 | `DELETE /api/v1/processing-configs/{dashboard_id}` | — | dashboard:edit | 204 | — |
| 4 | `POST /api/v1/graphs/` | graph body | authenticated | 201 | `GraphRead` |
| 5 | `GET /api/v1/graphs/` | — | authenticated | 200 | `list[GraphRead]` |
| 6 | `POST /api/v1/dashboards/{dashboard_id}/graphs` | graph body | dashboard:admin | 201 | `GraphRead` |
| 7 | `GET /api/v1/dashboards/{dashboard_id}/graphs` | — | dashboard:view | 200 | `list[GraphRead]` |
| 8 | `POST /api/v1/layouts` | `{"name","definition"}` | authenticated | 201 | `LayoutRead` |
| 9 | `GET /api/v1/layouts` | — | authenticated | 200 | `list[LayoutRead]` |
| 10 | `POST /api/v1/dashboards/{dashboard_id}/filters` | filter binding body | dashboard:admin | 200 | `DashboardFilterBindResponse` |
| 11 | `GET /api/v1/dashboards/{dashboard_id}/filters` | — | dashboard:view | 200 | `list[dict]` |
| 12 | `GET /api/v1/dashboards/{dashboard_id}/filter-values` | `?filter_name&skip&limit` | dashboard:view | 200 | `FilterValuesResponse` |

Notes:

- **Global graphs CRUD (`/graphs/...`) is API-only by design (MG-1).**
- `GET /processing-configs/{id}` answers 404 `PROCESSING_CONFIG_NOT_FOUND` until
  a config is `PUT` — that is the empty state, not an error to retry.
- `filter-values` pages with `skip`/`limit` (≤1000) and returns
  `FilterValuesResponse{filter_name, values, total_values}`.

**Twin tests.** `tests/test_processing_config_boundary.py`, `tests/test_graphs.py`,
`tests/test_layouts.py`, `tests/test_dashboards_filters_api.py`,
`tests/test_filter_values_consistency.py`.

---

## Recipe 7 — Legacy upload → status → result → aggregated read

**Purpose.** Upload one CSV to a legacy dashboard, poll the processing task, and
read the served aggregates, including filter application and truncation flags.

**Preconditions.** An editor/admin JWT with access to the target dashboard
(`POST /upload/{id}` requires editor or higher). For a self-contained run, stage
the file under a per-user temp base redirected as
`tests/test_e2e_upload.py` does (patch `get_user_temp_dir` in both
`mkobi.api.routes.upload` and `mkobi.services.file_processing`).

**Calls.**

| # | Method and raw path | Body | Success | Response model |
|---|---|---|---|---|
| 1 | `POST /api/v1/upload/{dashboard_id}?mode=overwrite` | multipart `file=<csv>` | 201 | `UploadResponse` |
| 2 | `GET /api/v1/upload/status/{task_id}` | — | 200 | `ProcessingStatusResponse` |
| 3 | `GET /api/v1/upload/result/{task_id}` | — | 200 | `ProcessingResult` |
| 4 | `GET /api/v1/data/aggregated?dashboard_id={id}` | — | 200 | `AggregatedDataResponse` |
| 5 | same, with filters | `&filters={"category": ["A","B"]}` | 200 | `AggregatedDataResponse` |

Notes:

- **`mode` is lowercase `overwrite` or `append`** (`UploadMode` values), matching
  the `?mode=` query parameter. A capitalized value is refused.
- **OVERWRITE** fully recomputes the dashboard's aggregates; **APPEND** upserts
  new records onto the existing aggregate set without recomputing from the file.
- A scalar filter value is one `->>` equality; a `list` is a membership union; an
  empty list imposes no constraint. `metrics`/`dimensions` on each graph entry
  are the *post-alias* keys actually present; `returned_rows`/`total_rows`/
  `rows_truncated` report truncation.

**Negative cases.** Non-CSV/gz MIME → 415 `INVALID_FILE_TYPE`; oversize →
413 `FILE_TOO_LARGE`; more than 100 uploads/hour per uploader → 429
`RATE_LIMIT_EXCEEDED`; unevaluable filter value (e.g. a stored `range`) → 422
`VALIDATION_ERROR`; unknown `task_id` → 404 `NOT_FOUND`.

**Twin tests.** `tests/test_upload_api.py`, `tests/test_e2e_upload.py`,
`tests/test_data_endpoint.py` (plus `tests/test_mime_validation.py`,
`tests/test_aggregate_row_caps.py`, `tests/test_filter_payload_bounds.py`).

---

## Recipe 8 — Managed batch ingestion (create → members → finalize → Load/Cancel → clear)

**Purpose.** Drive the managed multi-file ingestion lifecycle end-to-end,
including the Load/Cancel fork.

**Preconditions.** A managed dashboard (Recipe 5). All seven operations
authorize inside `IngestionBatchService` (EDIT via `managed_target()`/`_batch`;
the status read enforces VIEW). Filenames are display text only — never server
paths.

**Calls.**

| # | Method and raw path | Body | Success | Response model |
|---|---|---|---|---|
| 1 | `POST /api/v1/dashboards/{dashboard_id}/ingestion-batches` | `{"members":[{"filename":"a.csv","extension":"csv"}]}` | 201 | `BatchStatus` |
| 2 | `PUT /api/v1/dashboards/{dashboard_id}/ingestion-batches/{batch_id}/members/{member_id}` | multipart `file=<csv>` | 200 | `BatchStatus` |
| 3 | `POST /api/v1/dashboards/{dashboard_id}/ingestion-batches/{batch_id}/finalize` | — | 202 | `BatchStatus` |
| 4 | `POST /api/v1/dashboards/{dashboard_id}/ingestion-batches/{batch_id}/load` | JSON with the observed integer `generation` and `warning_revision` | 202 | `BatchStatus` |
| 5 | `POST /api/v1/dashboards/{dashboard_id}/ingestion-batches/{batch_id}/cancel` | — | 200 | `BatchStatus` |
| 6 | `GET /api/v1/dashboards/{dashboard_id}/ingestion-batches/{batch_id}` | — | 200 | `BatchStatus` |
| 7 | `DELETE /api/v1/dashboards/{dashboard_id}/data` | — | 200 | `BatchClearResult` |

Notes:

- Extension must be `csv` or `csv.gz`; the declared filename must end in that
  extension. Batch members are declared up front (1–64), then streamed.
- **Load/Cancel fork:** after `finalize`, poll `GET .../{batch_id}`. The worker
  publishes automatically when no date overlap requires confirmation. Only an
  observed `awaiting_confirmation` state enables Load: submit that status's exact
  `generation` and `warning_revision` to accept the warning. Acceptance answers
  202/`queued` and advances generation; poll again. A later publication can require
  another confirmation. Do not send Load for an ordinary queued batch or hardcode
  the tuple. Stale or invalid transitions answer 400 `INVALID_TRANSITION`;
  missing required body fields answer 422.
  For example, a status with generation 4 and warning revision 2 requires
  `{"generation":4,"warning_revision":2}`.
- Cancel is available for live `admitting`, `queued`, `preparing` and
  `awaiting_confirmation` batches. Publishing, terminal or expired batches refuse
  cancellation with 400 `INVALID_TRANSITION`. Successful cancellation returns
  200/`cancelled`. Status remains the authority for per-member states, `counts`,
  `progress`, `published_revision` and `cleanup_status`.
- **Clear (`DELETE .../data`)** resets the dashboard's data only and bumps
  `data_state.reset_epoch`; stale jobs are fenced by the epoch.

**Negative cases.** Uploading a member twice → 400; more than the configured
member cap → 422 `VALIDATION_ERROR`; load with a stale generation → 400;
foreign-dashboard access → 404 (isolation).

**Twin tests.** `tests/dashboard_packages/test_batch_api.py`,
`test_batch_preparation.py`, `test_batch_publication.py`, `test_batch_recovery.py`.

---

## Recipe 9 — Managed queries: full query, options-only discovery, generation rebind

**Purpose.** Calculate managed charts and contextual option pages from one
coherent generation, discover option values with paging, and rebind on a
generation conflict.

**Preconditions.** A managed dashboard with published data (Recipes 5 + 8).

**Calls.**

| # | Method and raw path | Body | Success | Response model |
|---|---|---|---|---|
| 1 | `POST /api/v1/dashboards/{dashboard_id}/package-query` | `{"chart_ids": ["..."], "audience": "..."}` | 200 | `DashboardPackageQueryResponse` |
| 2 | same (options only) | `{"chart_ids": [], "options": [{"control_id":"...","offset":0,"limit":100}]}` | 200 | `DashboardPackageQueryResponse` |
| 3 | same (rebind) | `{..., "expected_generation": {"published_revision":1,"reset_epoch":0,"definition_revision":1,"fingerprint":"..."}}` | 200 / 409 | `DashboardPackageQueryResponse` |

Notes:

- `chart_ids` **omitted** means "all charts"; an **empty list** means "no charts"
  — an options-only discovery request. `audience` is required for chart queries
  and optional for options-only discovery. When supplied, it scopes other
  contextual option lists, such as Brand. The audience option list omits the
  current audience from its own scope so alternatives remain discoverable.
- Option pages carry `offset`/`limit` (≤200), `total_count`, and `validity`
  (`valid`/`invalid` selected values). Send `chart_ids: []` to avoid chart
  calculations during discovery.
- Project exactly `published_revision`, `reset_epoch`, `definition_revision` and
  `fingerprint` from the response's `generation` into `expected_generation` on the
  next request. Preserve the actual nullable `published_revision`; do not assume
  revision 1. Other response-generation fields are forbidden in this closed
  request object and cause 422. A stale four-field projection answers **409**
  `DASHBOARD_PACKAGE_GENERATION_CONFLICT`, so the client refreshes its generation.

**Twin tests.** `tests/dashboard_packages/test_dashboard_query_api.py`,
`test_dashboard_query_options.py`, `test_dashboard_query_calculations.py`.

---

## Recipe 10 — Permission negatives and the 403/404 dual signal

**Purpose.** Prove unauthorized probes are refused identically for an agent as
for a human, and observe `429`.

**Preconditions.** A viewer JWT (no grant) and an admin JWT; a dashboard the
viewer cannot edit.

**Probes.**

| Probe | Expected |
|---|---|
| Viewer `PUT /api/v1/dashboards/{id}` (no edit grant) | 403 `PERMISSION_DENIED` |
| Viewer `POST /api/v1/dashboards/{id}/access` | 403 `PERMISSION_DENIED` |
| Viewer `POST /api/v1/dashboards/{id}/graphs` | 403 `PERMISSION_DENIED` |
| Non-admin `GET /api/v1/admin/users` | 403 `PERMISSION_DENIED` |
| Non-admin `POST /api/v1/users/` | 403 `PERMISSION_DENIED` |
| `GET /api/v1/dashboards/{unknown_id}` | 404 `DASHBOARD_NOT_FOUND` |
| Cross-dashboard `graph_id` on `/data/aggregated` | 404 `GRAPH_NOT_FOUND` |
| Hammer login beyond 5 attempts | 429 `RATE_LIMIT_EXCEEDED` |

**Dual signal.** A resource the caller may not read is reported as 404, never
403, so existence is not probeable; a resource the caller may read but not
mutate is 403. Batch routes enforce authorization inside the service before any
mutation (see the inventory's service-gate rows).

**Twin tests.** `tests/test_dashboard_scope_access_sweep.py`,
`tests/test_resource_access_control.py`.

---

## Recipe 11 — State inspection: upload status, batch status, logs, health

**Purpose.** Inspect long-running state and operational health.

**Calls.**

| # | Method and raw path | Gate | Success | Response model |
|---|---|---|---|---|
| 1 | `GET /api/v1/upload/status/{task_id}` | authenticated (editor) | 200 | `ProcessingStatusResponse` |
| 2 | `GET /api/v1/dashboards/{id}/ingestion-batches/{batch_id}` | service:ingestion-batch(view) | 200 | `BatchStatus` |
| 3 | `GET /api/v1/admin/logs/` | admin | 200 | `list[ProcessingLogRead]` |
| 4 | `GET /api/v1/admin/logs/{log_id}` | admin | 200 | `ProcessingLogRead` |
| 5 | `GET /health` | anonymous | 200 | — |
| 6 | `GET /health/detailed` | admin | 200 | `dict[str, Any]` |

Notes:

- **`/health` and `/health/detailed` are root-mounted, NOT under `/api/v1`.**
  Call them at the origin (`/health`), not the prefixed base.
- `/health` is database-only and anonymous (the probe nginx and Docker gate on).
  `/health/detailed` is admin-only and reports DB, static files, Redis, and the
  stale-processing reconciler (liveness, lease state, counters).
- `/admin/logs/` filters by `dashboard_id`, `status_filter`, `date_from`/
  `date_to`, and pages with `skip`/`limit` (≤1000).

**Negative cases.** `/health/detailed` anonymously → 401; `/admin/logs/` as
non-admin → 403 `PERMISSION_DENIED`; unknown `task_id`/`log_id` → 404.

**Twin tests.** `tests/test_processing_logs.py`, `tests/test_health.py`
(plus `tests/test_data_worker.py` for upload status).

---

## Recipe 12 — Client error reporting and audit parity

**Purpose.** Report a client-side error (anonymous, rate-limited) and confirm
agent actions appear in the same audit trail as user actions.

**Calls.**

| # | Method and raw path | Body | Success |
|---|---|---|---|
| 1 | `POST /api/v1/client-errors` | `{"error": {"name","message","stack"}, "url", "userAgent", "timestamp"}` | 204 |

Notes:

- Anonymous, no auth. `error` is an object; `url`, `userAgent`, and `timestamp`
  are required strings. Value lengths are truncation ceilings, not rejection
  rules. A declared `Content-Length` above the ceiling is refused 413
  `FILE_TOO_LARGE`.
- Every operation an agent performs produces processing-log lines identical in
  shape to a user's, so `/admin/logs/` is the agent audit trail.

**Twin tests.** `tests/test_client_errors.py`.

---

## Recipe 13 — Client-side capabilities (export, managed batch controller)

**Purpose.** The capabilities an agent reaches without an HTTP call: exporting a
chart PNG or the dashboard PDF, and driving a managed ingestion batch through the
single-owner controller. This recipe exists because these are the parity anchors
that cannot be verified by a request/response pair — they are verified by fetching
the module and calling it. The callable → test map is
[API capability inventory → Client-Side Capabilities](api-capability-inventory.md#client-side-capabilities-no-backend-operation).

**Where they run.** Both are browser-targeted: the export pipeline needs the
Plotly `toImage` canvas and the `pdfmake` browser bundle, and the controller needs
`sessionStorage` for its write-intent record. They are therefore verified by
Vitest, host-native, not by pytest inside `test-app`:

```powershell
npm --prefix frontend run test -- src/features/dashboards/model/managedDashboardExport.test.ts src/features/upload/model/__tests__/useManagedBatchController.test.ts --coverage.enabled=false --maxWorkers=1
```

**Export — what to assert.**

- `createManagedExportCommands(ports)` returns `exportManagedChartPng` and
  `exportManagedDashboardPdf`; both take an already-accepted capture and return a
  typed artifact or a typed refusal with no bytes.
- One export may be in flight: a second call is refused `busy` unless it is
  `deferred`, in which case it queues.
- The PNG carries exactly one `iTXt` chunk, keyword `mkobi.export.snapshot.v1`,
  holding the snapshot from `captureManagedExportSnapshot`. The PDF carries the
  same string under `info.MKOBIExportSnapshotV1`.
- The PDF is planned (≤2 charts per page, measured title/context/status/caption
  lines, 9 pt label floor, ≤24 pages) and encoded in the browser; the screen, PNG
  and PDF figures share one builder but render through two typography profiles.
  There is no server-side export call to make: a recipe that "exports via the
  API" does not exist and would be wrong.

**Export artifact inspection (084 PNG, 085 PDF).** The artifacts are checked by
two independent host-native inspectors with their own parsers; they import no
production export module, so a symmetric defect in the writer cannot be imported
with the checker. Evidence is digest/count/boolean only — no labels, no snapshot
body, no `queryIdentity`.

```powershell
# PNG (084) — pass / refusal; exit 0 pass, 1 refusal, 3 usage/IO
npm --prefix frontend run inspect:png -- --png <file.png> --expect-snapshot <snapshot.json> --chart-id <id> [--evidence <out.json>]

# PDF (085) — build a real synthetic A3-landscape fixture with the production writer, then inspect it with Poppler
npm --prefix frontend run fixture:pdf -- --out .ai/tmp/export/dashboard.pdf --expect .ai/tmp/export/dashboard.expect.json
npm --prefix frontend run inspect:pdf -- --pdf .ai/tmp/export/dashboard.pdf --expect .ai/tmp/export/dashboard.expect.json --evidence .ai/tmp/export/dashboard.inspection.json
#   exit 0 pass · 1 artifact defect · 2 typed unavailable (names the missing tool) · 3 usage/IO
```

**Poppler is absent from this host and from every image the repository builds.**
`poppler-utils` is deliberately not added to any `Dockerfile` (every `FROM` is
digest-pinned). On such a host `inspect:pdf` returns the typed `unavailable`
verdict naming the first tool it could not run (`pdfinfo`), marks the checks that
needed it `skipped`, and exits `2` — it never passes and never crashes. For a
real check, the operator installs Poppler on `PATH` (or points
`MKOBI_POPPLER_BIN` at a bin directory) and records `pdfinfo -v`, `pdffonts -v`
and `pdftotext -v` as evidence.

The snapshot is read from the real `pdfinfo -custom` interface, which prints the
dotted application key (`mkobi.export.snapshot.v1`) as a top-level line and no
`Info:` header; the older handwritten object-graph fallback was retired once
`-custom` removed its last use. A PDF past the 64 MiB export ceiling and an
expectation past the 256 KiB metadata ceiling are refused (`pdf_too_large`,
`expectation_too_large`) before more than one byte past the ceiling is read. The
evidence keeps what Poppler **measured** (`measured.geometry`, `fonts`) apart from
what the plan **intended** (`layout_expected`, including `label_pt`), and records
the rendered type size as `raster_typography.status: unverified` — its
measurement belongs to the `G-EXPORT` browser/captured-placement gate.

The inspection test file has three kinds of proof. The **real end-to-end**
inspection runs the committed CLI against the actual binaries and is gated on all
three executables; **parser tests** drive the parsers with stdout shaped like the
tools print it (copied from a real Poppler 26.09.0 run); and **checker tests**
prove the bounds and defect verdicts from parsed output. The parser and checker
tests keep `fe-test` green without Poppler, but only the gated real run can
establish a pass.

**Managed batch — what to assert.**

- `createManagedBatchController` yields one owner per
  actor/dashboard/session-revision; a second creation is refused `already_owned`.
- The controller's network work is exactly the seven
  [ingestion-batch operations](api-capability-inventory.md#ingestion-batches-managed-seven-operations);
  it never retries and never replays a write whose outcome is unknown. Recipe 8
  covers the same routes directly over HTTP if a raw client is what you need.
- `byte 100` of a local transfer is not completion; only the server `BatchStatus`
  completes a member, a load or a batch.
- Hide and navigation never issue Load or Cancel; clear requires an explicit
  confirmation and a dashboard permission of EDIT or ADMIN.

**Twin tests.**
`frontend/src/features/dashboards/model/managedDashboardExport.test.ts`,
`frontend/src/features/dashboards/ui/managed/useManagedDashboardPdfAction.test.tsx`,
`frontend/src/features/upload/model/__tests__/useManagedBatchController.test.ts`,
`frontend/src/features/dashboards/inspection/png/inspectManagedChartPng.test.ts`,
`frontend/src/features/dashboards/inspection/pdf/inspectManagedDashboardPdf.test.ts`.

---

## Smoke validation record

Each recipe family above was **live-validated once on 2026-10-30** against the
test stack (`.\Makefile.ps1 test-up`), inside the `test-app` container, by a
scratch driver that created its own disposable database
`bidb_test_smoke_<token>`, applied Alembic migrations, booted the app in-process
with `httpx.AsyncClient(ASGITransport)`, drove real JWT logins through the
sequence below, then dropped the database and removed the scratch container. The
driver lived under `.ai/tmp` and was never committed.

| Recipe family | Representative call | Expected | Observed |
|---|---|---|---|
| Auth | `POST /auth/login` (+ form) | 200 `TokenWithUser` | 200 |
| Auth | `GET /auth/me` | 200 `UserRead` | 200 |
| Auth | `POST /auth/refresh` (no cookie) | 401 `AUTHENTICATION_FAILED` | 401 |
| Admin users | `POST /users/` (admin create) | 201 `UserRead` | 201 |
| Admin users | `POST /admin/users/{id}/reset-password` → `POST /admin/temp-passwords` | 200 → 200 `TempPasswordResponse` | 200 → 200 |
| Admin users | `PATCH /admin/users/{id}/role` | 200 `UserRead` | 200 |
| Dashboards | `POST /dashboards/` / `GET` / `PUT` | 201 / 200 / 200 | 201 / 200 / 200 |
| Dashboards | `POST /dashboards/{id}/access` | 200 `AccessGrantResponse` | 200 |
| Packages | `POST /dashboards/packages/theiss/preview` | 200 `DashboardPackagePreview` | 200 |
| Packages | `POST /dashboards/packages/theiss/apply` (`{}`) | 200 `DashboardPackageApplyResult` | 200 |
| Upload | `POST /upload/{id}?mode=overwrite` | 201 `UploadResponse` | 201 |
| Upload | `GET /upload/status/{task_id}` | 200 `ProcessingStatusResponse` | 200 |
| Upload | `GET /data/aggregated` | 200 `AggregatedDataResponse` | 200 |
| Filters | `GET /dashboards/{id}/filter-values` | 200 `FilterValuesResponse` | 200 |
| Batch | `POST` / `PUT member` / `POST cancel` / `GET` / `DELETE data` | 201 / 200 / 200 / 200 / 200 | 201 / 200 / 200 / 200 / 200 |
| Managed query | `POST /dashboards/{id}/package-query` (options-only) | 200 | 200 |
| Perm negatives | `PUT /dashboards/{id}` as viewer | 403 `PERMISSION_DENIED` | 403 `PERMISSION_DENIED` |
| Perm negatives | `GET /dashboards/{unknown}` | 404 | 404 |
| Processing config | `GET /processing-configs/{id}` (unset) | 404 | 404 |
| Logs / health | `GET /admin/logs/`, `/health`, `/health/detailed` | 200 / 200 / 200 | 200 / 200 / 200 |
| Logs / health | `GET /health/detailed` (anon) | 401 | 401 |
| Client errors | `POST /client-errors` | 204 | 204 |

**Result: 35 checked calls, 0 contract mismatches.** The smoke surfaced three
recipe-level facts now captured above (they are documented behaviour, not
defects): `mode` is lowercase; `/health*` are root-mounted; and first-time
package provisioning omits `dashboard_id`. The login rate limiter is real and
fail-closed — a fixed admin address inherited the previous run's attempt count in
the shared test Redis, which is why the driver mints a per-run admin address.

Scratch cleanup evidence: the smoke database was dropped (no `bidb_test_smoke*`
remained in the test cluster) and the scratch container was removed.

## Related Docs

- [API capability inventory](api-capability-inventory.md) — endpoint, gate,
  response model, and twin test per operation (this playbook's backbone), plus the
  client-side capabilities and the Python verification harnesses.
- [Testing](../06-backend/testing.md) — per-run databases, the browserless
  verification tiers, the known deliberate red signal and the explicit installed
  release gate.
- [Error handling guide](error-handling-guide.md) — RFC 9457 contracts and codes.
- [Swagger UI guide](swagger.md) — the interactive OpenAPI surface per tier.
- [Testing](../06-backend/testing.md) — per-run databases and the browserless
  verification tiers.
