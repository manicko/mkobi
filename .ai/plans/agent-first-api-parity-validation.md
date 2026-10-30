# Independent Architecture Validation Report — Agent-First / API Parity Migration Plan

**Date:** 2026-10-30
**Validator:** Independent Principal Software Architect
**Subject:** `.ai/plans/agent-first-api-parity-migration.md`
**Method:** Read-only inspection of `src/mkobi`, `frontend/src`, `tests`, `docs`, `.ai/*`, and repo command entry points. No code modified. No tests executed.

---

## A. Executive Verdict

**APPROVED WITH CONDITIONS**

The migration plan is technically sound, evidence-based, and appropriately conservative. Its core conclusion — that the application already satisfies Agent-First principles for the surface agents need and that the remaining work is documentation, drift guards, and UI convergence — is **verified against the actual repository**.

Three mandatory corrections are required before implementation begins:

1. **The ingestion batch routes' authorization gap in the dashboard-scope-access sweep must be resolved** (Finding P1-01). Seven batch routes enforce authorization inside the service rather than through FastAPI `Depends`, and the sweep's exemption register omits them entirely. This must be rectified before S4a guards can be meaningful.
2. **The stale `.ai/context/commands.md` contains a dead reference to `.ai/builders/build.bat`** (Finding P2-02). The plan correctly identifies this but does not specify that the entire file must be rewritten to use `.\Makefile.ps1` targets.
3. **The plan's test module count (97) is overstated** (Finding P3-01). The actual count is 93. This is cosmetic but should be corrected to maintain credibility.

The plan correctly rejects MCP, CLI frameworks, new abstraction layers, and unnecessary infrastructure. Its six stages are correctly ordered and independently verifiable. No security regressions are introduced. The browserless verification strategy is feasible with existing infrastructure.

---

## B. Findings Register

| ID | Severity | Plan Section | Finding | Repository Evidence | Required Correction |
|---|---|---|---|---|---|
| **P1-01** | **P1 — High** | §2.5 rows 30–33; §6 S6 | **Ingestion batch routes (7 endpoints) are not covered by the dashboard-scope-access sweep.** `tests/test_dashboard_scope_access_sweep.py` checks that every `{dashboard_id}`-scoped operation resolves `require_dashboard_read_access`, `require_dashboard_write_access`, or `require_dashboard_admin_access` via `Depends`. The batch routes (`POST/GET/PUT /dashboards/{dashboard_id}/ingestion-batches/*`, `DELETE /dashboards/{dashboard_id}/data`) enforce authorization inside `IngestionBatchService.managed_target()` via `ManagedDashboardGuard.authorize()`, not through a `Depends` gate. The sweep's exemption register (`EXEMPT_OPERATIONS`) contains only 2 entries (`GET /dashboards/{id}` and `POST /upload/{id}`) — the 7 batch routes are **not registered**. This means either: (a) the sweep is currently failing on these routes (the test is red), or (b) the routes were added after the sweep was last verified. Either way, the plan proposes adding S4a drift guards without acknowledging this unresolved authorization-audit gap. | `src/mkobi/api/routes/ingestion_batches.py`: 7 route handlers use only `Depends(get_db_dependency)` and `Depends(get_ingestion_batch_service)`. Authorization enforced at `src/mkobi/services/ingestion_batch_service.py` line 144: `await self.guard.authorize(db, dashboard_id, DashboardPermission.EDIT, required=True)`. `tests/test_dashboard_scope_access_sweep.py` lines 131–169: only 2 exempted operations, neither batch-related. | **ADD to S4a prerequisites:** Before S4a guards ship, either (a) add the 7 batch route `(path, method)` pairs to `EXEMPT_OPERATIONS` in `test_dashboard_scope_access_sweep.py` with enforcement-site documentation (citing `IngestionBatchService.managed_target` and the refusing-side tests in `tests/dashboard_packages/test_batch_api.py`), or (b) move batch route authorization onto `Depends` by adding `require_dashboard_write_access` / `require_dashboard_admin_access` to each route. Option (a) is preferred as it matches the existing exemption pattern and avoids changing route signatures. |
| **P2-01** | **P2 — Medium** | §2.1 row 2 | **OAuth-style form login claim is imprecise.** The plan classifies `POST /auth/login/form` as "OAuth-style form login" and states it is tested in `tests/test_auth_api.py`. The endpoint exists but is an application/x-www-form-urlencoded login alternative, not OAuth. This is a documentation imprecision, not a functional gap. | `src/mkobi/api/routes/auth.py`: `@router.post("/auth/login/form")` with `response_model=TokenWithUser` — form-encoded login, not OAuth. | **MODIFY** — Correct the classification to "Form-encoded login (for non-JSON clients)" or similar. The parity assessment (Complete) is correct regardless. |
| **P2-02** | **P2 — Medium** | §6 S1/T1.2 | **`.ai/context/commands.md` is stale but the plan's fix scope is incomplete.** The file references `build.bat` (line 80), pre-`Makefile.ps1` docker snippets, and uses inconsistent compose commands. The plan says "Rewrite to mirror current canonical targets" but does not explicitly state that ALL stale content must be removed, including the `build.bat` mandate on line 80 and the raw `docker compose -f docker/...` commands without `-p` project names on lines 28–35. | `.ai/context/commands.md` line 80: `ALWAYS run C:\py_dev\mkobi\.ai\builders\build.bat` — path does not exist. Lines 28–35: raw `docker compose` commands without `-p mkobi` / `-p mkobi-test` project names. | **MODIFY** — S1/T1.2 scope must explicitly include: (a) delete the `build.bat` mandate (line 80–81), (b) replace all raw docker compose commands with `.\Makefile.ps1` targets, (c) verify every referenced path exists. |
| **P2-03** | **P2 — Medium** | §6 S4a | **The frontend URL-literal guard (T4.2) is described as optional but its feasibility is questionable.** The plan proposes a vitest test asserting "every URL literal under `frontend/src/{features,shared}/api` corresponds to an entry in the committed inventory." However, frontend API calls use `axiosInstance` with relative paths (e.g., `/dashboards/my`), and the `API_PREFIX` (`/api/v1`) is prepended by the axios `baseURL`. A literal URL scan would need to account for this indirection. The plan does not specify whether the guard should check full paths or relative paths, or how it handles the `baseURL` prefix. | `frontend/src/shared/api/axiosInstance.ts`: `baseURL: '/api/v1'`. All API call sites use relative paths like `/dashboards/my`, `/auth/login`, etc. | **MODIFY** — T4.2 must specify: (a) whether URLs are checked with or without the `/api/v1` prefix, (b) how to handle the `baseURL` indirection, (c) how to handle parameterized paths (e.g., `/dashboards/${id}`). Alternatively, **DEFER** T4.2 entirely — the backend guard (T4.1) is sufficient for drift detection, and the frontend guard adds complexity without clear benefit given that all frontend API calls already go through a single `axiosInstance`. |
| **P3-01** | **P3 — Low** | §1.2 item 6 | **Test module count is overstated.** The plan states "97 test modules at `tests/` root." The actual count is 93. | `Get-ChildItem -LiteralPath "tests" -Filter "*.py" -File -Depth 0` returns 93. | **MODIFY** — Correct to 93. |
| **P3-02** | **P3 — Low** | §1.2 item 6 | **Subdirectory test module count is not stated.** The plan mentions "`tests/api/`, `tests/core/`, and 26 modules in `tests/dashboard_packages/`" but the actual count in `tests/dashboard_packages/` is 25 test modules (plus `conftest.py` and `query_fixtures.py`). | `tests/dashboard_packages/` contains 25 `test_*.py` files plus 2 support files. | **MODIFY** — Correct to 25 test modules + 2 support files. |
| **P3-03** | **P3 — Low** | §2.3 row 15 | **Global graphs CRUD parity classification is Complete but the frontend has no graph management UI.** The plan classifies graph CRUD as "Admin-created via API; consumed by view." While technically correct (the API exists), this differs from the parity standard applied to other admin operations (e.g., user management) which have both API and UI coverage. This is consistent with the plan's approach but worth noting for completeness. | `frontend/src/features/admin/api/adminApi.ts`: no graph CRUD functions. Graph CRUD is API-only. | **No change required** — this is correctly classified as API-complete per the plan's own standard. Noted for awareness. |
| **P3-04** | **P3 — Low** | §2.6 row 37 | **`resetUserPassword` in `adminApi.ts` uses `POST /admin/users/{userId}/reset-password`.** The plan correctly lists this endpoint. However, the frontend's temp password retrieval uses `POST /admin/temp-passwords` (POST body), not the deprecated `GET` variant. The plan's matrix row 37 correctly reflects this. | `frontend/src/features/admin/api/adminApi.ts`: `retrieveTempPassword` calls `POST /admin/temp-passwords` with body `{retrieval_token}`. | **Verified — no correction needed.** |

---

## C. Verified API Parity Assessment

### C.1 Capabilities Already Compliant (Verified)

All 39 operations classified "Complete" in the plan's §2 matrix are verified against the actual repository:

| Area | Verified Endpoints | Verification Method |
|---|---|---|
| Authentication & session | 8 endpoints (`/auth/*`) | `src/mkobi/api/routes/auth.py` + `frontend/src/features/auth/api/authApi.ts` |
| Dashboard CRUD | 6 endpoints (`/dashboards/*`) | `src/mkobi/api/routes/dashboards_crud.py` + `frontend/src/features/admin/api/adminApi.ts` |
| Dashboard access | 3 endpoints | `src/mkobi/api/routes/dashboards_access.py` |
| Graphs, layouts, filters, processing config | 16 endpoints | Respective route files + admin API |
| Data queries (legacy + managed) | 3 endpoints | `data.py`, `dashboard_queries.py` |
| Upload (legacy) | 3 endpoints | `upload.py` + `uploadApi.ts` |
| Admin users & registration | 10 endpoints | `admin.py`, `users.py` |
| Processing logs, health, client errors | 5 endpoints | Respective route files |

**Key verification:** Every frontend API module (`authApi.ts`, `dashboardApi.ts`, `managedDashboardApi.ts`, `uploadApi.ts`, `adminApi.ts`, `userApi.ts`) calls only backend REST endpoints. No business logic exists exclusively in frontend event handlers. All mutations route through the `axiosInstance` → REST API → Service → Repository chain.

### C.2 Confirmed Gaps

| Gap | Plan ID | Verified | Details |
|---|---|---|---|
| Upload UI uses legacy single-file flow, not batch API | GAP-1 | **CONFIRMED** | `UploadModal.tsx` line 59: `fileStates[0].processingLogId` — only first file's log polled. No batch API calls anywhere in frontend. `IngestionBatchStatus` is listed in `SERVER_ONLY_FAMILIES` in `frontend/src/shared/types/enums.ts` line 93. |
| Broken agent entry points | GAP-2 | **CONFIRMED** | `.ai/structure/` does not exist. `.ai/builders/` does not exist. `AGENTS.md` lines 8–9 reference dead paths. `.ai/context/commands.md` line 80 references nonexistent `build.bat`. `docs/STRUCT.md` exists and is the correct structure reference. |
| No capability inventory or verification recipes | GAP-3 | **CONFIRMED** | No `api-capability-inventory.md` or `agent-verification-playbook.md` exists under `docs/99-reference/` or `.ai/context/`. |
| Client-only filter state in sessionStorage | GAP-4 | **CONFIRMED (by design)** | `UnmanagedDashboardView.tsx`: `FILTER_STORAGE_KEY_PREFIX` + `sessionStorage`. Correctly classified as presentation state — the effective query is always re-derived from the API payload. |
| Production tier serves no OpenAPI | GAP-5 | **CONFIRMED (by design)** | `app.py`: `documents_enabled = config.environment != EnvironmentEnum.PRODUCTION` gates all three doc URLs. Nginx is the production control. |
| No batch enumeration route | GAP-6 | **CONFIRMED** | `ingestion_batches.py` has 7 endpoints: create, status (by id), upload member, finalize, load, cancel, clear data. No `GET /dashboards/{did}/ingestion-batches` list endpoint exists. |
| Unpaginated list endpoints (admin grids) | GAP-7 | **CONFIRMED (observation)** | Admin grids use client-side MUI DataGrid (`initialState.pagination`). Server-side pagination exists on `/admin/users`, `/dashboards/`, `/admin/logs/`, `/dashboards/{id}/filter-values`. |

### C.3 Incorrectly Identified Gaps

**None.** All gaps identified in the plan are verified against the repository.

### C.4 Missing Gaps (Not in Plan)

| ID | Gap | Evidence | Recommendation |
|---|---|---|---|
| **MG-1** | **No programmatic package lifecycle operations on frontend.** The frontend has `DashboardPackageBinding`, `DashboardPackagePreview`, `DashboardPackageApplyRequest` types in `api.types.ts` but no API functions calling `package-preview`, `package-apply`, or `package-reset` endpoints. Package provisioning is API-only. | `frontend/src/shared/types/api.types.ts` defines the types. `frontend/src/features/admin/api/adminApi.ts` has no package functions. Zero grep matches for `package-preview\|package-apply\|package-activate\|package-deactivate\|package-bind\|package-reset` in frontend. | **No action required.** This is consistent with the plan's classification (row 13: "UI: none (admin/API-driven by design)"). Package provisioning is intentionally API-only. Document in inventory. |
| **MG-2** | **`createUser` in adminApi hits `/users/`, not `/admin/users/`.** This is an endpoint routing asymmetry. The admin user creation endpoint lives at `/users/` (shared with self-registration path), while other admin user operations are at `/admin/users/{id}/*`. | `frontend/src/features/admin/api/adminApi.ts` line 23: `createUser` calls `POST /users/`. Backend: `routes/users.py` handles both admin creation and self-service operations. | **No action required.** This is an existing design decision, not a parity gap. The endpoint works correctly for both admin and self-registration contexts. Note in inventory. |

### C.5 Features That Legitimately Remain UI-Specific

The plan correctly identifies 4 presentation-only interaction categories (rows 43–46):

1. **DataGrid client-side sorting/pagination/filtering** — presentation over complete data lists; underlying queries are API-complete.
2. **Filter panel debounce/Apply/Reset UX** — every applied state becomes an API payload.
3. **Toasts, ConfirmDialog, clipboard, date formatting** — pure presentation utilities.
4. **Protected route / role-based rendering** — server authorization is the security boundary.

These classifications are verified and correct.

---

## D. Architecture Review

### D.1 Clean Architecture Compliance

**ASSESSMENT: STRONG COMPLIANCE**

The backend maintains strict API → Service → Repository layering, enforced by:
- `tests/test_api_layering.py` — routes must not construct raw SQL or hold business logic
- `tests/test_route_error_detail_vocabulary.py` — routes must not interpolate error details
- `tests/test_collection_route_bounds.py` — collection routes must declare bounded limits
- `tests/test_dashboard_scope_access_sweep.py` — dashboard-scoped operations must resolve access dependencies

The frontend maintains Feature-Sliced Design with:
- `frontend/src/shared/__tests__/layering.test.ts` — `shared/` must never import from `features/`
- Registration patterns (refresh handler, identity loader, error message registry) that break circular dependencies
- TanStack Query for all server state

The plan preserves these boundaries. No new layers are introduced. Agents use the same REST API as the UI.

### D.2 Business-Logic Reuse

**ASSESSMENT: FULL REUSE**

The plan correctly identifies that UI and programmatic consumers share one service layer. The `ManagedDashboardGuard` is injected into all dashboard-scoped services via `get_managed_dashboard_guard` in `deps.py` (lines 745–759). Authorization is consistently enforced:
- Route-level: `require_dashboard_read_access`, `require_dashboard_write_access`, `require_dashboard_admin_access` (for routes that declare them)
- Service-level: `ManagedDashboardGuard.authorize()` (for batch routes, managed queries, package operations)

### D.3 API Contract Consistency

**ASSESSMENT: STRONG**

- RFC 7807 error format on all error paths, with stable `ErrorCode` StrEnum
- Pydantic v2 response models with `additionalProperties: false` where appropriate
- OpenAPI served at `/openapi.json` in non-production tiers
- Cross-language enum parity test (`frontend/src/shared/types/__tests__/enums.test.ts`)
- Cross-language API prefix parity test (`frontend/src/shared/config/env.test.ts`)

### D.4 Security Boundaries

**ASSESSMENT: PRESERVED**

The plan explicitly preserves:
- JWT authentication (15-min access + httpOnly refresh cookie)
- RBAC with dashboard-level permissions
- Rate limiting (dual-bound: per-identifier + per-peer)
- Token revocation (Redis-backed, per-JTI + per-user markers)
- Managed dashboard guards (package-owned names reserved, managed mutation rejection)
- 403/404 dual-signal for dashboard existence protection
- No API keys, no service tokens, no bypasses introduced

**One concern noted (P1-01):** The ingestion batch routes enforce authorization inside the service rather than through `Depends`. This is architecturally valid (the authorization happens before any data mutation) but the dashboard-scope-access sweep does not account for this pattern. The sweep should either exempt these routes with documentation or the routes should add explicit `Depends` gates. This does not represent a security gap — the authorization IS enforced — but it is an auditability gap.

### D.5 Testability

**ASSESSMENT: STRONG**

- 93 test modules at `tests/` root + 25 in `tests/dashboard_packages/` + 2 in subdirectories
- Per-run isolated databases (`bidb_test_<run_token>`)
- In-memory ASGI transport for API tests (no HTTP server needed)
- vitest for frontend pure-function and component tests (no browser needed)
- Meta-tests enforce architectural rules at source level
- Upload staging isolated to per-run temp directories

### D.6 Maintainability

**ASSESSMENT: GOOD**

The plan adds:
- Documentation artifacts (inventory, playbook) — low maintenance burden
- Test-only drift guards (S4a) — self-verifying, fail CI on drift
- UI convergence (S5) — owned by separate plan, no new backend work

The plan explicitly rejects:
- MCP/WebMCP servers
- CLI frameworks
- TS codegen pipelines
- New abstraction layers
- Database schema changes

### D.7 Architectural Complexity

**ASSESSMENT: NO INCREASE**

The plan's target architecture diagram (§3) is the current architecture with access planes made explicit. No new components, services, or dependencies are introduced. The six stages are documentation, tests, and UI convergence — zero new runtime infrastructure.

---

## E. Migration Plan Corrections

| ID | Classification | Plan Reference | Current Text / Design | Correction |
|---|---|---|---|---|
| **C-01** | **ADD** | §6 S4a prerequisites | S4a (parity drift guards) is listed as depending only on S1+S2. | **Add prerequisite:** Before S4a ships, resolve P1-01 (ingestion batch routes in dashboard-scope-access sweep). Either add the 7 batch route entries to `EXEMPT_OPERATIONS` in `test_dashboard_scope_access_sweep.py`, or add explicit `Depends` gates. The sweep must be green before S4a guards can be meaningful. |
| **C-02** | **MODIFY** | §6 S1/T1.2 | "Rewrite `.ai/context/commands.md` to mirror the current canonical targets" | Expand scope to explicitly require: (a) deletion of `build.bat` mandate on line 80–81, (b) replacement of all raw `docker compose -f docker/...` commands with `.\Makefile.ps1` targets using explicit `-p` project names, (c) verification that every referenced path exists. |
| **C-03** | **MODIFY** | §6 S4a/T4.2 | "vitest test asserting every URL literal under `frontend/src/{features,shared}/api` corresponds to an entry in the committed inventory" | Either: (a) specify the URL matching rules (with/without `/api/v1` prefix, parameterized path handling, `baseURL` indirection), or (b) **DEFER** T4.2 — the backend guard (T4.1) is sufficient for drift detection. The frontend guard duplicates the backend guard's purpose with additional complexity. |
| **C-04** | **MODIFY** | §1.2 item 6 | "97 test modules at `tests/` root" | Correct to 93. |
| **C-05** | **MODIFY** | §1.2 item 6 | "26 modules in `tests/dashboard_packages/`" | Correct to "25 test modules + conftest.py + query_fixtures.py" or simply "25 test modules." |
| **C-06** | **MODIFY** | §2.1 row 2 | "OAuth-style form login (BO)" | Correct to "Form-encoded login (for non-JSON clients)" or "Application/x-www-form-urlencoded login." The endpoint is not OAuth. |
| **C-07** | **KEEP** | §6 S6 | Batch enumeration route (OPTIONAL, GATED) | Keep as deferred. No verified consumer currently needs this. The plan's gating mechanism (explicit user approval + demonstrated need) is appropriate. |
| **C-08** | **KEEP** | §9.2 | Non-goals list | All 9 non-goals are correct and justified. No MCP, no CLI, no codegen, no server-side repagination, no auth relaxation, no production OpenAPI, no schema changes, no behavior changes. |
| **C-09** | **KEEP** | §3 target architecture | Agents ride the REST API as first-class ordinary clients | Correct design. Rejected alternatives (separate agent server, MCP, CLI) are properly justified. |
| **C-10** | **ADD** | §8.2 | Unverified assumptions | Add: "Whether `test_dashboard_scope_access_sweep.py` currently passes or fails on the 7 ingestion batch routes." This directly affects S4a readiness. |

---

## F. Dependency and Execution Review

### F.1 Phase Ordering

**ASSESSMENT: CORRECT**

S1 → S2 → S3 → S4 → S5 → S6 is the correct dependency order:

- **S1 (entry points):** No dependencies. Documentation-only. Unblocks all subsequent stages.
- **S2 (inventory):** Depends on S1 (entry points must be correct so inventory is linked). Documentation + generation command.
- **S3 (playbook):** Depends on S2 (recipes link to inventory). Documentation + one-time smoke test.
- **S4 (drift guards):** Depends on S1+S2. Tests only. **Must also depend on P1-01 resolution** (see C-01).
- **S5 (UI convergence):** Depends on plan 23 B05 acceptance. UI-only. No agent-facing dependency.
- **S6 (batch enumeration):** Gated on explicit approval. No dependency on other stages.

### F.2 Missing Prerequisites

| Prerequisite | Required By | Status |
|---|---|---|
| P1-01 resolution (batch routes in sweep) | S4a | **MISSING** — must be added |
| S1 completion (correct entry points) | S2, S3, S4 | Explicitly declared |
| Plan 23 B05 acceptance | S5 | Explicitly declared |
| User approval + demonstrated need | S6 | Explicitly declared |

### F.3 High-Risk Migrations

**None.** All stages are documentation, tests, or UI convergence. No database migrations, no API contract changes, no infrastructure changes. The highest-risk stage is S5 (UI convergence), which is owned by a separate plan with its own acceptance gates.

### F.4 Tasks That Should Be Combined or Separated

| Recommendation | Rationale |
|---|---|
| **COMBINE T1.1 + T1.2** into a single PR | Both touch documentation entry points. A single atomic commit ensures consistency between `AGENTS.md` links and `.ai/context/commands.md` content. |
| **SEPARATE T4.2** from the main S4a delivery | The frontend URL-literal guard is optional and adds complexity. Ship T4.1 (backend guard) first; add T4.2 only if frontend drift is demonstrated. |
| **KEEP T4.3 conditional** | The plan correctly gates T4.3 on S3 findings. Do not pre-approve. |

### F.5 Blocking Decisions

| Decision | Blocker For | Urgency |
|---|---|---|
| P1-01 resolution approach (exempt vs. add Depends gates) | S4a | **Before S4a implementation** |
| T4.2 inclusion decision | S4a scope | **Before S4a implementation** |
| Plan 23 B05 acceptance | S5 | **External dependency — tracked, not owned** |

---

## G. Implementation Readiness Checklist

| Criterion | Assessment | Evidence / Notes |
|---|---|---|
| All significant assumptions verified | **PASS** | All 7 gaps verified against repository. Claims about API surface, service layer, authorization, and test infrastructure confirmed. Minor counting discrepancies (P3-01, P3-02) are cosmetic. |
| API Parity gaps grounded in actual code | **PASS** | Every gap cites specific files, line numbers, and symbols. GAP-1 (UploadModal.tsx line 59), GAP-2 (AGENTS.md lines 8–9, `.ai/context/commands.md` line 80), GAP-6 (ingestion_batches.py — absence of list route). |
| Existing capabilities reused | **PASS** | The plan reuses all existing APIs, services, test infrastructure, and deployment tooling. No new endpoints proposed (S6 is deferred and gated). |
| No duplicate business logic | **PASS** | Agents use the same REST API as the UI. No new service layer, no parallel implementation. |
| No unnecessary infrastructure | **PASS** | MCP, CLI, codegen, new frameworks all explicitly rejected. |
| Security preserved | **PASS** | JWT, RBAC, rate limiting, token revocation, managed guards all untouched. Agents authenticate identically to human users. |
| Backward compatibility addressed | **PASS** | S1–S4 are documentation and tests only. S5 is UI-only (API surface unchanged). S6 is additive and gated. No existing API contracts modified. |
| Browserless verification is feasible | **PASS** | Existing test infrastructure (per-run databases, ASGI transport, vitest with jsdom) already supports full browserless verification. The playbook (S3) documents existing capabilities; it does not create new ones. |
| Test prerequisites exist or are explicitly planned | **PARTIAL** | **Gap:** P1-01 (batch routes in dashboard-scope-access sweep) must be resolved before S4a. The sweep test must be green for S4a guards to be meaningful. All other test prerequisites exist. |
| Implementation phases are correctly ordered | **PASS** | S1→S2→S3→S4→S5→S6 dependency chain verified. Each stage is independently verifiable. |
| Acceptance criteria are measurable | **PASS** | Each stage has specific, testable acceptance criteria. Examples: "Every local path linked from AGENTS.md exists" (S1), "100% of mounted routes appear in inventory" (S2), "New/renamed route without inventory update fails the suite" (S4a). |
| Rollback strategy is adequate | **PASS** | S1–S4: `git revert` of doc/test commits. S5: feature-revert per plan 23. S6: remove route + service method + tests in one commit. |
| No unresolved critical architectural decisions | **PARTIAL** | **Open:** P1-01 resolution approach (exempt vs. Depends gates for batch routes). **Open:** T4.2 inclusion decision. Neither is a blocker for S1–S3 (documentation-only stages), but both must be resolved before S4a. |

---

## H. Final Go / No-Go Recommendation

### Verdict: GO — WITH MANDATORY CORRECTIONS

The migration plan is **ready to be handed to a coding agent for implementation of Stages S1–S3**, subject to the following mandatory corrections being applied before S4a begins:

### Mandatory Corrections (Blockers for S4a and beyond)

1. **Resolve P1-01:** Add the 7 ingestion batch route `(path, method)` pairs to `EXEMPT_OPERATIONS` in `tests/test_dashboard_scope_access_sweep.py`, documenting their enforcement site (`IngestionBatchService.managed_target()`) and refusing-side tests (`tests/dashboard_packages/test_batch_api.py`). This ensures the sweep is green before S4a drift guards are meaningful.

2. **Expand S1/T1.2 scope:** Explicitly require deletion of the `build.bat` mandate (`.ai/context/commands.md` line 80–81) and replacement of all raw `docker compose` commands with `.\Makefile.ps1` targets.

3. **Clarify T4.2 scope or defer it:** Either specify the URL matching rules for the frontend URL-literal guard, or defer T4.2 entirely (the backend guard T4.1 is sufficient).

### Optional Improvements (Not Blockers)

4. Correct the test module count from 97 to 93 (P3-01).
5. Correct the dashboard_packages test module count from 26 to 25 (P3-02).
6. Correct "OAuth-style form login" to "Form-encoded login" (P2-01).
7. Add P1-01 status to §8.2 "Unverified assumptions."

### What Can Start Immediately

Stages S1, S2, and S3 are **documentation-only** with zero runtime risk. They can begin immediately without waiting for P1-01 resolution. The S4a prerequisite (P1-01) only blocks the test-guard stage, not the documentation stages.

---

## Summary

The migration plan correctly identifies that the mkobi BI Dashboard is already API-first for the surface agents need. The genuine remaining work is narrow and well-scoped: repair agent entry points, produce capability-inventory and verification-recipe artifacts, add drift guards, and converge the upload UI onto the batch API. The plan rejects unnecessary complexity (MCP, CLI, codegen, new layers) and preserves all security boundaries.

The plan is technically correct, necessary, minimal, secure, and independently verifiable. With the three mandatory corrections applied, it is ready for phased implementation.

**The goal — maximum programmatic accessibility with minimum architectural complexity — is achievable through this plan.**
