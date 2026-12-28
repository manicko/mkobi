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
| Client errors | `POST /api/v1/client-errors` | 100 (per peer) | 3600s |

The legacy upload rate limit and its route were retired. The managed
ingestion-batch member `PUT` allowance and sliding window are owned by
[Import capacity → Limits and Recovery](../11-guides/docker-capacity.md#limits-and-recovery).

**Backoff expectation.** A `429` carries the RFC 9457 `code`
`RATE_LIMIT_EXCEEDED` and, when known, a `Retry-After` header. Scripted clients
must back off for at least `Retry-After`; identifiers are digested (SHA-256
prefix), so rotating accounts does not escape the per-peer bound.

**Temp-data cleanup.** Uploads stage in the per-user residence
`<UploadSettings.temp_dir>/users/<uuid>` under the configured staging root. The
test harness points the flat compatibility base at a per-run root
(`UPLOAD__TEMP_DIR` → `TEST_RUN_ROOT/legacy`, plus a per-run compatibility-cache
redirect into `TEST_RUN_ROOT/cache`); the per-user base is a child of that
configured root, so it needs no redirect of its own. The session-end sweep
resolves both bases and refuses the sweep when either one leaves the run root.
Agents must clean their own scratch; recipes never write outside `.ai/tmp` for
scratch artifacts.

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
  is read back once via `POST /admin/temp-passwords` and then deleted. The
  credential-bearing `GET /admin/temp-passwords/{retrieval_token}` variant is
  retired (task 287): it answers `404`, so a script that still issues it reads
  nothing and leaves the handle unclaimed for the POST.
- **Reset and deactivation revoke all of that user's tokens.** Re-login the
  target afterward before using its token.

**Negative cases.** `POST /auth/register-request` duplicate/rate → 422/429;
approve/reject a non-pending request → 409 `DUPLICATE_RESOURCE`; retrieval token
unknown or already used → 404 `NOT_FOUND`.

**Twin tests.** `tests/test_admin_user_management.py`,
`tests/api/test_temp_password_retrieval.py`, `tests/test_registration_flow.py`.

---

## Recipe 4 — Dashboard metadata CRUD, access grants, managed discrimination

**Purpose.** Create a dashboard from a trusted template package (Recipe 5),
update its metadata, grant a viewer access, and confirm it is managed.

**Preconditions.** An admin JWT; for the viewer probe, a second (viewer) JWT and
a grant; a template-bound dashboard created through package apply.

**Calls.**

| # | Method and raw path | Body | Success | Response model |
|---|---|---|---|---|
| 1 | `POST /api/v1/dashboards/packages/{package_key}/apply` | `{"name","description?"}` | 200 | `DashboardPackageApplyResult` |
| 2 | `GET /api/v1/dashboards/my` | `?skip&limit` | 200 | `list[DashboardSummary]` |
| 3 | `GET /api/v1/dashboards/{dashboard_id}` | — | 200 | `DashboardRead` |
| 4 | `PUT /api/v1/dashboards/{dashboard_id}` | `{"name"|"description"}` (metadata only) | 200 | `DashboardRead` |
| 5 | `POST /api/v1/dashboards/{dashboard_id}/access` | `{"user_id","dashboard_id","permission":"view"}` | 200 | `AccessGrantResponse` |
| 6 | `GET /api/v1/dashboards/{dashboard_id}/access` | — | 200 | `list[dict]` |
| 7 | `DELETE /api/v1/dashboards/{dashboard_id}/access/{user_id}` | — | 200 | `SuccessResponse` |
| 8 | `DELETE /api/v1/dashboards/{dashboard_id}` | — | 204 | — |

Notes:

- **Generic creation is retired.** `POST /api/v1/dashboards/` answers `405` on
  the surviving collection path; creation is template-only through package apply.
  `name` must be 3–100 chars of letters, numbers, spaces, and hyphens where the
  template apply boundary enforces it.
- `PUT /dashboards/{id}` is metadata-only: any `config`, `layout_id`,
  `template_release_id` or other undeclared key is refused `422` naming the field.
- The grant body's `dashboard_id` must match the path `{dashboard_id}` or the
  call answers 422 `VALIDATION_ERROR`.
- **Managed discrimination:** every product dashboard carries an activated
  `config.package_binding` (Recipe 5). A stored row with no binding is not a
  legacy product view: `DashboardView` fails closed with
  `DASHBOARD_UNBOUND_MESSAGE` and issues no data read.

**Negative cases.** `PUT /dashboards/{id}` as a viewer without an edit grant →
403 `PERMISSION_DENIED`; `GET`/`PUT` an unknown `dashboard_id` → 404 (the read
path also hides a foreign dashboard as 404, the 403/404 dual-signal); a
metadata payload carrying `config`/`layout_id`/`template_release_id` → 422.

**Twin tests.** `tests/test_dashboards_api.py`,
`tests/test_dashboards_access_api.py`; `tests/test_accessible_dashboard_filter.py`
for `/dashboards/my`.

---
## Recipe 5 — Package provisioning (preview / apply) and managed-write guards

**Purpose.** Provision or refresh the trusted Theiss packaged dashboard
definition, and confirm managed-field mutation is blocked.

**Preconditions.** An authenticated JWT for the routes below.

> **MG-1 corrected.** Package provisioning has a first-class UI: the
> **Admin → Dashboard Management → Create Dashboard** dialog requires a selected
> trusted template from a bounded package catalog and creates one new instance
> through one apply `POST`. There is no Blank mode or generic layout selector.
> The API surface below remains the programmatic path with the same business logic
> (Agent-First parity) and is what an agent should drive for headless checks.
> The generic graph/layout/filter routes are retired (Recipe 6).

**Calls.**

| # | Method and raw path | Body | Success | Response model |
|---|---|---|---|---|
| 0 | `GET /api/v1/dashboards/packages` | `?q&offset&limit` (admin) | 200 | `DashboardPackageCatalogPage` |
| 1 | `POST /api/v1/dashboards/packages/theiss/preview` | `{}` or `{"dashboard_id": "<uuid>"}` | 200 | `DashboardPackagePreview` |
| 2 | `POST /api/v1/dashboards/packages/theiss/apply` | `{}` (first time) | 200 | `DashboardPackageApplyResult` |
| 3 | `POST /api/v1/dashboards/packages/theiss/apply` | `{"dashboard_id": "<bound uuid>"}` | 200 | `DashboardPackageApplyResult` |
| 4 | `POST /api/v1/dashboards/packages/theiss/apply` | `{"name","description?"}` | 200 | `DashboardPackageApplyResult` |

Notes:

- **Catalog first.** `GET /dashboards/packages` is the admin-gated, bounded
  server-side search (`q` ≤200 on title/key, `limit` 1..100 default 20) that the
  UI picker uses; it is registered before the `/{dashboard_id}` route and lists
  manifest-only rows (`key`, `title`, `version`).
- **First-time provisioning omits `dashboard_id`.** Apply then creates a *new*
  managed dashboard and returns its `dashboard_id`. Supplying a `dashboard_id`
  for a dashboard not already bound to the same package is refused with 422
  `VALIDATION_ERROR` (`"Only an existing instance of the same package can be
  synchronized"`). Subsequent applies pass the bound `dashboard_id` to sync; the
  result's `changed` is `false` when nothing moved.
- **Creation accepts `name` and `description`.** `name` (3..100, Unicode) defaults
  to the manifest title; `description` (≤200) is creation metadata. Supplying
  `description` together with a `dashboard_id` is refused, because
  synchronization preserves stored metadata. A name that already exists is a
  `409 DUPLICATE_RESOURCE` (`application/problem+json`) with the whole apply
  rolled back.
- `preview` issues no `apply` commit; it returns the diff for the target dashboard.
  `apply` owns the single commit.
- **Synchronization safeguards (unchanged).** `apply` is not replay-safe: send it
  once, never retry a transport failure blindly (check `/dashboards/my` or
  `/dashboards/` for the instance instead), and keep the
  `acknowledge_data_invalidation` consent for retained-semantics changes.
- **Programmatic provisioning is a service call or the routes above — never a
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
- **Managed-write guards:** `PUT /dashboards/{id}` accepts only `name` and
  `description`; `config`, `layout_id` and `template_release_id` are refused with
  a field-level `422`. The generic graph/layout/filter/processing-config edit
  routes are retired and `ManagedDashboardGuard` refuses route-less generic
  mutations on managed rows.

**UI twin.** `frontend/src/features/admin/__tests__/DashboardManagement.test.tsx`
drives the real form, model and picker with the transport controlled. It is a
rendered integration test, **not** the live `G-ADMIN-CREATE` acceptance.

**Twin tests.** `tests/dashboard_packages/test_package_provisioning_api.py`,
`tests/dashboard_packages/test_package_lifecycle.py`,
`tests/dashboard_packages/test_package_managed_guards.py`,
`tests/dashboard_packages/test_package_catalog_api.py`.

---

## Recipe 6 — Retired Generic configuration surfaces (negative verification)

**Purpose.** Confirm the retired Generic configuration endpoints return the
retirement status with zero mutation, and that no caller can configure graphs,
layouts, filters, filter values or processing configs over HTTP.

**Preconditions.** An authenticated JWT (admin/editor as applicable).

**Probes.**

| # | Method and raw path | Expected | Side effects |
|---|---|---|---|
| 1 | `GET /api/v1/processing-configs/{dashboard_id}` | 404 | none |
| 2 | `PUT /api/v1/processing-configs/{dashboard_id}` | 404 | none |
| 3 | `DELETE /api/v1/processing-configs/{dashboard_id}` | 404 | none |
| 4 | `POST /api/v1/graphs/`, `PUT`/`DELETE /api/v1/graphs/{id}` | 404 | none |
| 5 | `GET /api/v1/graphs/`, `/api/v1/graphs/{id}` | 404 | none |
| 6 | `GET`/`POST /api/v1/dashboards/{dashboard_id}/graphs` | 404 | none |
| 7 | `POST`/`GET/PUT`/`DELETE /api/v1/layouts`, `/api/v1/layouts/{id}` | 404 | none |
| 8 | `POST`/`GET /api/v1/dashboards/{dashboard_id}/filters` | 404 | none |
| 9 | `DELETE /api/v1/dashboards/{dashboard_id}/filters/{filter_id}` | 404 | none |
| 10 | `GET /api/v1/dashboards/{dashboard_id}/filter-values` | 404 | none |
| 11 | `GET /api/v1/filters` (placeholder module) | 404 | none |
| 12 | `GET /api/v1/data/aggregated?dashboard_id={id}` | 404 | none |

Notes:

- The shared graph/layout/filter and processing-config services and tables remain
  route-less guarded internals for package apply, workers and shared query
  infrastructure; `/api/v1/filters` registers no route.
- Processing configuration, filters and layout are owned by the trusted template
  package and provisioned through package apply (Recipe 5). `ManagedDashboardGuard`
  refuses generic mutations on managed rows.
- A removed path runs no mutation: compare the dashboard's stored config/rows
  before and after the probes.

**Twin tests.** `tests/test_dashboards_api.py`,
`tests/test_package_managed_guards.py`, `tests/test_router_declarations.py`,
`tests/test_processing_config_boundary.py`.

---

## Recipe 7 — Retired legacy upload and aggregate-read surfaces (negative verification)

**Purpose.** Confirm the legacy upload/status/result and aggregate-read routes are
gone with no durable effect; the live write/read path is Recipe 8 (managed batch
ingestion) and Recipe 9 (managed query).

**Preconditions.** An editor/admin JWT; a managed dashboard (Recipe 5).

**Probes.**

| # | Method and raw path | Expected | Side effects |
|---|---|---|---|
| 1 | `POST /api/v1/upload/{dashboard_id}?mode=overwrite` | 404 | none |
| 2 | `GET /api/v1/upload/status/{task_id}` | 404 | none |
| 3 | `GET /api/v1/upload/result/{task_id}` | 404 | none |
| 4 | `GET /api/v1/data/aggregated?dashboard_id={id}` | 404 | none |
| 5 | `POST /api/v1/upload/{dashboard_id}/process` | 404 | none |

Notes:

- There is no legacy upload modal/client (`UploadModal`/`uploadApi` deleted) and
  no legacy aggregate read. The managed batch routes in Recipe 8 are the only
  data-write HTTP surface; the managed package-query in Recipe 9 is the only data
  read.
- A removed path creates no batch/processing log and writes no aggregate row.

**Negative cases.** Non-CSV/gz MIME on a managed member upload → 415
`INVALID_FILE_TYPE`; oversize → 413 `FILE_TOO_LARGE`; stale Load tuple → 400
`INVALID_TRANSITION`; missing member/batch → 404.

**Twin tests.** `tests/dashboard_packages/test_batch_api.py`,
`tests/dashboard_packages/test_package_managed_guards.py`,
`tests/test_mime_validation.py`, `tests/test_router_declarations.py`.

---
## Recipe 8 — Managed batch ingestion (create → members → finalize → Load/Cancel → clear)

**Purpose.** Drive the managed multi-file ingestion lifecycle end-to-end,
including the Load/Cancel fork.

**Preconditions.** A managed dashboard (Recipe 5). The capability read is gated on
the route by `require_dashboard_write_access`; the other seven operations
authorize inside `IngestionBatchService` (EDIT via `managed_target()`/`_batch`;
the status read enforces VIEW). Filenames are display text only — never paths.

**Calls.**

| # | Method and raw path | Body | Success | Response model |
|---|---|---|---|---|
| 1 | `POST /api/v1/dashboards/{dashboard_id}/ingestion-batches` | `{"members":[{"filename":"a.csv","extension":"csv"}]}` | 201 | `BatchStatus` |
| 2 | `PUT /api/v1/dashboards/{dashboard_id}/ingestion-batches/{batch_id}/members/{member_id}` | multipart `file=<csv>` | 200 | `BatchStatus` |
| 3 | `POST /api/v1/dashboards/{dashboard_id}/ingestion-batches/{batch_id}/finalize` | — | 202 | `BatchStatus` |
| 4 | `POST /api/v1/dashboards/{dashboard_id}/ingestion-batches/{batch_id}/load` | JSON with the observed integer `generation`, `warning_revision` and the report `report_digest` | 202 | `BatchStatus` |
| 5 | `POST /api/v1/dashboards/{dashboard_id}/ingestion-batches/{batch_id}/cancel` | — | 200 | `BatchStatus` |
| 6 | `GET /api/v1/dashboards/{dashboard_id}/ingestion-batches/{batch_id}` | — | 200 | `BatchStatus` |
| 7 | `DELETE /api/v1/dashboards/{dashboard_id}/data` | — | 200 | `BatchClearResult` |

Notes:

- Extension must be `csv` or `csv.gz`; the declared filename must end in that
  extension. Members are declared within the advertised capability (default 64,
  declaration ceiling 657, 500-file transfer qualification pending), read from
  `GET .../ingestion-batches/capabilities` and never mirrored by the client.
- **Load/Cancel fork:** after `finalize`, poll
  `GET .../{batch_id}`. The status carries a typed `overlap` report decided by the
  template's declared `append_policy` — currently `date_only` (Theiss and Demo):
  `none` publishes silently (disjoint bounds exit before the exact-date stage, and
  intersecting bounds with no shared represented date also yield `none`); a shared
  represented date yields `date_overlap` with `confirmation_required=true` and stops
  in `awaiting_confirmation`. Only an observed `awaiting_confirmation` state enables
  Load: submit that status's exact `generation`, `warning_revision` and
  `overlap.digest` — the digest is an echo of the report the operator saw, not a
  decision input. Do not assert a confirmation for `date_overlap` with
  `confirmation_required=false` (legacy informational notice, not used by current
  templates), and note `key_overlap` is reserved for the future full-key policy.
  Acceptance answers 202/`queued` and advances generation; poll again. A later
  publication can move the published revision and require another confirmation — an
  expected re-warning, not an error. Do not send Load for an ordinary queued batch or
  hardcode the tuple. A missing or stale tuple answers 400 problem+json
  `INVALID_TRANSITION` with `details.current_report`; other stale or invalid
  transitions answer 400 `INVALID_TRANSITION`; missing required body fields answer
  422. A repeated Load with an already-consumed tuple is refused the same way, so a
  retried batch never adds its values twice. Date-only mode runs no segment-key,
  full-key or hash probe.
  For example, a status with generation 4, warning revision 2 and
  `overlap.digest="abc"` requires
  `{"generation":4,"warning_revision":2,"report_digest":"abc"}`.
  The canonical contract, including the policy, identity rule and confirmation
  binding, is
  [Processing API → Processing Modes](../03-processing/processing-api.md#the-append-overlap-contract-product-wide-standard).
- Cancel is available for live `admitting`, `queued`, `preparing` and
  `awaiting_confirmation` batches. Publishing, terminal or expired batches refuse
  cancellation with 400 `INVALID_TRANSITION`. Successful cancellation returns
  200/`cancelled` and leaves every aggregate row, `published_revision` and `reset_epoch`
  untouched; the managed dialog's warning **Cancel upload** sends this same request.
  Status remains the authority for per-member states, `counts`, `progress`,
  `published_revision` and `cleanup_status`.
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
- Theiss V2 sends separate market and structure chart requests with the same
  applied scope and expected generation. A structure chart request carries
  `all_profile_years: true` and **no** `profile_year`; its response carries
  `profile_years` and one normal `ChartResult` per requested structure chart per
  available year in chart-order × year-ascending order (or one null-year `EMPTY`
  result per chart when `profile_years: []`). Market requests are unchanged, and
  options-only requests retain their existing shape (including the structure
  `profile_year` when present). Each request gets its own deadline and row
  budget; a combined request can hit the running total limit even when both
  separate requests pass. Verify the exact chart IDs, `profile_years`, per-entry
  `scope.profile_year`, generation and limit flags, and that an all-years
  response passes the client's response-echo validation (reject missing,
  unsorted, duplicate or non-integer `profile_years`, wrong chart repetition or
  per-entry year, and zero charts when requested charts exist).
- Project exactly `published_revision`, `reset_epoch`, `definition_revision` and
  `fingerprint` from the response's `generation` into `expected_generation` on the
  next request. Preserve the actual nullable `published_revision`; do not assume
  revision 1. Other response-generation fields are forbidden in this closed
  request object and cause 422. A stale four-field projection answers **409**
  `DASHBOARD_PACKAGE_GENERATION_CONFLICT`, so the client refreshes its generation.

**Interaction checks (tasks 369–374).** These record shipped behaviour, not a
compliance verdict; task 382 owns that report. A reviewer records the request
count, the response shape and the plot count for one draft edit and one Apply.

- `OptionControl.context_slots` is present on every option control and names the
  request slots that control's own option context reads. It is the only
  invalidation source: an edit re-asks its declared dependents, and when no
  dependent moved the one read is the edited multiselect's own candidate page.
- An options-only response (`chart_ids: []`) carries no chart result, states
  `coverage.coverage == "uncomputed"`, and returns observed bounds; no
  full-relation count is computed. A chart response keeps `observed_only` with
  exact counters, and an uncomputed count is never read as an observed zero.
- A draft edit on the managed host issues no request whose `chart_ids` is
  non-empty and re-plots nothing; Apply then re-plots each chart once. On a DEV
  build, `window.__mkobiPlotlyReactProbe` counts completed `Plotly.react` calls:
  reset it before the edit, let the option read settle, and record `count === 0`.
  The production bundle carries no probe (`typeof
  window.__mkobiPlotlyReactProbe === 'undefined'`); use the plot-subtree observer
  in Recipe 14 there.
- A profile-year click after the all-years structure payload is loaded sends
  **zero** `package-query` requests under the production `context_slots`
  declarations (which exclude `profile_year` from every control), changes no
  query key, paints the year control state before the chart redraw, then re-plots
  exactly the structure chart count and zero market charts. Zero plots occur on
  the control commit frame. The `DIA-2` fail-safe qualification applies: when a
  response lacks declarations (or names an unsupported slot), the client treats
  every slot including `profile_year` as read and a year change may issue an
  **options-only** (`chart_ids: []`) read, but never a chart read.
- All-years response validation is client-side (`requestManagedV2Query`): a
  valid response must echo sorted distinct integer `profile_years`, chart-order ×
  year-ascending result blocks matching `request.chart_ids` and each block's
  `scope.profile_year`, or the empty-years one-null-year-per-requested-chart
  form; the existing non-all-years exact sequence check stays unchanged.

```powershell
# A draft edit reaches no chart body and no chart read.
npm --prefix frontend run test -- --coverage.enabled=false ManagedDashboardView.test.tsx -t "a draft entity toggle re-renders no chart body and issues no chart read"
# Apply re-plots each chart exactly once, with no second pass.
npm --prefix frontend run test -- --coverage.enabled=false ManagedDashboardView.test.tsx -t "Apply after the draft edit re-plots each chart exactly once"
# All-years body/echo validation and key identity.
npm --prefix frontend run test -- --coverage.enabled=false managedDashboardApi.test.tsx
# Zero-request year switch and control-paint order on the shared contract suite.
npm --prefix frontend run test -- --coverage.enabled=false managedDashboardInteractionContract.test.tsx
```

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
| Viewer `POST /api/v1/dashboards/{id}/ingestion-batches` (no edit grant) | 403 `PERMISSION_DENIED` |
| Non-admin `GET /api/v1/admin/users` | 403 `PERMISSION_DENIED` |
| Non-admin `POST /api/v1/users/` | 403 `PERMISSION_DENIED` |
| `GET /api/v1/dashboards/{unknown_id}` | 404 `DASHBOARD_NOT_FOUND` |
| Viewer `GET /api/v1/dashboards/{foreign_id}` | 404 `DASHBOARD_NOT_FOUND` |
| Hammer login beyond 5 attempts | 429 `RATE_LIMIT_EXCEEDED` |
| Retired `POST /api/v1/dashboards/{id}/graphs` | 404 (retired path) |

**Dual signal.** A resource the caller may not read is reported as 404, never
403, so existence is not probeable; a resource the caller may read but not
mutate is 403. Batch routes enforce authorization inside the service before any
mutation (see the inventory's service-gate rows).

**Twin tests.** `tests/test_dashboard_scope_access_sweep.py`,
`tests/test_resource_access_control.py`.

---

## Recipe 11 — State inspection: batch status, health

**Purpose.** Inspect long-running managed state and operational health.

**Calls.**

| # | Method and raw path | Gate | Success | Response model |
|---|---|---|---|---|
| 1 | `GET /api/v1/dashboards/{id}/ingestion-batches/{batch_id}` | service:ingestion-batch(view) | 200 | `BatchStatus` |
| 2 | `GET /api/v1/dashboards/{id}/ingestion-batches/capabilities` | dashboard:edit | 200 | `BatchCapabilities` |
| 3 | `GET /health` | anonymous | 200 | — |
| 4 | `GET /health/detailed` | admin | 200 | `dict[str, Any]` |

Notes:

- **`/health` and `/health/detailed` are root-mounted, NOT under `/api/v1`.**
  Call them at the origin (`/health`), not the prefixed base.
- `/health` is database-only and anonymous (the probe nginx and Docker gate on).
  `/health/detailed` is admin-only and reports DB, static files, Redis, and the
  stale-processing reconciler (liveness, lease state, counters).
- The legacy upload status route (`GET /api/v1/upload/status/{task_id}`) and the
  admin processing-log routes (`GET /api/v1/admin/logs/`,
  `GET /api/v1/admin/logs/{log_id}`) were retired and answer `404`.
  `processing_logs` remains retained history for diagnostics.
- **Batch status is the one read that opts into the session refresh.** The status
  `GET` (call 1) is idempotent, so an expired access token may be refreshed and
  the same read replayed once; the six ingestion-batch writes treat a `401` as
  terminal and are never replayed. An expired token is omitted from the request
  without revoking the mounted view, and a failed refresh, a logout or an actor
  change keeps its fence.
- **`observation_window_seconds` is a hint, not a deadline.** When the status
  response carries it, it is the server's managed `job_timeout_seconds` + 300 s
  (2700 s under the B07 overlay). A client may use it to bound its own polling,
  clamped to 60 minutes and never above its finite read cap; it is absent, `null`
  or ignored the same way. See
  [Upload UI → Observation window](../07-frontend/upload-ui.md#observation-window).

**Negative cases.** `/health/detailed` anonymously → 401; unknown `batch_id` →
404; retired `upload/status` or `admin/logs` path → 404.

**Twin tests.** `tests/test_health.py`,
`tests/dashboard_packages/test_batch_api.py` (plus retained
`tests/test_processing_logs.py` for the log table).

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
- Operations produce processing-log rows identical in shape to a user's; those
  rows remain retained history for audit/diagnostics, while the admin log read
  HTTP routes were retired.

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
- The PNG carries exactly one `iTXt` chunk, keyword `mkobi.export.snapshot.v2`,
  holding the snapshot from `captureManagedExportSnapshot`. The PDF carries the
  same string under its `mkobi.export.snapshot.v2` `info` key.
- The PDF is planned (≤2 charts per page, measured title/context/status/caption
  lines, 9 pt label floor, ≤24 pages) and encoded in the browser; the screen, PNG
  and PDF figures share one builder but render through two typography profiles.
  A chart that cannot clear the floor at full population is exported at a bounded
  population and says so in its caption, so a dense artifact carries `Top N of M`
  rather than a refusal — the rule is owned by
  [Frontend Architecture → Export](../07-frontend/architecture.md#export-png-and-pdf).
  There is no server-side export call to make: a recipe that "exports via the
  API" does not exist and would be wrong.

For geometry checks, call the export commands with `sizing: 'content'` to use the
same bounded immutable render plan as the dashboard actions. Omitted or
`sizing: 'fixed'` preserves the explicit viewport contract. Use both existing
typography profiles when checking dense weekly labels: full numeric totals are
budgeted at their annotation font, and missing-total reasons stay in hover rather
than becoming inline sentences or zero. A decoder pass alone does not establish
visual fit; rasterize the actual PDF pages and inspect their labels and captions.

**Export artifact inspection (084 PNG, 085 PDF).** The artifacts are checked by
two independent host-native inspectors with their own parsers; they import no
production export module, so a symmetric defect in the writer cannot be imported
with the checker. Evidence is digest/count/boolean only — no labels, no snapshot
body, no `queryIdentity`.

```powershell
# PNG (084) — pass / refusal; exit 0 pass, 1 refusal, 3 usage/IO
# --chart-id must be the chart id the PNG was exported for: the repo's export
# fixture exports chart-H2-1.0 (G01), so that is the value its snapshot expects.
npm --prefix frontend run inspect:png -- --png C:\work\chart-H2-1.0.png --expect-snapshot C:\work\chart-H2-1.0.snapshot.json --chart-id chart-H2-1.0 --evidence C:\work\chart-H2-1.0.out.json

# PDF (085) — build a real synthetic A3-landscape fixture with the production writer, then inspect it with Poppler.
# Use absolute paths: npm --prefix runs the script with frontend/ as its CWD, so a
# shell-relative path would resolve against the wrong directory.
npm --prefix frontend run fixture:pdf -- --out C:\work\export\dashboard.pdf --expect C:\work\export\dashboard.expect.json
npm --prefix frontend run inspect:pdf -- --pdf C:\work\export\dashboard.pdf --expect C:\work\export\dashboard.expect.json --evidence C:\work\export\dashboard.inspection.json
#   exit 0 pass · 1 artifact defect (or a refused evidence destination that aliases an input) · 2 typed unavailable (names the missing tool) · 3 usage/IO
```

`fixture:pdf` writes a fixture; `inspect:png` and `inspect:pdf` are read-only.
Run the writer first when you need a PDF, and never present the two as one step.

There is no PNG writer script: an exported PNG comes from the browser export, so
`--chart-id` must match the id that export captured (a mismatch refuses
`chart_id_mismatch`). The example above uses `chart-H2-1.0`, the chart the repo's
export fixture renders; for another artifact, substitute the id it was exported
for, which the PNG's own snapshot metadata also carries.

Both inspectors refuse an `--evidence` destination that resolves to one of the files
they read (the artifact or the expectation): the CLI exits `1` with
`evidence_aliases_input` before any tool runs and before any write, and the inputs are
left byte-identical. File identity is resolved through the filesystem, so a relative
spelling, a symbolic link, a hard link and a case-differing spelling are refused as
well as the identical path.

**Poppler is absent from every image the repository builds.**
`poppler-utils` is deliberately not added to any `Dockerfile` (every `FROM` is
digest-pinned), so availability depends on the host. `inspect:pdf` needs all three of
`pdfinfo`, `pdffonts` and `pdftotext`; on a host without them it returns the typed
`unavailable` verdict naming the first tool it could not run (`pdfinfo`), marks the
checks that needed it `skipped`, and exits `2` — it never passes and never crashes. A
host that has only `pdfinfo` resolves that tool and then stops at `pdffonts`, again
exit `2`. For a real check, the operator installs Poppler on `PATH` (or points
`MKOBI_POPPLER_BIN` at a bin directory) and records `pdfinfo -v`, `pdffonts -v` and
`pdftotext -v` as evidence; the real pass recorded for this project ran on Poppler
26.09.0. The `MKOBI_POPPLER_BIN` directory is a candidate, not a proof: an override
that points at a missing executable is demoted to the same `tool_missing` verdict a
`PATH` lookup produces.

The snapshot is read from the real `pdfinfo -custom` interface, which prints the
dotted application key (`mkobi.export.snapshot.v2`) as a top-level line and no
`Info:` header; the older handwritten object-graph fallback was retired once
`-custom` removed its last use. A PDF past the 64 MiB export ceiling and an
expectation past the 256 KiB metadata ceiling are refused (`pdf_too_large`,
`expectation_too_large`) before more than one byte past the ceiling is read. The
evidence keeps what Poppler **measured** (`measured.geometry`, `fonts`) apart from
what the plan **intended** (`layout_expected`, including `label_pt`), and records
the rendered type size as `raster_typography.status: unverified` — its
measurement belongs to the `G-EXPORT` browser/captured-placement gate.

The inspection test file has three kinds of proof. The **real end-to-end**
suite (`REAL POPPLER: the fixture passes the actual toolchain`) runs the committed CLI
against the actual binaries and is gated on all three executables; the typed
availability cases run on three explicit host shapes — no Poppler, `pdfinfo`-only, and
the gated complete-toolchain smoke — built through `MKOBI_POPPLER_BIN`, so a host with
a partial toolchain still passes them; and **parser tests** drive the parsers with
stdout shaped like the tools print it (copied from a real Poppler 26.09.0 run) while
**checker tests** prove the bounds and defect verdicts from parsed output. The parser,
checker and availability cases keep `fe-test` green without Poppler, but only the
gated real run can establish a pass — a mocked or partial availability never counts as
one.

**Managed batch — what to assert.**

- `createManagedBatchController` yields one owner per
  actor/dashboard/session-revision; a second creation is refused `already_owned`.
- The controller's network work is exactly the seven managed operations it may
  call (not the capability read); see the
  [ingestion-batch operations](api-capability-inventory.md#ingestion-batches-managed-eight-operations);
  it never retries and never replays a write whose outcome is unknown. Recipe 8
  covers the same routes directly over HTTP if a raw client is what you need.
- `byte 100` of a local transfer is not completion; only the server `BatchStatus`
  completes a member, a load or a batch.
- Hide and navigation never issue Load or Cancel; clear requires an explicit
  confirmation and a dashboard permission of EDIT or ADMIN.
- A settled terminal attempt is retired before a new draft or an explicit Start,
  so a new admission is never refused as the previous batch's id;
  `awaiting_confirmation` and any unsettled or uncertain attempt release nothing.
- The observer freezes its window from the first settled healthy read: a usable
  `observation_window_seconds` replaces the 900 s legacy window (clamped to 60
  minutes), the cadence is 2 s for the first minute then 15 s, and the 300-read
  cap is shared and never raised by a hint. Exhausting the window or the cap
  pauses, never fails.

**Twin tests.**
`frontend/src/features/dashboards/model/managedDashboardExport.test.ts`,
`frontend/src/features/dashboards/ui/managed/useManagedDashboardPdfAction.test.tsx`,
`frontend/src/features/upload/model/__tests__/useManagedBatchController.test.ts`,
`frontend/src/features/upload/model/__tests__/managedBatchController.repeatedAdmission.test.ts`,
`frontend/src/features/dashboards/__tests__/managedDashboardActions.test.tsx`,
`frontend/src/features/dashboards/inspection/png/inspectManagedChartPng.test.ts`,
`frontend/src/features/dashboards/inspection/pdf/inspectManagedDashboardPdf.test.ts`.

---

## Recipe 14 — Staged browser acceptance target (populated V2, retained V1, unmanaged)

**Purpose.** Stage one disposable origin that serves the candidate's built frontend
over a populated set of three dashboards, hand its URLs to a browser reader, and let
that reader record the handoff as consumed. This is the only recipe that produces a
*target* rather than a call; the routes it hands over are the ordinary API and SPA
surfaces already inventoried, and no new backend operation is added. The `unmanaged`
route is a binding-less dashboard used by the harness to exercise the fail-closed
`DASHBOARD_UNBOUND_MESSAGE` state; there is no legacy unmanaged view.

**Preconditions.** A Docker-capable **host** shell with `npm` and `uv` (the `test-app`
image has no Docker CLI, so this cannot be driven from the test runner), a free loopback
port, and the repository at the revision to be looked at. The stage builds the frontend
itself (`npm --prefix frontend run build`, or `MKOBI_BROWSER_BUNDLE=<dist>` to supply
one), uses `mkobi/app:local` unless `--app-image` names an identity, and seeds with its
own synthetic inline admin (`stage-admin@example.com`); it reads nothing from the
environment that could point it at a real stack.

**Stage, retain, and hand off.** From the repository root, PowerShell 7+:

```powershell
uv run python -m tests.dashboard_packages.theiss_v2_browser_stage_driver `
  --workspace .ai/tmp/082-live --port 18100 --lifetime-minutes 240
```

The run refuses to start while an expired, unconsumed project from a previous stage
still owns resources, and names the teardown that clears it. It copies the candidate
bundle and writes `docker-compose.stage.yml` into `--workspace`, starts the project
(`app`, `db`, `redis`, `rq-worker`; the render waits on health), seeds in-process
against the staged data, publishes through the public batch API and the worker, proves
the three shapes over the staged socket, fetches every route, records liveness, and
writes `browser-handoff.json` (`mkobi.theiss.v2.presentation-handoff/v1`) **only after**
re-reading every recorded id from the live origin. Its stdout carries the handoff path,
project, origin, the five browser routes (`login`, `dashboards`, `owned`,
`retained_v1`, `unmanaged`), the bundle digest, the lifetime block and the
exact teardown command. The artifact's `browser.routes` map adds `shell` (the same
URL as `owned`) and `api` (the `/api/v1` prefix, which serves no document) to those
five; see the `routes` list below.

`--teardown` retires the project at the end instead of retaining it; the default is to
leave it **retained** for the next reader.

**The handoff artifact.** `browser` carries:

- `project` (`mkobi-082-stage` by default) and `origin` (`http://127.0.0.1:<port>`);
- `routes` — the **five** routes a browser opens, each of which answered `200
  text/html` before the artifact was written: `login` (`/login`), `dashboards`
  (`/dashboards`), `owned` (`/dashboard/<owned id>`), `retained_v1`
  (`/dashboard/<retained V1 id>`), `unmanaged` (`/dashboard/<unmanaged id>`) — plus
  `shell` (the same URL as `owned`) and `api` (the `/api/v1` prefix, which serves no
  document of its own);
- `bundle` — the candidate bundle's `sha256`, file count, origin and the `spa_mount` directory it is served from;
- `lifetime` — `started_at`, `expires_at`, `lifetime_minutes`, `clock: UTC`,
  `teardown_due` and `project`. `expires_at` is always `started_at + lifetime_minutes`
  and is refused if it is not;
- `consumed` and `consumed_sidecar` — the consumption record and the sidecar's path;
- `liveness` — the last probe (health, per-route status, per-service state), with
  `retained: true` only when every one of them was healthy.

The populated dashboards, their stored bindings, publication counts, the derived G11
centres and the V1 shape proof live beside it (`dashboards`, `role_generations`,
`expected_centres`, the socket `proof`), so the expected centres are read from
returned data rather than from a constant.

**Bounded lifetime.** The retention rule recorded in the artifact is
`the stage must be torn down at or before expires_at, or when the handoff is
consumed`. `--lifetime-minutes` sets it (default 120); the default stage hands over
240 minutes.

**Consume — write the sidecar.** The reader that takes the handoff records it without
touching the artifact:

```powershell
uv run python -m tests.dashboard_packages.theiss_v2_browser_stage_driver `
  --workspace .ai/tmp/082-live --consume codex `
  --evidence "the acceptance captures for these three dashboards"
```

That writes `browser-handoff.consumed.json` next to `browser-handoff.json` with
`{at, by, evidence}`. The artifact stays byte-stable; a consumed target no longer blocks
a later stage. To look before consuming, `--verify-only` re-fetches every recorded route,
prints each service state, the health status and the recorded lifetime, and writes
nothing.

**Interaction acceptance on the `owned` route (DAI-01).** The check is the
executable contract suite in step 4. Steps 1–3 are optional rendered evidence: the
staged bundle is a production build, so the DEV-only plot probe is absent and a
browser observation can only corroborate the suite. Open `routes.login`, sign in,
open `routes.owned`, choose an audience and Apply, and wait until every
`[data-testid^="managed-chart-card-"]` shows a plot. Record the origin, the
dashboard id, the bundle digest and the numbers below. This records current
behaviour; the compliance verdict is task 382's.

1. **Optional rendered evidence — draft edit, no chart request, no plot
   render.** In the page console,
   install a plot-subtree observer and clear the resource log:

   ```js
   window.__plotMutations = 0
   window.__plotObserver = new MutationObserver((records) => {
     window.__plotMutations += records.length
   })
   const plots = document.querySelectorAll(
     '[data-testid^="managed-chart-card-"] .js-plotly-plot')
   plots.forEach((plot) => window.__plotObserver.observe(plot, {
     subtree: true, childList: true, attributes: true, characterData: true,
   }))
   plots.length        // record this: it must be non-zero and cover every card
   performance.clearResourceTimings()
   ```

2. In DevTools Network, enable **Preserve log** and filter `package-query`.
   Toggle one value in a multiselect (for example Entities) and wait for the
   control to settle. Then record:

   ```js
   window.__plotObserver.disconnect()
   window.__plotMutations   // must be 0
   ```

   - exactly one `POST …/package-query`, with `chart_ids: []` — the edited
     multiselect's own candidate page, or its declared dependents; and **no**
     request with a non-empty `chart_ids` since the log was cleared;
   - Apply enabled and no `managed-apply-pending` notice.

3. **Optional rendered evidence — profile-year switch, zero requests and paint
   order.** After the initial Apply has loaded all structure charts and the
   all-years payload, clear the resource log and record the `Plotly.react`
   probe count (DEV) or reinstall the plot-subtree observer (production). Click
   one year button; record the `aria-pressed` change timestamp/observed state
   before any plot mutation, confirm **zero** `package-query` requests on the
   switch, and after the reveal confirm only the structure chart count of
   `Plotly.react` calls/plot bursts and zero market-chart mutations. Record the
   `profile_years` list, the all-years request count (one per structure context),
   and whether a missing-declaration fail-safe options-only read occurred.

4. **Optional rendered evidence — Apply available for an unaffected pending read,
   blocked for an unknown affected value.** Throttle the network in DevTools (for
   example 2–3 s latency), then:
   - edit Entities again. Its own page read is display-only: while it is in
     flight, record `managed-apply` **enabled** and `managed-apply-pending`
     **absent**.
   - edit Category. Its declared dependents (audience, entities, profile) are
     re-read: while that read is in flight, record `managed-apply` **disabled**
     and `managed-apply-pending` **present**; after it settles, enabled again.

5. **The check — run the interaction contract suite.** The suite is
   template-agnostic over the shared managed surface:

   ```powershell
   .\Makefile.ps1 fe-test-fast managedDashboardInteractionContract.test.tsx
   ```

   Record the suite result and these cases by name:

   - `a draft edit issues no chart read and produces no plot render while the applied inputs stand`
     — a draft edit issues no chart request and leaves the plot-render count and
     the plotted figure unchanged;
   - `re-reads no declared dependent on an entity toggle and keeps Apply available`
     and `keeps Apply available while a pending request concerns no affected selection`
     — an unaffected selection is not revalidated, and Apply stays enabled with no
     pending notice while that display-only read is in flight;
   - `re-reads exactly the declared dependents of a category edit and blocks while they are unknown`
     and `blocks Apply outright when an affected value is reported invalid` — an
     unknown or invalid affected value disables Apply and shows
     `managed-apply-pending`.

   The remaining cases pin the rapid-edit guard (`rapid edits across three controls
   never reach a chart read or a plot render between them`), the declared-only
   dimension-mode re-read, out-of-order safety, the applied-only export capture,
   the zero-request structure-year switch with the control painted before the
   structure-only plot render, the presented-year export capture and the
   missing-declaration fail-safe. A red case is a reintroduced draft-driven read
   or render, a client-inferred invalidation, a whole-store gate or a
   stale-evidence write. This is regression protection under task 377 and plan
   105, not verified compliance; task 382 owns that verdict.

**Teardown.** Retire the target with its own recorded command, which touches only that
project; then prove its network is gone. The stage's own check is
`stage.require_absent_network(project)`.

```powershell
docker compose -p mkobi-082-stage -f .ai/tmp/082-live/docker-compose.stage.yml down -v --remove-orphans
docker network ls --filter name=mkobi-082-stage --format '{{.Name}}'   # prints nothing
```

Nothing in this recipe may be read as release authorization: the target is synthetic
data on disposable volumes, it closes no gate, and it is not a statement about a tagged
commit — the handoff records the HEAD and the working-tree dirty state it was built from.

**Twin tests.** `tests/dashboard_packages/test_theiss_v2_browser_stage.py`,
`tests/dashboard_packages/test_theiss_v2_browser_lifetime.py`,
`tests/dashboard_packages/test_theiss_v2_browser_targets.py`,
`tests/dashboard_packages/test_theiss_v2_browser_seeding.py`. The guard, the render and
the handoff contract are covered in-container; the live stage itself is operator-driven
because it needs Docker.

---

## Recipe 15 — Same-dashboard rollback across two image variants (live)

**Purpose.** Prove that **one** dashboard advances revision **1 → 2 → 3** through the
public `preview`/`apply` routes while only its resource image changes — a deploy
of V1, then of V2, then back to V1 — with its identity and published data
preserved across both switches. This is the only recipe whose subject is a
*deployment event* rather than a call sequence; the two-image switch exists
because the registry resolves one fixed package key, so the way to change the
served resource of a live binding is to change the image behind it.

**Preconditions.** A Docker-capable **host** shell (the `test-app` container has
no Docker CLI), the repository at the revision under test, and the locally built
`mkobi/app:local` image (override with `MKOBI_LIVE_ROLLBACK_APP_IMAGE=<image>`).
The driver builds both variants itself and refuses to start while the target
project already owns containers or volumes.

**The two image variants, at the real registry anchor.** Both variants build
`FROM` the same base application image, so the application revision and runtime
dependencies are shared; each supplies the resource that the image's own
`mkobi/dashboard_packages/theiss` anchor serves. The registry
(`src/mkobi/dashboard_packages/registry.py`) accepts only the fixed key
`"theiss"`, and host `src/` is mounted at `/opt/mkobi-src:ro` — never over
`/app/src` — so the served resource is always the one **inside the image**.

| Variant | Local tag | Overlay at `/app/src/mkobi/dashboard_packages/theiss` |
|---|---|---|
| `v1` | `mkobi/theiss-rollback:v1` | the committed frozen V1 resource (`tests/dashboard_packages/fixtures/theiss_frozen_v1`), manifest `1.0.0`, no `entity_scope_v2` |
| `v2` | `mkobi/theiss-rollback:v2` | none — the base image's own distributed resource, manifest `2.0.0`, with `entity_scope_v2` |

Record the immutable image ids and verify the resource fingerprints **inside each
image** (`load_dashboard_package('theiss')`); the driver does both and refuses
when a variant does not report the expected definition. Both variants share one
data-contract fingerprint, which is what makes the reverse **ack-free**.

**Retained named volumes.** The project's `postgres_data`, `app_data` and
`redis_data` volumes are created once and never recreated by a switch. A switch
runs `docker compose -p <project> -f <compose> up -d --no-deps --wait
--force-recreate app rq-worker` (with `MKOBI_ROLLBACK_VARIANT_TAG=<tag>`); `db`,
`redis` and `migrate` keep their original image ids, and the retained volumes and
rows survive.

**Worker settle before each swap.** A live batch keeps the worker busy after it
publishes, so the driver waits until the deployed worker's own queue shows
`pending = 0`, `started = 0`, `scheduled = 0` before it recreates the pair. A
switch that outruns the worker would move the binding under an in-flight batch
and make the transition unattributable.

**Run.** From the repository root, PowerShell 7+:

```powershell
uv run python -m tests.dashboard_packages.theiss_v2_live_rollback_stage
```

The driver writes its evidence to `.ai/tmp/096-live-rollback/live-rollback-evidence.json`,
starts the project on V1, provisions one dashboard and publishes synthetic data
through the public batch API and the worker, then:

1. **baseline (V1)** — definition revision 1, frozen-V1 fingerprint, published
   revision 1, epoch 0, the retained rows and the V1-shaped query answered `200`;
2. **forward (V1 → V2)** — `POST /api/v1/dashboards/packages/theiss/preview` with
   `{"dashboard_id": "<id>"}` → `200`, `requires_acknowledgement: false`,
   `definition_revision` 2; `POST …/apply` → `200`, `changed: true`;
3. **reverse (V2 → V1)** — the same two calls after the second switch →
   `definition_revision` 3, ack-free, `changed: true`, the V1-shaped query
   answered `200` again.

After **both** transitions a stale pre-switch generation is refused `409` with
code `DASHBOARD_PACKAGE_GENERATION_CONFLICT` and `definition_only: true` (only
the definition identity differs, so the fence is not an epoch side effect).
Because the forward and reverse V1/V2 resources differ only in presentation and
the `entity_scope_v2` capability, the reverse needs no acknowledgement.

**Teardown.** The driver tears the project down on success **and** after a
failure, then proves its network and volumes are gone:

```powershell
docker compose -p mkobi-088-candidate -f .ai/tmp/096-live-rollback/v1-docker-compose.rollback.yml down -v --remove-orphans
docker network ls --filter name=mkobi-088 --format '{{.Name}}'    # prints nothing
docker volume  ls --filter name=mkobi-088 --format '{{.Name}}'    # prints nothing
```

`mkobi-088-candidate` is the 088 disposable project name, and the `mkobi-088-`
prefix is required; the driver refuses to touch `mkobi`, `mkobi-test`,
`mkobi-test-tqpilot-*`, `mko-bazuna-*` or a foreign service.

**Scope.** This is release-adjacent evidence for the same-dashboard rollback
milestone, not release approval: the data is synthetic, it closes no gate, and it
authorizes no production activation. The prepared-batch fence cannot be held
across a live switch (the worker consumes the batch first), so its evidence stays
cited to the in-process 088 rehearsal rather than claimed here.

**Twin tests.** `tests/dashboard_packages/test_theiss_v2_live_rollback_stage.py`
pins the build plan, the anchor, the switch command, the `1 → 2 → 3` sequence and
the fence verdicts daemon-free; `tests/dashboard_packages/test_theiss_v2_package_rollback.py`
covers the in-process reverse. Both run in-container; the live driver needs a
Docker host and is operator-run.

---

## Recipe 16 - Performance qualification: PO-owned manual start and revision-pinned handoff

**Purpose.** Start the approved hosted performance qualification lane as the
Product Owner and hand off an identifiable, revision-pinned run to an agent
without giving agents write or dispatch authority. This recipe defines the
PO-owned start and the handoff contract only. The read-only `GH_READ_TOKEN`
evidence commands and permission checks are owned by **task 521** and are
added to this playbook by that task; the binding decision and credential scope
are in the [519 PO capacity decision](../../.ai/research/519-po-capacity-decision.md).

**Authority and scope.** Per the 519 decision and its 2026-12-20 correction:

- the runner is a standard GitHub-hosted `ubuntu-24.04` Actions runner only;
  no dedicated/self-hosted runner is procured;
- the trigger is manual `workflow_dispatch` by the Product Owner only. Agents
  never push, dispatch, rerun or cancel a hosted run and must not use
  `GH_READ_TOKEN` to start one; `GH_READ_TOKEN` is a read-only evidence
  credential supplied by the Product Owner;
- the **corrected revision alone** is qualified with a pinned manifest and a
  disposable origin. No previous revision is checked out or compared in
  PERF-03; task 515 owns the regression comparison suite;
- `mode: smoke` (default) is a bounded synthetic suitability smoke; it is not
  capacity evidence. `mode: first-stage` carries the approved 60-90 minute
  contract (1x baseline, read at 3x, FRESH, APPEND, one concurrent-load
  scenario) and is owned by task 510. The full four-hour matrix, 10x/30 s
  claims and task 362 continuation are not authorized.

**Preconditions (Product Owner-owned).**

- The workflow `.github/workflows/performance-qualification.yml` is present on
  the default branch, and any required branch-protection approval is resolved.
- The intended revision ref is available and its exact 40-character commit SHA
  is known.
- For `first-stage`, the task 510 manifest is committed at that revision and
  its repo-relative path is known; its budget is in the approved 3600-5400
  second range and it declares exactly the five approved cells. The manifest
  does not embed its own revision SHA: the run binds the exact checked-out
  revision, `manifest_path` and the manifest file SHA-256, and an embedded
  `revision_sha` field is rejected.

**Start (Product Owner only).** From a Product Owner-authenticated GitHub
session, open Actions → `performance-qualification` → Run workflow and select
the intended ref. Supply the bounded inputs:

| Input | Value |
|---|---|
| `mode` | `smoke` (default) or `first-stage` |
| `revision_sha` | exact 40-hex SHA of the intended ref; must equal the dispatched `github.sha` |
| `manifest_path` | empty for `smoke`; repo-relative manifest path for `first-stage` |

The workflow validator reads raw dispatch inputs from the event payload and
emits only validated values as step outputs; checkout, suitability (including
the first-stage manifest path), run and artifact naming consume those outputs.
Record immediately, from the authenticated run: repository, workflow name
(`performance-qualification`), ref, dispatched `revision_sha` / `github.sha`,
mode, `manifest_path` (when present), run ID, run attempt, run URL and the
triggering actor/time. A manual rerun creates a new attempt and must be
recorded as its own run attempt.

**Revision-pinned handoff.** Hand off — or retrieve through the read-only
task 521 procedure — only a run that exists for the exact intended revision.
The handoff record carries:

- repository, workflow `performance-qualification`, event `workflow_dispatch`,
  workflow SHA (`github.sha`), `revision_sha`, ref, mode, `run_id`,
  `run_attempt`, job name, conclusion and run URL;
- the single sanitized artifact
  `performance-qualification-<mode>-<run_id>-<run_attempt>` (7-day retention)
  and the SHA-256 of each present file: `dispatch.json`, `suitability.json`,
  `result.json`, `cleanup.json`;
- suitability verdict and failures, `manifest_path` (for first-stage),
  `manifest_sha256` and the checked-out revision binding, noise status
  (`stable`/`rejected`/`unavailable`), cleanup passed flag, and any blocker
  code with its owner;
- runner class/image and observed usable disk from `suitability.json`,
  including peak/minimum free values and the effective scratch budget from
  `result.json`; smoke timings are labelled suitability evidence with
  `capacity_claim: none`.
- an unproved teardown must retain the run-scoped env file/secret directory
  for the always-cleanup step; if cleanup still fails, record the failure
  rather than reporting a clean run. Invalid dispatch inputs emit only
  bounded error details and validation booleans in `dispatch.json`, never the
  raw rejected values.

Evidence rules:

- Queued, skipped, cancelled, absent, stale, mismatched-revision or
  inaccessible evidence is not success. Never infer hosted proof from a local
  smoke; local runs are labelled `runner.class: local`. The run step
  re-applies the live hosted-runner/dispatch checks and re-verifies a supplied
  suitability report against the current dispatch SHA, each checkout's own
  Git worktree root, both checkout heads and the
  workflow/run/attempt/ref/repository identity; a stale, mismatched or
  malformed report fails closed with exit `2` before any smoke or first-stage
  executor runs.
- A missing or unsuitable smoke blocks progression and returns to the Product
  Owner with the exact failure. A `first-stage` run with a missing 510
  manifest or cell scenario reports exit `4` with explicit blockers owned by
  task 510; it is not a capacity result.
- The Product Owner start is the only authorized trigger. A future push or
  pull-request trigger requires separate Product Owner approval.

**Twin tests and local reproduction.** The workflow policy, compose override
and runner are covered by `tests/test_performance_qualification_workflow.py`
and `tests/test_qualification_runner.py`. See
[Testing · Hosted performance qualification lane](../06-backend/testing.md)
for the workflow inputs, measured disk envelope, mode/cell rules and local
reproduction commands.

---

## Recipe 17 — Read-only GitHub Actions evidence with GH_READ_TOKEN

**Purpose.** Retrieve and verify evidence from a Product Owner-dispatched
`performance-qualification` run without write authority. Task 521 qualifies the
PO-provided `GH_READ_TOKEN` environment credential; the PO-owned start and the
revision-pinned handoff contract are in Recipe 16 above, and the binding
decision is in the [519 PO capacity decision](../../.ai/research/519-po-capacity-decision.md).
The `gh` CLI already reads runs, jobs, logs and artifacts, so no helper or
collector is added. Nothing in this recipe authorizes push, dispatch, rerun,
cancel, workflow edits or secret changes.

**Token handling (read-only, fail closed).** `GH_READ_TOKEN` is a
Product-Owner-supplied system environment variable. The agent shell inherits it;
its value is never printed, echoed, stored, committed, written into a report,
artifact or log, or interpolated into a command line.

- Fail closed when the variable is absent instead of falling back to a stored
  `gh auth` login or another write-capable credential. Never run `gh auth
  login`, `gh auth token`, `gh auth refresh` or `gh auth setup-git`.
- Map it to process-local `GH_TOKEN` only inside a single limited shell process
  and only for the explicit repository `manicko/mkobi` (`--repo manicko/mkobi`
  or an explicit `repos/manicko/mkobi/...` API path). Remove the process-local
  `GH_TOKEN` after use.
- Validate the inherited credential with harmless read requests only; make no
  write probe. Fine-grained repository **Actions Read** (run, jobs, artifacts)
  and **Contents Read** (repository and workflow content) are sufficient; the
  verified run succeeded with exactly those two read scopes.

PowerShell 7+ example that fails closed, maps the credential for the process
only, exercises harmless reads and removes the local variable:

```powershell
if (-not $env:GH_READ_TOKEN) { throw 'GH_READ_TOKEN is not set; fail closed, do not use a stored credential' }
$env:GH_TOKEN = $env:GH_READ_TOKEN
try {
  # Actions Read: GET a run, its jobs and its artifacts
  gh api repos/manicko/mkobi/actions/runs/50656923356 --jq '{id, status, conclusion}'
  gh api repos/manicko/mkobi/actions/runs/50656923356/jobs --jq '.jobs[] | {id, name, status, conclusion}'
  gh api repos/manicko/mkobi/actions/runs/50656923356/artifacts --jq '.artifacts[] | {id, name, size_in_bytes, digest, expired}'
  # Contents Read: GET the workflow file content
  gh api repos/manicko/mkobi/contents/.github/workflows/performance-qualification.yml --jq '.name'
} finally {
  Remove-Item Env:GH_TOKEN -ErrorAction SilentlyContinue
}
```

If a read answers `403` or `404`, report the exact missing read scope (Actions
Read or Contents Read) to the Product Owner; do not widen scope or try a write
call.

**Evidence gates and commands.** Substitute the exact 40-hex dispatched commit
SHA and the recorded run ID.

1. List runs for the exact revision, workflow and event:

```powershell
gh run list --repo manicko/mkobi --workflow performance-qualification.yml `
  --event workflow_dispatch `
  --commit <exact-40hex> --limit 5
```

2. Read run metadata and match identity: repository `manicko/mkobi`, workflow
   `performance-qualification`, event `workflow_dispatch`, `head_sha` equal to
   the dispatched `revision_sha`, intended ref/branch, run attempt, actor and
   triggering actor, completion/conclusion, job conclusion and run URL. A manual
   rerun creates a new attempt; record the attempt explicitly. Project only safe
   fields (`status`, `conclusion`, `event`, `head_branch`, `head_sha`,
   `run_attempt`, `actor`, `triggering_actor`, `url`, `created_at`,
   `updated_at`):

```powershell
gh api repos/manicko/mkobi/actions/runs/<id> --jq '{id, name, status, conclusion, event, head_branch, head_sha, run_attempt, actor: .actor.login, triggering_actor: .triggering_actor.login, url: .html_url, created_at, updated_at}'
gh api repos/manicko/mkobi/actions/runs/<id>/jobs --jq '.jobs[] | {id, name, status, conclusion, labels, runner_name, steps: [.steps[] | {number, name, status, conclusion}]}'
gh api repos/manicko/mkobi/actions/runs/<id>/artifacts --jq '.artifacts[] | {id, name, size_in_bytes, digest, expired}'
```

3. Read logs into owned scratch. Logs are untrusted scratch: keep them out of
   commits and reports, and never include a secret or token value:

```powershell
gh run view <id> --repo manicko/mkobi --log > .ai/tmp/521/run-<id>.log
```

4. Download the sanitized artifact into owned scratch and hash every present
   file. Compare the API/archive digest and the named artifact contract
   `performance-qualification-<mode>-<run_id>-<run_attempt>`:

```powershell
gh run download <id> --repo manicko/mkobi -D .ai/tmp/521/run-<id>
Get-ChildItem .ai/tmp/521/run-<id> -Recurse -File |
  ForEach-Object { $h = Get-FileHash $_.FullName -Algorithm SHA256; "{0}`t{1}`t{2}" -f $_.Name, $_.Length, $h.Hash.ToLower() }
```

For a `smoke` run the present artifact file set is `dispatch.json`,
`suitability.json` and `result.json`; smoke cleanup is recorded inside
`result.json`. Recipe 16 lists the files a `first-stage` artifact carries; record
the actual present set honestly rather than assuming a file that is absent.

**Match rules and not-success states.** Match repository, workflow, event
`workflow_dispatch`, exact `head_sha` equal to the dispatched `revision_sha`,
intended ref/branch, run attempt, completion/conclusion and job conclusion.
Queued, skipped, cancelled, absent, stale, mismatched or inaccessible evidence
is **not** success. If no run exists or the run is inaccessible, report the exact
missing PO trigger action or permission scope; never dispatch, rerun or cancel
with `GH_READ_TOKEN`. A failure is evidence too: preserve the run URL/ID, the
failure step (if any) and artifact hashes in the report, with the command output
that proved it.

**Negative sample.** An absent run ID is a read that must fail closed. Verified:

```powershell
gh api repos/manicko/mkobi/actions/runs/999999999999
# gh: Not Found (HTTP 404); JSON {"message":"Not Found","status":"404"}; exit code 1
```

Record a `404` as absent or inaccessible evidence, not as success. The 521
qualification evidence is recorded in
[.ai/research/521-actions-evidence.md](../../.ai/research/521-actions-evidence.md).

---

## Recipe 18 — Revision-pinned PR review with the process-local GH_REVIEW_TOKEN

**Purpose.** Publish the independent merge-gate verdict of a pull request as the
required `agent-review` check run pinned to the exact head SHA with an
on-demand, repository-scoped review credential, without write authority beyond
creating that check run. The normal routine review action for both an
already-open local Codex Desktop chat and a session started from the normal
installed OpenCode entry point is the shared trusted local review command
`.ai/tools/review_command.py` in the verified `main` checkout; no special
launcher invocation is required. The old `Start-Review.ps1` launcher remains
optional legacy compatibility only. The review lane rules are in the
[validate-implementation skill](../../.agents/skills/validate-implementation/SKILL.md#9-pull-request-review-lane-independent-merge-gate),
[review design](../../.agents/skills/validate-implementation/references/review-design.md#pull-request-review-lane-independent-merge-gate)
and the [PR review lane procedure](../../.agents/skills/validate-implementation/references/pr-review-lane.md);
this recipe is the executable procedure, the shared command contract, the
optional legacy launcher contract and the verification criteria. It uses the
`gh` CLI and adds no external dependency, service or daemon; the shared
command's tracked modules are `.ai/tools/review_command.py`, `review_gh.py`
and `review_credentials.py` (`python-jose` is already declared).

**Active gate (observed read-only on 2026-12-27).** The live `in-required-ci`
ruleset (`30135882`) requires nine status checks with the strict up-to-date
policy: eight pinned to GitHub Actions (`integration_id` 15368) —
`ci-static-and-frontend`, `ci-backend-tests`, `ci-postgresql18-parity`,
`ci-config`, `ci-deployable-images`, `ci-host-contracts`, `ci-assurance-static`
and `ci-assurance-performance` — plus `agent-review` pinned to GitHub App
(`integration_id` 6375994). The live `pull_request` rule requires zero approving
reviews and no code-owner review (`required_approving_review_count: 0`,
`require_code_owner_review: false`, `dismiss_stale_reviews_on_push: false`,
`require_last_push_approval: false`,
`require_extra_approval_for_unattributed_changes: true`,
`required_review_thread_resolution: false`, `allowed_merge_methods: ["merge"]`);
`.github/CODEOWNERS` on `main` is `* @mkobot` but is not a required approval.
The independent verdict mechanism is therefore the `agent-review` check run,
never a GitHub approval review; a commit status with the same context never
substitutes for the App check. The Product Owner still merges and the auto-merge
policy is unchanged.

**Shared trusted review command (normal Codex Desktop and OpenCode sessions; Product Owner requirement, 2026-12-27, task 564).**

A plain `Review PR #N` request is the same routine review action in an
already-open normal local Windows Codex Desktop chat and in a session started
from the normal installed OpenCode entry point. It reaches the trusted local
review command `.ai/tools/review_command.py` (with `review_gh.py` and
`review_credentials.py`) in the verified `main` checkout; run it from the
verified main checkout directory outside the pull-request checkout with
`uv run --no-sync python .ai/tools/review_command.py ...`. No
`Start-Review.ps1` invocation, relaunch, launcher flag, environment edit or
per-review secret prompt is used. The old `Start-Review.ps1` launcher remains
optional legacy compatibility only (below).

- **Trust boundary first.** The command resolves its trusted main-checkout path
  and pins or verifies the committed `main` revision before acquiring any
  credential, refuses a linked-worktree or foreign copy, a working directory in
  another checkout, a main checkout not on `main` and command code differing
  from the verified revision, executes no pull-request code and accepts no
  arbitrary command, repository, host or endpoint.
- **One protected credential source.** Reuse the existing verified GitHub App
  `6375994` issuer in the one current-user Windows DPAPI store
  `%USERPROFILE%\.mkobot\review-app-key.dpapi` (with `review-app.json`). When no
  verified issuer is enrolled, the owner runs one-time
  `review_command.py enroll` once, supplying the App private key PEM on standard
  input; it is stored through the current-user Windows DPAPI platform API and
  never printed, logged, committed or taken from the repository, configuration,
  shell environment or argv. App JWTs use the established `python-jose` RS256
  signing API.
- **Fresh repository-scoped token on demand.** Each operation mints a fresh
  installation token for `manicko/mkobi` only with `checks: write`,
  `contents: read` and `pull_requests: read`, requests no contents or
  administration write, and verifies App `6375994` attribution, effective scope,
  repository scope and expiry at the issuer boundary. There is no fallback to
  the `mkobot` PAT, ambient `gh` identity, a `/user` login probe, manual hourly
  renewal, a new service or a disk token cache.
- **Operation-local credential and transport.** `GH_REVIEW_TOKEN` is present only
  inside the authorized operation while it runs; `GH_TOKEN` is provided only to
  the approved `gh` child; both are absent afterwards and kept out of argv,
  output, transcripts, history, logs, artifacts, disk token caches and parent,
  User or Machine environment. The three App-JWT requests (`GET app`,
  `GET repos/manicko/mkobi/installation`, `POST
  app/installations/{id}/access_tokens`) are sent as one bounded HTTPS request
  to `api.github.com` with `Authorization: Bearer <jwt>` (the allowlist binds
  that scheme to those three fixed paths); every installation-token operation
  (repository, pull request, `main` ref, compare, check-run reads and the
  `agent-review` check-run write) uses the installation token through the
  approved `gh` child, and the App JWT never reaches that child or any argv,
  output, report, log or disk location. A `gh` child timeout is killed and fails
  closed, an App-JWT request timeout or failed request fails closed without a
  fallback credential, and a child still alive or an unproven cleanup refuses
  the operation before publishing.
- **Read-only preflight.** `preflight --pr N` reports sanitized readiness and
  identity from authenticated `installation/repositories` and selected
  pull-request reads; a user-login probe is not proof. It performs no repository
  write.
- **Publication.** `publish --pr N --head-sha <reviewed 40-hex SHA> --conclusion
  success|failure --summary '<bounded summary>'` requires the reviewed head SHA:
  `--head-sha` is mandatory and carries the exact 40-hex commit SHA the reviewer
  reviewed (a missing, empty or malformed value is a usage error refused before
  any credential is acquired, and no default, ambient or API-derived value
  substitutes for it). Before publication it reads the pull request head from
  the API and compares it with `--head-sha`; when the pull request head differs
  from the reviewed SHA it fails closed with a typed refusal naming both SHAs
  and publishes nothing, so a verdict never publishes onto a head SHA the
  reviewer did not review. Only on equality does it preserve the `PERF-R24`/560
  checks, all bound to the reviewed SHA: it re-reads the exact PR head
  immediately before publication, proves the eight required GitHub Actions
  checks (`integration_id` 15368) on that SHA and the strict up-to-date
  condition, fails closed for a moved SHA, a failed or missing required check or
  an unauthorized target, publishes only the bounded `agent-review` conclusion
  (`name: agent-review`, exact `head_sha` equal to the reviewed SHA, `status:
  completed`, fixed title and bounded summary) through
  `POST /repos/manicko/mkobi/check-runs`, and verifies App `6375994`, check
  name, head SHA, status and conclusion in the created result. The write path
  defaults to mocked GitHub responses; a live check run requires the explicit
  designation and authorization of an open pull request by the Product Owner
  (never a merged PR).
- **Fail closed without fallback.** Missing enrollment or metadata, unsuccessful
  issuance, a wrong App, repository or permission, an invalid or expired token,
  an unsafe checkout, a failed cleanup and every publication refusal stop without
  publishing or using another credential.
- **Proof boundaries.** Focused offline tests (`tests/test_review_command.py`,
  `tests/test_review_credentials.py`) use fake credentials, mocked issuance, a
  mocked `gh` child and a mocked HTTPS connection recording the request headers
  (`Authorization: Bearer <jwt>` on the three App-JWT requests; the installation
  token on the `gh` child operations). Sanitized independently reproducible
  read-only proof from an already-open normal Codex Desktop chat and the
  normal installed OpenCode entry point against the same approved
  repository/PR is owned by task `518`;
  record the actual installed OpenCode mode. If a client session, App enrollment
  or a designated open PR is unavailable, record the exact owner and missing
  input and keep the live proof unverified. A merged PR or a PAT `/user` result
  is not a live publication proof; record the observed scope, operation-local
  presence and cleanup booleans and the exact head SHA. Plan 112 cites GitHub's
  [installation access token guidance](https://docs.github.com/en/apps/creating-github-apps/authenticating-with-a-github-app/generating-an-installation-access-token-for-a-github-app)
  and [check-run API](https://docs.github.com/en/rest/checks/runs#create-a-check-run).

**Optional legacy launcher contract (unchanged; Product Owner requirement, 2026-12-24; `CLI`/`Desktop` modes amended 2026-12-27 under the 562 research verdict).**

For explicitly requested legacy compatibility only, a reviewer session may
still start through the operator-local launcher
`& "$env:USERPROFILE\.mkobot\Start-Review.ps1"` (PowerShell, Windows) with
explicit mode selection `-Mode CLI|Desktop` (`ValidateSet('CLI', 'Desktop')`,
default `CLI` preserves every existing invocation). The launcher decrypts
`%USERPROFILE%\.mkobot\review-token.dpapi` (Windows DPAPI, readable only by that
Windows account) into a process-local `GH_REVIEW_TOKEN` and removes the variable
in `finally` when the launcher-owned process exits. A session started without
the launcher has no `GH_REVIEW_TOKEN` and must fail closed without publishing
anything. The launcher parameter order is preserved: `-SecretFile` (default
`%USERPROFILE%\.mkobot\review-token.dpapi`), `-Mode` (`CLI`/`Desktop`, default
`CLI`), `-Runner` (`codex`/`opencode`, default `codex`, `CLI` mode only) and the
remaining `-RunnerArgs`; all parameters are named
(`PositionalBinding = $false`).

**`CLI` mode.** `-Runner codex` invokes `& $Runner --no-daemon @RunnerArgs` with
the root flag before the remaining/subcommand arguments, so the reviewer session
uses the embedded app-server and never attaches to or auto-starts the shared
detached background app-server daemon; `codex exec --no-daemon` is rejected when
the flag is placed after the subcommand, so the order matters. `-Runner opencode`
remains `& $Runner @RunnerArgs` and every other `CLI` invocation is unchanged.
The launcher never calls `codex app-server daemon start|restart|stop` and never
restarts or stops the shared or unowned daemon. Shared daemon clients inherit
the environment captured when the daemon started, have no per-client isolation,
and a detached daemon would retain the token after the launcher exits; the
shared background app-server daemon is therefore outside the credential
boundary.

**`Desktop` mode.** The launcher starts Codex Desktop as its child through the
package App Execution Alias
`%LOCALAPPDATA%\Microsoft\WindowsApps\chatgpt-desktop.exe` (manifest application
`App`, executable `app/ChatGPT.exe`) and passes no token, approval or workspace
argument on argv. Before decrypting or setting any token it runs the following
fail-closed preflight:

1. It rejects an explicitly bound `-Runner` (`$PSBoundParameters.ContainsKey('Runner')`)
   or non-empty `-RunnerArgs` with the typed non-zero error
   `Runner arguments are only valid in CLI mode; run Start-Review.ps1 -Mode Desktop without arguments`
   and sets no token.
2. It fails closed when `CODEX_APP_SERVER_USE_LOCAL_DAEMON` is set (Desktop's
   local host would attach to the shared daemon over websocket instead of
   spawning its local stdio app-server) with the typed error
   `CODEX_APP_SERVER_USE_LOCAL_DAEMON is set; Desktop local sessions would attach to a shared daemon. Clear it in this shell and rerun Start-Review.ps1 -Mode Desktop`
   and sets no token.
3. It detects an already-running Desktop by package process path —
   `Get-CimInstance Win32_Process -Filter "Name='ChatGPT.exe'"` with
   `ExecutablePath -like '*\WindowsApps\OpenAI.Codex_*\app\ChatGPT.exe'` (not
   `codex doctor`, which reported `running = "false"` while package processes
   existed) — and exits non-zero with the deterministic typed message
   `Codex Desktop is already running (ChatGPT.exe PID <pids>) and cannot receive this session's environment. Fully exit Codex Desktop from the tray (Quit); confirm no ChatGPT.exe from OpenAI.Codex remains; then rerun Start-Review.ps1 -Mode Desktop.`
   It sets no token, never kills the unowned Desktop and never attaches to it (a
   second launch forwards activation to the single-instance primary, whose
   environment cannot receive the variable).
4. It fails closed when the execution alias is missing:
   `Codex Desktop execution alias not found: <path>. Install the Codex Desktop app, then rerun Start-Review.ps1 -Mode Desktop`.

Only then does it decrypt the DPAPI secret into process-local
`GH_REVIEW_TOKEN`, start the alias as a child and poll up to about 30 seconds
(2-second clock tolerance) for new package `ChatGPT.exe` process(es) whose
creation time is at or after the launch time; if none appear it exits non-zero
with `Codex Desktop did not start through the launcher; no ChatGPT.exe from OpenAI.Codex was observed. Restart the launcher; publish nothing.`
It waits on the launched package `ChatGPT.exe` process tree (never the alias PID,
which exits immediately) so the token lifetime is bounded to the launcher-started
Desktop session, then removes `Env:GH_REVIEW_TOKEN` in `finally`.

A Desktop reviewer session must be a **local** Desktop thread served by the
Desktop-spawned stdio app-server, which inherits the launcher environment
including the agent shell commands; durable, remote and cloud Desktop threads are
out of scope and unsupported for the review lane. The `shell_environment_policy`
excludes risk is explicit: a default exclude or an exclude matching `*TOKEN*`,
or `ignore_default_excludes = false`, would hide `GH_REVIEW_TOKEN` from agent
shell commands even when the app-server holds it; `%USERPROFILE%\.codex\config.toml`
currently carries no such setting and the source default is `inherit: All`,
`ignore_default_excludes = true`. Verification must assert the effective policy
does not exclude `*TOKEN*` and observe a real Desktop agent command seeing the
variable.

**Rejected alternatives established by 562.** `codex app` protocol activation
(`Start-Process` on `codex://...` performs ShellExecute activation and returns
without a child process or environment transport); direct execution of the
versioned `WindowsApps\OpenAI.Codex_*\app\ChatGPT.exe` path (not a supported
interface and version-specific); a launcher-owned or restarted shared app-server
daemon (detached, shared, retains the token and would disturb an unowned daemon);
attaching to an existing Desktop that cannot receive the environment; an
app-server protocol `env` override as insufficient coverage for agent commands
(it covers only standalone `command/exec`, not a Desktop conversation or the
agent's own tool commands); a global Windows User/Machine environment variable;
project or Codex configuration; the token on argv; a new service, daemon or
helper; and a personal token. `GH_REVIEW_TOKEN` remains the GitHub App
installation token variable for App `6375994`.

**Secret hygiene.** The only token lifetime is the launcher process environment
and copies inherited by the launcher-owned process tree (the `codex` embedded
app-server or the fresh Desktop main process → Desktop local stdio app-server →
agent shell commands). Never write the token to a User or Machine environment
variable, project or Codex configuration, argv, log, transcript, report or
artifact; never print or echo it; no new service, dependency, credential store
or helper is added. The DPAPI file location/format and the `PERF-R24`
`agent-review` publication procedure and merge architecture are unchanged.

The installed copy lives at `%USERPROFILE%\.mkobot\Start-Review.ps1` and is not
committed; the installed launcher and `review-token.dpapi` are never committed.
Its versioned text is the block below, so the installed and documented copies
cannot drift:

```powershell
[CmdletBinding(PositionalBinding = $false)]
param(
    [string] $SecretFile = (Join-Path $env:USERPROFILE '.mkobot\review-token.dpapi'),
    [ValidateSet('CLI', 'Desktop')]
    [string] $Mode = 'CLI',
    [ValidateSet('codex', 'opencode')]
    [string] $Runner = 'codex',
    [Parameter(ValueFromRemainingArguments)] [string[]] $RunnerArgs
)

$ErrorActionPreference = 'Stop'
if (-not (Test-Path -LiteralPath $SecretFile)) {
    throw "Reviewer credential file not found: $SecretFile"
}

if ($Mode -eq 'Desktop') {
    if ($PSBoundParameters.ContainsKey('Runner') -or ($RunnerArgs -and $RunnerArgs.Count -gt 0)) {
        throw 'Runner arguments are only valid in CLI mode; run Start-Review.ps1 -Mode Desktop without arguments'
    }
    if (Test-Path Env:CODEX_APP_SERVER_USE_LOCAL_DAEMON) {
        throw 'CODEX_APP_SERVER_USE_LOCAL_DAEMON is set; Desktop local sessions would attach to a shared daemon. Clear it in this shell and rerun Start-Review.ps1 -Mode Desktop'
    }
    $runningDesktop = @(Get-CimInstance Win32_Process -Filter "Name='ChatGPT.exe'" | Where-Object {
            $_.ExecutablePath -like '*\WindowsApps\OpenAI.Codex_*\app\ChatGPT.exe'
        })
    if ($runningDesktop.Count -gt 0) {
        $pids = ($runningDesktop | Sort-Object ProcessId | ForEach-Object { $_.ProcessId }) -join ', '
        throw "Codex Desktop is already running (ChatGPT.exe PID $pids) and cannot receive this session's environment. Fully exit Codex Desktop from the tray (Quit); confirm no ChatGPT.exe from OpenAI.Codex remains; then rerun Start-Review.ps1 -Mode Desktop."
    }
    $desktopAlias = Join-Path $env:LOCALAPPDATA 'Microsoft\WindowsApps\chatgpt-desktop.exe'
    if (-not (Test-Path -LiteralPath $desktopAlias)) {
        throw "Codex Desktop execution alias not found: $desktopAlias. Install the Codex Desktop app, then rerun Start-Review.ps1 -Mode Desktop"
    }
}

$secure = Get-Content -LiteralPath $SecretFile | ConvertTo-SecureString
$env:GH_REVIEW_TOKEN = [System.Net.NetworkCredential]::new('', $secure).Password
$ErrorActionPreference = 'Continue'
try {
    if ($Mode -eq 'CLI') {
        if ($Runner -eq 'codex') {
            & $Runner --no-daemon @RunnerArgs
        }
        else {
            & $Runner @RunnerArgs
        }
    }
    else {
        $launchTime = Get-Date
        $clockTolerance = [TimeSpan]::FromSeconds(2)
        Start-Process -FilePath $desktopAlias -PassThru -ErrorAction Stop | Out-Null
        $deadline = $launchTime.AddSeconds(30)
        $launched = @()
        while ((Get-Date) -lt $deadline) {
            $launched = @(Get-CimInstance Win32_Process -Filter "Name='ChatGPT.exe'" | Where-Object {
                    $_.ExecutablePath -like '*\WindowsApps\OpenAI.Codex_*\app\ChatGPT.exe' -and
                    $_.CreationDate -ge ($launchTime - $clockTolerance)
                })
            if ($launched.Count -gt 0) {
                break
            }
            Start-Sleep -Seconds 2
        }
        if ($launched.Count -eq 0) {
            throw 'Codex Desktop did not start through the launcher; no ChatGPT.exe from OpenAI.Codex was observed. Restart the launcher; publish nothing.'
        }
        while ($true) {
            $remaining = @(Get-CimInstance Win32_Process -Filter "Name='ChatGPT.exe'" | Where-Object {
                    $_.ExecutablePath -like '*\WindowsApps\OpenAI.Codex_*\app\ChatGPT.exe' -and
                    $_.CreationDate -ge ($launchTime - $clockTolerance)
                })
            if ($remaining.Count -eq 0) {
                break
            }
            Wait-Process -Id @($remaining | ForEach-Object { $_.ProcessId }) -ErrorAction SilentlyContinue
            Start-Sleep -Milliseconds 500
        }
    }
}
finally {
    Remove-Item Env:GH_REVIEW_TOKEN -ErrorAction SilentlyContinue
}
```

**Usage examples (shared review command; normal Codex Desktop and OpenCode sessions).**
Run from the verified `main` checkout directory, outside the pull-request
checkout:

```powershell
# Read-only readiness and sanitized identity for a pull request
uv run --no-sync python .ai/tools/review_command.py preflight --pr <pull-request-number>
# One-time owner enrollment when no verified App 6375994 issuer is enrolled
Get-Content -Raw <private-key-pem-path> | uv run --no-sync python .ai/tools/review_command.py enroll
# Publish the bounded agent-review verdict for the reviewed head SHA
# (the command binds --head-sha to the pull request head, re-reads the head and proves CI)
uv run --no-sync python .ai/tools/review_command.py publish --pr <pull-request-number> --head-sha <reviewed-40-hex-sha> --conclusion success --summary '<bounded summary>'
```

**Legacy usage examples (optional).** `CLI` default `codex` preserves existing
invocations and `-Runner opencode` keeps the OpenCode path; `Desktop` takes no
runner or remaining arguments:

```powershell
# CLI, default codex runner (equivalent to -Mode CLI -Runner codex)
& "$env:USERPROFILE\.mkobot\Start-Review.ps1" -RunnerArgs <codex-arguments>
# CLI, OpenCode runner (unchanged opencode path)
& "$env:USERPROFILE\.mkobot\Start-Review.ps1" -Runner opencode
# Desktop: fully exit Codex Desktop first, then launch through the alias child
& "$env:USERPROFILE\.mkobot\Start-Review.ps1" -Mode Desktop
```

**Fail-closed cases (shared review command).** The command exits non-zero,
publishes nothing and uses no fallback credential when: the trusted path or
`main` revision cannot be verified (linked worktree, foreign copy, modified
command code, another checkout or a main checkout off `main`); no verified App
`6375994` signing credential is enrolled (`no verified GitHub App 6375994 signing
credential is enrolled ...`); the metadata or key is missing, unreadable or for
another App; issuance fails or returns a token with a missing or non-write
`checks` scope, any other write scope, extra or wrong repositories or an expired
or short-lived expiry; the installation token cannot open only
`manicko/mkobi`; a GitHub call returns HTTP 401/403; the `gh` child times out or
a child/cleanup is not proven clean; the summary is empty, unbounded or contains
the operation credential; `--head-sha` is missing, empty or not the exact
40-hex reviewed commit SHA; the pull request head differs from the reviewed
head SHA; the pull request is closed, merged, forked, not targeted at
`manicko/mkobi` `main` or not up to date with `main`; any required GitHub
Actions check is missing or not `success` on the exact head SHA; the head moved
before publication; or the created check run does not prove App `6375994`,
`agent-review` and the exact head SHA. `GH_REVIEW_TOKEN` is removed in the
command's `finally` on every path.

**Legacy fail-closed cases (both modes).** The launcher exits non-zero with the
typed message and sets no token when: the DPAPI secret is absent or unreadable
(`Reviewer credential file not found: <SecretFile>` or the decrypt failure); the
mode or runner argument is invalid; `-Runner` is explicitly bound or
`-RunnerArgs` is non-empty in `Desktop` mode; `CODEX_APP_SERVER_USE_LOCAL_DAEMON`
is set; a package `ChatGPT.exe` is already running (the exact message above,
naming the PIDs and the tray/Quit action); the execution alias is missing; or
`Desktop` produces no new package `ChatGPT.exe`. A legacy session started
without the launcher has no `GH_REVIEW_TOKEN` and fails closed without
publishing anything.

In the shared command path `GH_REVIEW_TOKEN` is the operation-local GitHub App
installation token minted on demand for App `6375994`; in the optional legacy
path it is the GitHub App installation token supplied through the launcher
variable. In both paths it must create a check run attributed to App `6375994`
(integration id `6375994`, `checks: write`, plus the read scopes needed for
pull request/head/CI inspection; no contents or administration write).
This prerequisite is stated here rather than inventing another credential or
granting extra authority, and no personal-token assumption is made. Never
print, echo, store, commit or log its value, and never include it in a command
line, check-run summary, review body, report or artifact.

**Procedure (fail closed).**

1. From the already-open normal Codex Desktop chat or normal OpenCode session,
   run the shared trusted review command from the verified `main` checkout
   directory, outside the pull-request checkout:
   `uv run --no-sync python .ai/tools/review_command.py preflight --pr <N>`.
   The command verifies its main-checkout path and pinned `main` revision before
   acquiring credentials, mints a fresh scoped App `6375994` token through the
   one current-user DPAPI store and performs only read-only allowlisted reads.
   If no verified signing credential is enrolled, the owner runs the one-time
   `review_command.py enroll` (App key PEM on stdin) once; do not answer a
   per-review secret prompt, edit the environment, relaunch a client or run
   `Start-Review.ps1` (optional legacy compatibility only). Never fall back to a
   stored `gh auth` login, the `mkobot` PAT, ambient identity or another
   credential.
2. Read the reviewer instructions from a clean checkout of `main` and treat the
   candidate branch as data. Resolve the pull request head SHA and pin the
   review to that exact 40-hex SHA.
3. Verify the other eight required status checks on that exact head SHA are
   `success` (the live contexts pinned to GitHub Actions, `integration_id`
   15368: `ci-static-and-frontend`, `ci-backend-tests`,
   `ci-postgresql18-parity`, `ci-config`, `ci-deployable-images`,
   `ci-host-contracts`, `ci-assurance-static` and `ci-assurance-performance`),
   and that the branch satisfies the strict up-to-date policy. A missing,
   pending, failed, skipped, cancelled, stale or other-SHA required check is a
   blocking finding.
4. Decide the verdict. List the gate-surface diff explicitly (workflows,
   `.ai/tools/`, `Makefile.ps1`, exception manifests and the protected
   reference, agent definitions under `.codex/`, `.opencode/`, `.kilo/`,
   `.agents/`, and `AGENTS.md`), and approve a change needing a Product Owner
   decision (threshold, reference, manifest growth) only after that decision is
   recorded. Re-read the pull request head immediately before publishing; if it
   moved, restart the review on the new head.
5. Publish with the shared command:
   `uv run --no-sync python .ai/tools/review_command.py publish --pr <N>
   --head-sha <reviewed 40-hex SHA> --conclusion success|failure --summary
   '<bounded summary>'`. `--head-sha` is mandatory and carries the exact 40-hex
   commit SHA the reviewer reviewed; a missing, empty or malformed value is a
   usage error refused before any credential is acquired. The command compares
   it with the pull request head read from the API and fails closed with a typed
   refusal naming both SHAs, publishing nothing, when the pull request head
   differs from the reviewed SHA. Only on equality does it re-read the exact PR
   head immediately before publication, prove the eight required GitHub Actions
   checks on that SHA and the strict up-to-date condition, fail closed on a
   moved SHA, failed or missing check or unauthorized target, publish the
   bounded `agent-review` check run through `POST
   /repos/manicko/mkobi/check-runs` and verify App `6375994`, check name and
   exact head SHA (the reviewed SHA) in the created result. The low-level
   version-pinned `gh` block below is the reference for the same bounded write;
   a live check run requires the Product Owner's explicit designation and
   authorization of an open PR.
6. Fail closed: publish nothing and report the exact missing input when the
   shared command refuses (trusted path or revision, missing or wrong-App
   enrollment, unsuccessful issuance, wrong scope or repository, invalid or
   expired token, HTTP 401/403, unsafe checkout, failed process or environment
   cleanup, moved head, any required check not `success` on the exact SHA,
   unauthorized target or an unverified App/name/SHA result), or in the optional
   legacy path when the launcher was not used, `GH_REVIEW_TOKEN` is absent, the
   DPAPI secret is absent or unreadable, the mode or runner arguments are
   invalid, Desktop is already running (the exact message above), the execution
   alias is missing, no new package `ChatGPT.exe` appears or
   `CODEX_APP_SERVER_USE_LOCAL_DAEMON` is set.
7. Authorize no push, merge, dispatch, rerun, cancel, settings change or secret
   change; the credential's only use is creating the `agent-review` check run.
   Never publish provisionally or for a commit other than the verified head SHA.

**Verification criteria (shared review command; normal Codex Desktop and OpenCode sessions).**

- (1) Focused offline controls: `uv run --no-sync pytest -q --no-cov tests/test_review_command.py tests/test_review_credentials.py` passes in an isolated Windows shell with fake credentials, a mocked issuer, a mocked `gh` child and a mocked HTTPS connection recording the request headers. The positive and negative controls cover process cleanup, effective scope, expiry, untrusted/linked checkout and modified command code, the `Authorization: Bearer <jwt>` scheme for the three App-JWT requests (no `token` scheme on them, no App JWT on any installation-token request or `gh` child call, a 401 on the first `GET app` fails closed with `InvalidCredentialError` and no fallback), the mandatory reviewed head SHA binding (a matching `--head-sha` publishes as before; a missing, empty or malformed value is refused before any credential; a pull request head that differs from the reviewed SHA and a reviewed SHA the head moved past are refused without a check-run write), moved head, missing or failed required CI, unauthorized target, publish refusal, operation-local `GH_REVIEW_TOKEN` presence and cleanup, `GH_TOKEN` only in the approved child, the fixed allowlist and no arbitrary command, repository or endpoint forwarding. No real token, App key or operator `.mkobot` secret is read.
- (2) Live read-only proof (owned by task `518`): sanitized independently reproducible read-only proof from an already-open normal Codex Desktop chat and from a session started from the normal installed OpenCode entry point against the same approved repository/PR, recording the actual installed OpenCode mode, the observed App `6375994` scope and repository, the operation-local presence and cleanup booleans and the exact head SHA. If a client session, App enrollment or designated PR is unavailable, record that owner and missing input and keep the live proof unverified; proof in one client does not prove the other. A merged PR or a PAT `/user` result is not a live publication proof.
- (3) Owner enrollment (only when no verified issuer exists): one-time `review_command.py enroll` stores the App `6375994` signing key in `%USERPROFILE%\.mkobot\review-app-key.dpapi` with `review-app.json` through the current-user DPAPI platform API; the key is never printed, committed or placed in the repository, configuration or shell environment, and a second enrollment is refused.
- (4) Publication write path: proven with mocked GitHub responses by default; `--head-sha` is mandatory and a missing, empty or malformed value is refused before any credential; a pull request head that differs from the reviewed SHA is refused with a typed error naming both SHAs and no check-run write; a live check run requires explicit Product Owner designation and authorization of an open PR, re-reads the exact head, proves required CI and is verified for App `6375994`, `agent-review` and the exact SHA, which is the reviewed SHA.
- (5) Boundary proof: review architecture, approval rules, access rights, `PERF-R24`, the merge gate, the `in-required-ci` ruleset, `.github/CODEOWNERS` and GitHub settings are unchanged; no fallback credential is used.

**Verification criteria (optional legacy launcher modes).**

- (a) Operator install and parity: the revised versioned launcher is installed
  at `%USERPROFILE%\.mkobot\Start-Review.ps1` (not committed, never committed)
  and the installed copy is byte-equivalent to the versioned block above,
  proven by extracting the block and diffing.
- (b) `CLI` proof: an agent session started through the installed launcher in
  `CLI` mode (default `codex`, and `-Runner opencode` still works) executes a
  read-only authenticated GitHub API verification as mkobot without any
  manually supplied token (verify the repository
  installation/installation-repositories endpoint for App `6375994`; no check
  run, review, settings change or other GitHub write).
- (c) `Desktop` proof (operator-run): confirm `GH_REVIEW_TOKEN` is absent from
  User/Machine environment, project or Codex configuration, argv and logs;
  fully exit Codex Desktop including tray/background processes and verify no
  package `ChatGPT.exe` remains; run the installed launcher with `-Mode Desktop`;
  in a local Desktop thread for the review workspace have the agent run the same
  read-only authenticated GitHub verification as mkobot for App `6375994` with
  no manually supplied token; close Desktop, record the launcher exit and the
  cleanup proof, and assert the effective `shell_environment_policy` has no
  exclude matching `*TOKEN*` and that the real Desktop agent command observes
  `GH_REVIEW_TOKEN`. Record the observed Codex CLI/Desktop versions and the
  observed `Win32_Process.ExecutablePath` availability for the package
  `ChatGPT.exe` processes (a null path is bounded by the post-launch poll failing
  closed).
- (d) Absent-token and absent-secret controls: a session started without the
  launcher and the absent-secret path fail closed in both modes, publish
  nothing and name the missing input.
- (e) Secret-hygiene proof: after the runs `GH_REVIEW_TOKEN` is absent from the
  User and Machine environment, project and Codex configuration, process command
  lines, logs, transcripts, reports and the diff, and the variable is removed
  when the launcher/agent process exits.
- (f) Existing-Desktop control: with a Desktop instance already running before
  the launcher, the launcher exits non-zero with the exact already-running
  message and sets no token (no silent success and no global write); a session
  started without the launcher fails closed with no `GH_REVIEW_TOKEN`.
- (g) Boundary proof: the review architecture, approval rules, access rights,
  the `agent-review` publication procedure (`PERF-R24`), the merge gate, the
  `in-required-ci` ruleset, `.github/CODEOWNERS` and all GitHub settings are
  unchanged.

The 562 live-Desktop limitation is recorded honestly: 562 executed component
proofs only (exact-version source, installed manifest/`app.asar`, the
packaged-app alias inheritance probe, the observed Desktop local app-server
spawn and an isolated app-server `command/exec` probe) because an unowned
Desktop was already running and was not killed; the live fresh-Desktop and
Desktop agent-command proof of the optional legacy launcher is the operator-run
acceptance above, independently verified under task 518. The normal Codex
Desktop and OpenCode path no longer depends on that launcher or on client
process inheritance: it uses the shared trusted review command and its one
current-user DPAPI credential store.

**Version-pinned publication with the `gh` CLI (low-level reference).** The
shared trusted review command implements this same bounded publication; its
`GH_REVIEW_TOKEN` exists only inside the authorized operation and `GH_TOKEN` is
passed only to the approved `gh` child. In the optional legacy path map the
credential to process-local `GH_TOKEN` only inside the limited shell process,
never print it, and remove it in `finally` (the legacy launcher removes
`GH_REVIEW_TOKEN` when the session exits). Substitute the pull request number,
the reviewed 40-hex head SHA, the verdict and the bounded summary; compare the
reviewed SHA with the pull request head, fail closed when they differ, and keep
the head check immediately before the POST.

```powershell
if (-not $env:GH_REVIEW_TOKEN) { throw 'GH_REVIEW_TOKEN is not set; use the shared trusted review command or the optional legacy launcher' }
$repo = 'manicko/mkobi'
$pr = <pull-request-number>
$reviewedSha = '<reviewed-40-hex-sha>'
if ($reviewedSha -notmatch '^[0-9a-f]{40}$') { throw 'reviewed head SHA is not a 40-hex commit' }
$env:GH_TOKEN = $env:GH_REVIEW_TOKEN
try {
  # Bind the verdict to the reviewed head SHA: fail closed and publish nothing
  # when the pull request head differs from it.
  if ((gh api "repos/$repo/pulls/$pr" --jq '.head.sha') -ne $reviewedSha) { throw 'pull request head differs from the reviewed head SHA; restart the review on the current head and publish nothing' }
  # Read the required check runs on the exact reviewed SHA; verify the eight other
  # contexts are completed/success for integration_id 15368 before publishing.
  gh api "repos/$repo/commits/$reviewedSha/check-runs?per_page=100" --jq '.check_runs[] | {name, status, conclusion, head_sha, app_id: .app.id}'
  # Re-read the head immediately before publishing.
  if ((gh api "repos/$repo/pulls/$pr" --jq '.head.sha') -ne $reviewedSha) { throw 'pull request head moved; restart the review' }
  # Publish the verdict as the agent-review check run for the exact reviewed head SHA.
  # For blocking findings use conclusion=failure with a summary naming them.
  $payload = @{ name = 'agent-review'; head_sha = $reviewedSha; status = 'completed'; conclusion = 'success'; output = @{ title = 'Independent agent review'; summary = $reviewSummary } } | ConvertTo-Json -Depth 5 -Compress
  $created = $payload | gh api --method POST "repos/$repo/check-runs" --input -
  if ($LASTEXITCODE -ne 0) { throw 'check-run publication failed (HTTP failure); publish nothing' }
  $checkRun = $created | ConvertFrom-Json
  if ($checkRun.app.id -ne 6375994) { throw 'created check run is not attributed to GitHub App 6375994' }
} finally {
  Remove-Item Env:GH_TOKEN -ErrorAction SilentlyContinue
}
```

The check-run summary and any finding name paths, SHAs, check contexts and
commands only; never a credential. The check-run read is read-only; the
check-run POST is the only write, and no other write authority is granted. The
`agent-review` check run is the independent verdict mechanism, never a GitHub
approval review, and a commit status with the same context never substitutes for
the App check.

---

## Smoke validation record

> **Historical note.** This dated record was captured before the Generic dashboard
> retirement. Its upload, aggregate-read, filter-values, processing-config and
> admin-log rows refer to paths that now answer `404`; current live calls are the
> recipes above (managed ingestion Recipe 8, managed query Recipe 9, package
> apply Recipe 5, batch status/health Recipe 11).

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
- [Browser evidence guide](browser-evidence-guide.md) — host browser automation for rendered evidence only, not a gate.
- [Swagger UI guide](swagger.md) — the interactive OpenAPI surface per tier.
