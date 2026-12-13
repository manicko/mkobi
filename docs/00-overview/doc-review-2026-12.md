---
id: doc-review-2026-12
domain: overview
tags:
  - documentation
  - governance
  - review
  - cadence
related:
  - doc-maintenance-rules
  - development-process
  - roadmap
---

# Documentation sweep — 2026-12-11

## Purpose

The report the documentation review record names. It records what the first monthly sweep of the
inventoried key normative documents covered, the contradiction each finding names and how it was
routed, and the due state the read-only gate reads. The policy, the owner and the record itself live
in [doc-maintenance-rules.md](doc-maintenance-rules.md#ownership-and-review-cadence); this page is the
evidence, not a second copy of the policy.

## The sweep

| Field | Value |
| --- | --- |
| Date | 2026-12-11 |
| Owner | `tech-lead` |
| Cadence | Monthly, 31 days |
| Next due | 2027-01-11 |
| Method | Each covered document read against its source of truth: `.ai/roadmap.yaml`, `.ai/tasks/**`, `.ai/context/openapi.json`, `.ai/context/api-inventory.json` and the documents the claim delegates to |
| Revision | The documentation change set of task `394` (`PWF-01`), landed with the inventory, the cadence record and the anchor corrections |

**Covered.** The product specification, the system overview, the documentation maintenance rules, the
six track documents under `docs/roadmap/`, and the seven anchors the earlier baseline declared broken.
The track documents and the anchors were read in full; the overview and the specification were read
for their normative claims about the API surface and the planning artifacts.

**Not covered.** The five API contract sets (`01-auth/` to `05-health/`), the backend, frontend,
security and database standards, deployment, the operator guides, the ADRs and the decision register
were read only for the cross-references the covered documents use. Their claims against the code were
not verified in this sweep and are not reported as reviewed. The next sweep starts there.

## Findings

| # | Document | Claim | Source of truth | Correction | Disposition |
| --- | --- | --- | --- | --- | --- |
| F1 | `docs/roadmap/r-03-identity-access.md` | `IA-01` is `planned` | `.ai/roadmap.yaml` records `in-progress` | The status mirror is removed; the page points at the registry row and the generated view | Fixed in this change set |
| F2 | `docs/roadmap/r-04-theiss-row-reduction.md` | `TRR-02` carries five acceptance conditions | `.ai/roadmap.yaml` carries six `accepts_when` entries for `TRR-02` | The duplicated condition list is removed; the registry row and the plan are named as the only homes | Fixed in this change set |
| F3 | `docs/roadmap/r-01-pa-ingestion.md`, `r-02-m03-release.md`, `r-05-dashboard-interaction-architecture.md` | Each page restates a status, an owner, a review date and an acceptance-condition list | The registry row, the plan and the task queue own those facts | All three are converted to navigation over the registry row, the plan and the generated view | Fixed in this change set |
| F4 | `docs/00-overview/overview.md` | The API Overview table lists the endpoint groups the backend exposes | `.ai/context/api-inventory.json` also lists the managed ingestion-batch operations and client-error reporting | None in this change set: adding rows to a summary table is a product claim the owning category must confirm | Routed to the 2027-01-11 sweep, owner `tech-lead` |
| F5 | `docs/00-overview/overview.md`, `docs/01-auth/auth-api.md`, `docs/05-health/health-api.md`, `docs/06-backend/architecture.md` | A specification section documents the full API endpoint listing | `docs/SPEC.md` carries no API-responsibility section; the listing is `docs/99-reference/api-capability-inventory.md` | Each link is retargeted to the capability inventory, which carries the listing and its authorization gates | Fixed in this change set |
| F6 | `docs/03-processing/processing-api.md` | A `Data Models` section describes the result payload | The payload is `ProcessingResultData` in `.ai/context/openapi.json`; no section described it | A `Processing result data` section now carries the contract, and the reference points at it | Fixed in this change set |
| F7 | `docs/00-overview/development-process.md` | The artifact table gave the track documents "acceptance conditions … and a milestone row mirroring the registry" | The converted track documents are navigation only; the registry row and the plan own the status and the conditions | The `Owns` and `Must never contain` cells now describe navigation and forbid a status, owner, condition or task mirror | Fixed in this change set |

Six findings are corrected here and one is routed with an owner. The two drifts the plan recorded
(`IA-01` and `TRR-02`) are F1 and F2; they are the reason the track documents no longer carry state at
all, because a mirror that agrees today is still a second copy that can drift.

## Due state

| Fact | Value |
| --- | --- |
| Record | `docs/00-overview/doc-maintenance-rules.md#ownership-and-review-cadence` |
| Last review | 2026-12-11 |
| Next due | 2027-01-11 |
| Report | `docs/00-overview/doc-review-2026-12.md` (this page) |
| Gate | `uv run --no-sync python .ai/tools/roadmap.py docs-audit --due` — exit `0` on this change set, which prints the owner, the cadence, the last review, the next due date, the overdue days and the covered scope |
| Hosted scheduling | Unproven and unclaimed. No scheduled job runs this sweep; the record, this report and the gate are the implemented local fallback. Owner `maintainer`: proving the hosted trigger needs the run id, the trigger time and the report that run produced, and none exists. The `2027-01-11` date is the commitment an unproven trigger is reviewed against, never evidence that one ran |

## Evidence

- `uv run --no-sync python .ai/tools/roadmap.py check` — every relative link and heading anchor under
  `docs/` resolves, so the seven declared anchor rows and the declared inventory rows now report
  `stale baseline`, which is the removal list this change set hands to the baseline edit in
  `.ai/tools/planning_docs.py`. No other class failed. A stale row is itself a failure, so the two
  edits land together and the class then reports zero findings for the resolved defects.
- `uv run --no-sync python .ai/tools/roadmap.py docs-audit --due` — exit `0`, which is the due gate
  passing on this report rather than on an asserted date. Before this change set the same command
  exited `1` with "no documentation review record exists".
- The inventory table in [doc-maintenance-rules.md](doc-maintenance-rules.md#documentation-inventory)
  classifies all sixty-eight Markdown documents under `docs/` in twenty-five category rows, and every
  source it names exists. The change set that carried it is the revision this sweep was performed at.

## Second pass — 2026-12-13

The 2026-12-11 pass above covered the product and governance layer and disclosed the rest; its "Not
covered" paragraph is preserved unchanged because it was accurate for that pass. This page records
the sweep completed in **two passes**: the first read the specification, the overview, the maintenance
rules, the six track documents and the seven anchors, and the second reads every category that
paragraph named. The task record that required the second pass names `2026-12-12`; the pass ran on
**2026-12-13** and this section carries the date it ran, so the literal in the task is stale, not the
review.

The due state above is the policy state plan 97 decision 7 fixed: owner `tech-lead`, last review
`2026-12-11`, next due `2027-01-11`. A second pass closes coverage; it does not buy another month, so
neither the owner nor either date moves.

### Coverage

One row per inventoried category: the owner, the artifact its claims were read against, the lane that
checks it, and what the reading produced. `semantic review` means no machine check decides the claim
and the document was read against its source; the evidence cell names the finding where one exists.
No category named by the first pass's "Not covered" paragraph is left unverified.

| # | Category | Owner | Source of truth | Check | Evidence |
| --- | --- | --- | --- | --- | --- |
| C1 | Authentication contracts (`docs/01-auth/`) | `tech-lead` | The OpenAPI artifact's eight `/api/v1/auth/*` operations, `src/mkobi/api/routes/auth.py`, ADR-004 and ADR-005 | `api-inventory -Check` for operation coverage; semantic review of every endpoint block | All eight auth operations exist with the documented methods and auth levels, and the cookie and session constants match the ADRs; the register-request body and the current-password bound do not (F8, F9) |
| C2 | Dashboard contracts (`docs/02-dashboards/`) | `tech-lead` | The OpenAPI artifact, `src/mkobi/api/routes/{dashboards_crud,dashboards_graphs,dashboards_filters,graphs,layouts,filter_values}.py` | `api-inventory -Check`; semantic review | Every live endpoint block resolves with its documented method; the five removed global-filter records are labelled as removed and match the placeholder module that registers no route; the package-apply body and the graph write auth level do not (F10, F11) |
| C3 | Processing contracts (`docs/03-processing/`) | `tech-lead` | The OpenAPI artifact, `src/mkobi/api/routes/{upload,processing_configs,data,processing_logs}.py`, `src/mkobi/models/enums.py`, `src/mkobi/services/file_cleanup.py` | `api-inventory -Check`; semantic review | Upload, status, result, ingestion-batch, aggregate-read and cleanup claims resolve, including the terminal-state rule and the aggregate budget; the upload success status and the `ProcessingStatus` membership do not (F12, F13) |
| C4 | Admin contracts (`docs/04-admin/`) | `tech-lead` | The OpenAPI artifact, `src/mkobi/api/routes/{admin,users,processing_logs}.py` | `api-inventory -Check`; semantic review | User, role, reset-password, log and temp-password blocks resolve; the registration-request list advertises a query parameter the route does not take, and its transition detail differs (F14, F15) |
| C5 | Health contracts (`docs/05-health/`) | `tech-lead` | The OpenAPI artifact, `src/mkobi/app.py` | `api-inventory -Check`; semantic review | Both operations, every component and capacity field, and the database-only status semantics match; no finding |
| C6 | Backend architecture and configuration standards (`docs/06-backend/`) | `tech-lead` | `.ai/context/config-catalog.json`, `src/mkobi/config.py`, `src/mkobi/db/session.py`, `src/mkobi/db/starter.py`, `src/mkobi/api/routes/`, `src/mkobi/workers/data_worker.py` | `config-check --offline` (8 of 8 lanes pass, exit `0`); semantic review | Setting names, defaults, ranges and the 72 required / 97 available / 25 spare connection budget match; the `UPLOADED` marker schedule, the engine census and the commit-site debt do not (F16 to F18) |
| C7 | Frontend architecture and interaction standard (`docs/07-frontend/`) | `tech-lead` | `frontend/src/` routes, providers, token store, interceptors and upload feature; the generated API types; ADR-004 and ADR-005 | `npm run check` (both generated contracts current, exit `0`); semantic review | Routes, providers, upload controller and the generated types match; the 403 classification, the change-password error status and the self-deletion rule do not (F19 to F21) |
| C8 | Security standards (`docs/08-security/`) | `tech-lead` | The OpenAPI artifact's security schemes and per-operation auth, `src/mkobi/api/routes/`, the exception handlers, `src/mkobi/models/enums.py` | `api-inventory -Check` for the operation gates; semantic review | All 41 `ErrorCode` rows match the status map, no 4xx/5xx response lacks `application/problem+json`, and client-error reporting matches its contract; dashboard deletion, the phantom `/process` route and the upload limiter do not (F22 to F24) |
| C9 | Database schemas and index policy (`docs/09-database/`) | `tech-lead` | `alembic/versions/`, the ORM models, live metadata introspection (`alembic heads`, `alembic history`) | Semantic review against the migrations and their revisions | Tables, columns, enums, the 48-index and 16-FK census and the single head `000000000012` match; five revision ids named as provenance are absent from the chain, and the ENUM census and the BIGSERIAL exception are short (F25 to F27) |
| C10 | Deployment, capacity and operations (`docs/10-deployment/`) | `tech-lead` | `docker/` compose files, Dockerfile and nginx template; `.github/workflows/ci.yml`; `alembic/versions/`; `src/mkobi/config.py` | `config-check --offline`; semantic review | Services, resources, ports, TLS, the fail-closed rules and the 17 managed-batch keys match; the CI check set and the bootstrap head do not (F28, F29) |
| C11 | Operator guides and runbooks (`docs/11-guides/`) | `tech-lead` | `Makefile.ps1` targets and flags, `docker/docker-compose*.yml`, `frontend/package.json`, `tests/` | semantic review; `roadmap-check` for the links | Every documented target and flag exists, the port arithmetic and the B07 example match; the test-compose `--env-file` claim and the frontend host port do not (F30, F31) |
| C12 | Architecture decision records (`docs/90-adr/`) | `tech-lead` | The code each decision constrains: cookie and session constants for ADR-004/005, graph identity for ADR-006, aggregate seams for ADR-007, grain and the 11-to-8 collapse for ADR-008 | semantic review of the decision, its status and its rejected alternative | All five records agree with the code and with their register rows, and the three tests ADR-006 names exist; no finding |
| C13 | Decision register (`docs/00-overview/decision-register.md`) | `tech-lead` | `.ai/roadmap.yaml`, `.ai/tasks/**`, `src/mkobi/queue_exporter.py`, every ADR it names | semantic review; a register integrity sweep for duplicate ids, supersession chains and ADR references | 110 id rows, no duplicate id, every supersession target active and every ADR reference resolves; `DP-11-D`'s consequence and `EB-2`'s task state do not (F32, F33) |

The `api-inventory -Check` lane the inventory names for the five contract sets was invoked as
`uv run --no-sync python .ai/tools/generate_api_inventory.py --check` and exited `1` at import with
`Missing required dependencies: magic` — this host venv carries no `python-magic`, and nothing was
installed. The operation-set comparison was therefore made directly: the OpenAPI artifact and the
committed inventory each carry 73 operations and the two sets are identical, and every operation a
contract set names was resolved against the routers. The lane's host state is recorded, not passed;
it is the same limitation the independent acceptance report records at `A29`.

The sweep also re-read its own first pass. The count of **sixty-eight** Markdown documents was true at
the revision it names; the live tree carries **sixty-nine**, because `docs/roadmap/r-07-execution-batch.md`
was added afterwards and is classified by the existing `docs/roadmap/` row. The historical sentence
stays, and the live figure is recorded here rather than edited into a past claim (F35).

### Findings — second pass

One disposition per finding, in the vocabulary [Closure](development-process.md#closure) enumerates.
`bounded_deferred` carries the owner, the re-entry condition and the review date; `pending_decision`
carries the decision request, the owner and what the answer unblocks; `verified_no_change` carries the
evidence and the revision. A correction is applied in this change set only for the record's own row.

| # | Document | Claim | Source of truth | Correction | Disposition |
| --- | --- | --- | --- | --- | --- |
| F8 | `docs/01-auth/auth-api.md:144-150` | The registration-request `201` body is `{message, id}` | `RegistrationRequestResponse` requires `id`, `email` and `status` (`src/mkobi/models/auth.py:123-128`; OpenAPI artifact) | Replace the example with `{id, email, status: pending}` | `bounded_deferred`: `tech-lead`, re-entry 2027-01-11 sweep |
| F9 | `docs/01-auth/auth-api.md:404-408` | `current_password` is bounded to the 262 144-byte transport envelope | The bound is 72 UTF-8 bytes (`src/mkobi/models/auth.py:290-316`, `src/mkobi/core/security.py:38`), as the same document states at line 416 | State the 72-byte hash ceiling and drop the envelope sentence | `bounded_deferred`: `tech-lead`, re-entry 2027-01-11 sweep |
| F10 | `docs/02-dashboards/dashboards-api.md:663-664` | The package-apply body carries only `name` and `description`, and an acknowledgment cannot be attached | `DashboardPackageApplyRequest.acknowledge_data_invalidation` exists and the service refuses an invalidating apply without it (`src/mkobi/services/dashboard_package_service.py:463-470`; OpenAPI artifact) | Accept the field and remove "or acknowledgment" | `bounded_deferred`: `tech-lead`, re-entry 2027-01-11 sweep |
| F11 | `docs/02-dashboards/dashboard-configuration-api.md:292-298` (also 335, 351) | Graph create, update and delete are "Admin only" | A dashboard `admin` grant is sufficient and the global `admin` role only bypasses the check (`src/mkobi/api/routes/graphs.py:100-115`, `src/mkobi/api/deps.py:892-898`); the refusal is `403 PERMISSION_DENIED` "You do not have admin access to this dashboard" | Say "dashboard admin or global admin" and quote the real refusal detail | `bounded_deferred`: `tech-lead`, re-entry 2027-01-11 sweep |
| F12 | `docs/03-processing/processing-api.md:91` | The upload response is `200 OK` | The route returns `201 Created` (`src/mkobi/api/routes/upload.py:518-523`; OpenAPI artifact) | Change to `201 Created` | `bounded_deferred`: `tech-lead`, re-entry 2027-01-11 sweep |
| F13 | `docs/03-processing/task-queue.md:90-94,128` | `ProcessingStatus` has five members | It has six, including `QUEUED` (`src/mkobi/models/enums.py:88-96`), which the worker claims and the API documents use | Add `QUEUED` to the member list and the transition diagram | `bounded_deferred`: `tech-lead`, re-entry 2027-01-11 sweep |
| F14 | `docs/04-admin/admin-api.md:421` | The registration-request list accepts a `status` filter | The route declares only `skip` and `limit` (`src/mkobi/api/routes/admin.py:405-415`; OpenAPI artifact) | Remove the parameter row | `bounded_deferred`: `tech-lead`, re-entry 2027-01-11 sweep |
| F15 | `docs/04-admin/admin-api.md:476,486-488,552` | A transition refusal answers `Request already <status>` | The detail is the fixed string "Registration request is not pending" (`src/mkobi/api/routes/admin.py:425-439`) | Quote the fixed detail | `bounded_deferred`: `tech-lead`, re-entry 2027-01-11 sweep |
| F16 | `docs/06-backend/configuration.md:123` | The stale horizon is shared by the boot-time `UPLOADED` marker | The marker runs inside the periodic reconciler tick (`src/mkobi/workers/data_worker.py:2273-2280`), as `architecture.md:508` says | Replace "boot-time" with "periodic reconciler tick" | `bounded_deferred`: `tech-lead`, re-entry 2027-01-11 sweep |
| F17 | `docs/06-backend/architecture.md:524-526` | There are five `AsyncEngine` construction sites and two are per-call | Six sites (`src/mkobi/db/session.py:254`, `src/mkobi/db/starter.py:261,387,470,622`, `alembic/env.py:144`), so three are per-call | Add the sixth row and change five/two to six/three | `bounded_deferred`: `tech-lead`, re-entry 2027-01-11 sweep |
| F18 | `docs/06-backend/architecture.md:62-65,186` | Nine `await db.commit()` sites remain in six route modules, and the accepted-debt list names `dashboards_graphs.py` while `dashboards_filters.py` imports two repository classes | Six sites in five modules (`admin.py:510`, `dashboard_packages.py:92`, `dashboards_access.py:217`, `dashboards_crud.py:159`, `dashboards_filters.py:99,171`); the importers are `admin.py`, `auth.py`, `dashboards_filters.py` (three classes) and `data.py`, and `dashboards_graphs.py` imports none | Correct the count and the module list | `bounded_deferred`: `tech-lead`, re-entry 2027-01-11 sweep |
| F19 | `docs/07-frontend/auth-flow.md:251`, `docs/07-frontend/frontend-security.md:113` | A `403 PERMISSION_DENIED` is transient | `PERMISSION_DENIED` is in `AUTHORITATIVE_FAILURE_CODES`, so the verdict is terminal (`frontend/src/shared/api/authoritativeFailure.ts:33-43,59-65`; `frontend/src/shared/auth/identityFailure.ts:66-73`) | Move the 403 into the terminal arm and drop the identity-loop rationale | `bounded_deferred`: `tech-lead`, re-entry 2027-01-11 sweep |
| F20 | `docs/07-frontend/pages.md:484` | A wrong current password answers `401` | It answers `422 VALIDATION_ERROR` (`src/mkobi/api/routes/auth.py:876-890`; `auth-api.md:399`) | Change to `422 VALIDATION_ERROR` | `bounded_deferred`: `tech-lead`, re-entry 2027-01-11 sweep |
| F21 | `docs/07-frontend/pages.md:437`, `docs/08-security/access-control.md:363` | Self-deletion is available to non-admin users only | The endpoint authenticates any user and enforces only the last-active-administrator invariant (`src/mkobi/api/routes/users.py:288-319`, `src/mkobi/services/user_service.py:404-446`); only the UI hides the button (`UserProfile.tsx:139`) | Say the API admits any authenticated user and the UI hides it for administrators | `bounded_deferred`: `tech-lead`, re-entry 2027-01-11 sweep |
| F22 | `docs/08-security/access-control.md:209` | `DELETE /api/v1/dashboards/:id` requires the global admin role | It requires `dashboard:admin`, and the global role only short-circuits the check (`src/mkobi/api/routes/dashboards_crud.py:437-456`, `src/mkobi/api/deps.py:892-898`) | Say "dashboard admin or global admin" | `bounded_deferred`: `tech-lead`, re-entry 2027-01-11 sweep |
| F23 | `docs/08-security/access-control.md:264`, `docs/07-frontend/frontend-security.md:208` | `POST /api/v1/upload/:dashboard_id/process` exists and validates task ownership | No such operation exists in the OpenAPI artifact or the router (`src/mkobi/api/routes/upload.py:518-538,541,598`) | Remove the row and the sentence, or cite the status and result routes | `bounded_deferred`: `tech-lead`, re-entry 2027-01-11 sweep |
| F24 | `docs/08-security/security-overview.md:50,77-78` | The upload surface keeps a single peer-keyed limit configured from the environment | The upload limiter is keyed `upload:{user_id}` at a fixed 100 attempts per 3600 s (`src/mkobi/api/routes/upload.py:343-350`); only client errors are peer-keyed | State the per-user fixed bound and restrict the exclusion sentence to client errors | `bounded_deferred`: `tech-lead`, re-entry 2027-01-11 sweep |
| F25 | `docs/09-database/schema-processing.md:402-412` (also `indexes.md:240`, `schema-access.md:139`, `migration-index-policy.md:263`) | The `success` value and the `queued`, `error_code` and `detail` additions were made by revisions `4479eb53fd4e`, `c3d4e5f6a7b8`, `82739c97fde1`, `e5f6a7b8c9d0` and `f47ac18b5b9e` | None of those revisions exists in the chain or in git; the consolidated baseline `000000000000` creates the enum values and the columns (`alembic/versions/000000000000_initial_schema.py:65-74,250-255`) | Re-attribute the objects to the baseline or mark the ids as pre-consolidation history | `bounded_deferred`: `tech-lead`, re-entry 2027-01-11 sweep |
| F26 | `docs/09-database/enums.md:641` | Six `StrEnum` classes have PostgreSQL ENUM types | Nine do, the three ingestion types included (`src/mkobi/db/models/ingestion_batch.py:49,82,154`); `indexes.md:335` already says nine | Say six of nine or add the three rows | `bounded_deferred`: `tech-lead`, re-entry 2027-01-11 sweep |
| F27 | `docs/09-database/schema-core.md:33` | Only `aggregated_data` uses `BIGSERIAL` | `dashboard_filter_values.id` is also `BIGSERIAL` (`alembic/versions/000000000000_initial_schema.py:294`; `src/mkobi/db/models/dashboard_filter_values.py:58-63`) | Name both exceptions | `bounded_deferred`: `tech-lead`, re-entry 2027-01-11 sweep |
| F28 | `docs/10-deployment/dependency-maintenance.md:387-396,446` | Four CI checks exist and `ci` defines four jobs | `ci` defines six; `ci-postgresql18-parity` and `ci-host-contracts` are missing from the table and the pilot list (`.github/workflows/ci.yml:197-198,686-687`) | Add both rows and change the pilot count to six | `bounded_deferred`: `tech-lead`, re-entry 2027-01-11 sweep |
| F29 | `docs/10-deployment/deployment.md:1028-1031` | The bootstrap upgrades an empty cluster to `000000000008` | The single head is `000000000012` (`alembic/versions/000000000012_add_ingestion_batch_stage_instants.py:21-22`; `alembic heads`) | State the current head | `bounded_deferred`: `tech-lead`, re-entry 2027-01-11 sweep |
| F30 | `docs/11-guides/docker.md:122-124`, `docs/10-deployment/deployment.md:600` | The test compose is invoked without `--env-file`, so `.env.example` is never read | An isolated checkout prefixes `--env-file .env.example` (`Makefile.ps1:246`), as `worktree-development.md:191-193` says | Scope the claim to a non-isolated checkout | `bounded_deferred`: `tech-lead`, re-entry 2027-01-11 sweep |
| F31 | `docs/11-guides/docker.md:112,118-119` | The development frontend host port is fixed, with no variable | It is `${FRONTEND_HOST_PORT:-5173}` (`docker/docker-compose.override.yml:127`; `.env.example:76`) | Name the variable and add it to the variable list | `bounded_deferred`: `tech-lead`, re-entry 2027-01-11 sweep |
| F32 | `docs/00-overview/decision-register.md:115` | `DP-11-D`: the queue-depth alert "has no metric source yet because `PERF-009` is unbuilt, so it reads zero" | `mkobi_rq_queue_depth` ships (`src/mkobi/queue_exporter.py:236-240`; `deployment.md:1526` states the alert is no longer blind) | Supersede the row, or reword its consequence to the missing alert rule alone | `pending_decision`: owner `maintainer`; request: does the ruling's consequence get superseded or reworded; unblocks an accurate register; review `2027-01-11` |
| F33 | `docs/00-overview/decision-register.md:182` | `EB-2`: tasks `413` and `414` "stay blocked" | Both records are `pending` (`.ai/tasks/todo/413-migrate-perf-02-into-a-batch-with-perf-01-as-negative-control.yaml:4`, `414-independently-qualify-the-execution-batch-mechanism.yaml:4`), and `blocked` is a distinct validated status | Decide whether the ruling asserts the status or the dependency in prose, and align the row or the records | `pending_decision`: owner `maintainer`; request: which reading is the ruling; unblocks a register row and two task states that name the same fact once; review `2027-01-11` |
| F34 | This record, Due state, Hosted scheduling row | The row said only "Unproven" and named no owner, evidence or commitment | Plan 97 decision 7 fixes the owner and the next due date; the task requires the exact evidence a hosted run must produce | The row now names `maintainer`, the run id, trigger time and produced report a proof needs, and the `2027-01-11` commitment | Corrected in this change set |
| F35 | This record, Evidence | The inventory classifies "all sixty-eight Markdown documents under `docs/`" | The live tree carries sixty-nine; `docs/roadmap/r-07-execution-batch.md` was added after `57c7570b` and is classified by the `docs/roadmap/` row | None: the sentence is revision-scoped history and the live figure is recorded in Coverage | `verified_no_change`, observed at `622485cb` |

This change set edits the record and the inventory row only. Each correction above belongs to the
document that carries the claim, so it is routed with an owner and a date rather than smuggled into a
coverage record; the `2027-01-11` sweep starts from this table and applies each correction as a
checklist instead of re-deriving the contradiction.

Twenty-eight findings were raised. One is corrected in this change set (F34), one is verified with no
change needed (F35), two await a maintainer decision (F32, F33) and twenty-four are routed to
`tech-lead` with the `2027-01-11` re-entry. Nothing was dropped and no finding is left without an
owner.

### Sweep status

The sweep is complete over two passes: the 2026-12-11 pass covered the product and governance layer
and disclosed the rest, and the 2026-12-13 pass covered the thirteen categories that disclosure named
with the owner, source, check and evidence above. The hosted monthly scheduler remains unproven and
unclaimed: owner `maintainer`, the re-run evidence stated in Due state, and the `2027-01-11`
commitment; no sentence here reports it as executed. The next monthly sweep is due `2027-01-11` and
starts from this table.

