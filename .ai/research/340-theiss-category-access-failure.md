# Research 340 — Trace the Theiss category access failure

**Task:** `.ai/tasks/done/340-trace-theiss-category-access-failure_DONE.yaml` (`type: research`, milestone `TRR-02`; moved from `todo/` by this task, byte-identically)
**Governing plan:** `.ai/plans/93-theiss-dashboard-rework-and-ingestion-observability.md` — finding `THF-01`
**Reported symptom (plan 93:11):** selecting `СРЕДСТВА ОТ БОЛИ В МЫШЦАХ И СУСТАВАХ` raises *"You do not have access to this dashboard"* and removes the entire report. Other categories work.
**Pinned revision:** `6116c7574aeaaaf4352ffc7acdca4ec912cffb74` (`worktree/mkobi-glowing-wolf-d9775abd`), working tree clean at start and end.
**Date:** 2026-12-10
**Verdict:** `go-with-changes` — the failing boundary is the managed scoped-read **authentication** boundary (`POST /dashboards/{id}/package-query`, `skipAuthRefresh: true`), not category authorization. Task 341's remediation target and hard constraints are in §8.

---

## 0. What could not be measured in this environment (AC1 fallback)

AC1 asks for pinned app/SPA/package/publication revisions, the same authorized principal, the applied period/audience/mode/metric/brands for the failing category and a working control, and the first failing request with status and sanitized RFC 9457 identity.

**None of that is available here, and none of it was invented.** The facts, measured:

| Capability | Evidence | Consequence |
|---|---|---|
| Live stack | the shared `mkobi` stack is deliberately down (another session holds it); this session was instructed not to start it | no request/response capture |
| Authenticated principal | no development principal is documented in `docs/`; prompting for credentials would require the down stack and an account this worktree does not own | no authorized session |
| Failing dashboard revision | the report references a dashboard on `feat/react` (`93:27`); this worktree has no pinned copy of it | no reproducible dashboard id/inputs |
| Theiss data on disk | `C:\py_dev\mkobi\data\tmp_uploads\theiss\data` (11 shards) exists but is only usable with the stack | no measured run |

Consequently this report is a **code-level classification with independent verification**: every claim below is either a `file:line` in this revision or a reproducible jsdom observation (§7.3). The one measured precedent is research 214's live run at `db45dfec` (§5.1). AC1's capture is therefore **unfulfilled and recorded as such**; §7.1 is the exact capture list that would complete it, and §8 states what remains unconfirmed without it.

---

## 1. The four render sites of the access copy

`MANAGED_ACCESS_DENIED_MESSAGE = 'You do not have access to this dashboard.'` (`frontend/src/features/dashboards/ui/managed/managedDashboardViewState.ts:51`). It has exactly four render sites in `frontend/src`, all in `ManagedDashboardView.tsx`:

| # | Site | Branch | What can select it |
|---|---|---|---|
| 1 | `:250` | V1 managed view, `failure?.kind === 'forbidden'` | legacy managed binding; Theiss is V2 and never reaches this component |
| 2 | `:1689` | V2 `failed?.kind === 'forbidden' \|\| failed?.status === 401` | a **scoped read** fault (option store, market or structure) |
| 3 | `:1724` | `!owned` (defensive early return) | authority/identity loss observed with a still-mounted view |
| 4 | `:1774` | `!props.authority` (defensive early return) | a null authority prop |

**Why `:1689` is the live path for this symptom.** `DashboardView.tsx:41-52` obtains `dashboard` from `useDashboard(id)`. `useDashboard` (`dashboardApi.ts:266-283`) computes `owned = authority !== null && ownsDashboardAuthority(...)` (`:272`) and returns `data: owned ? query.data : undefined` (`:282`). So when ownership or authority is lost, `data` becomes `undefined` in the same render, `DashboardView.tsx:42` no longer mounts `ManagedDashboardView`, and `:46-52` renders `DASHBOARD_LOAD_FAILED_MESSAGE` (`shared/api/errorSurfaces.ts:16`) — a *different* string. Sites `:1724`/`:1774` therefore only appear (a) in the render window between a cache/authority change and the host re-render, or (b) when a test re-renders the view with a stale dashboard prop, which is exactly what `ManagedDashboardView.test.tsx:3121-3134` does after `revokeLocalAuthenticatedSession()`. A user navigating normally cannot land on them.

The category interaction cannot move `sessionRevision` or the cached identity: `ownsDashboardAuthority` (`dashboardApi.ts:127-130`) reads only `isAuthenticatedSessionCurrent(authority.sessionRevision)` and the identity entry `authIdentityQueryKey(authority.sessionRevision)` for the same actor. A category selection changes neither, so a category-correlated report has exactly one in-view candidate: **`:1689`**.

**Consequence for the report's ambiguity (F-3).** Because one string serves four states, the maintainer's report cannot by itself distinguish denial, expiry, ownership loss and identity loss. §7 supplies the discriminating observations.

---

## 2. The authentication boundary: how a 401 becomes a denial

### 2.1 The read is deliberately sent without a refreshable credential

`requestManagedV2Query` (`managedDashboardApi.ts:392-433`) posts with

```
signal, authSessionRevision, skipErrorToast: true, skipAuthRefresh: true, timeout: 45_000
```

(`:410-413`; `skipAuthRefresh` at `:411`). The request interceptor sends an expired bearer as **nothing**:

- `getTokenWithExpirationCheck()` returns `null` when `isTokenExpired(token)` (`shared/auth/tokenStore.ts:288-293`), and its doc (`:276-287`) states the omission is intentional — the store is *not* cleared, so the mounted route guard keeps the session alive;
- `axiosInstance.ts:56-59` sets `Authorization` only when that call returns a token, otherwise deletes the header.

An expired access token therefore produces an **anonymous** `POST /dashboards/{id}/package-query`, which the auth dependency answers with 401 (§3).

### 2.2 The response interceptor is told not to recover

`axiosInstance.ts:117-123`: on `401`, if `config.skipAuthRefresh` (or a refresh was already attempted, or the URL is one of the auth/client-error endpoints) it **re-throws**. The refresh-and-retry-once path (`:124-128` → `refreshAccess` `:73-104`) is skipped entirely for this request.

`skipAuthRefresh` is used elsewhere for **writes**, where replaying a mutation would be wrong (`userApi.ts:14,22`; `ingestionBatchApi.ts:15,146`; `dashboardPackageApi.ts:113`; logout). Here the same flag is applied to a **read**, where the only thing it prevents is recovery.

### 2.3 The classifier refuses to name 401, and the host overrides it

`classifyManagedQueryError` (`managedDashboardApi.ts:517-549`) has no 401 branch: it falls through to `{ kind: 'unknown', status: 401 }`. Its doc comment says so deliberately — *"401 keeps its `unknown` kind so the host can compensate for it"* (`:513-515`). `managedDashboardApi.test.tsx:1022` pins `classify({status:401}) === 'unknown'`.

The host does the opposite:

- `v2Terminal` (`ManagedDashboardView.tsx:732-735`) returns true for `failure.status === 401`;
- `execute`'s catch (`:1091-1100`) classifies and, because `v2Terminal` is true, calls `fence(failure, false)` (`:1095`) — `wantsRecovery=false`;
- `fence` (`:995-1065`) adds the generation to `fenced.current` (`:997`), aborts in-flight reads (`:1004-1008`), stops the option operation (`:1010`), and sets `problem` (`:1011`);
- `blocked = !owned || blank || dataIncompatible || !!metadataError || !!currentProblem` (`:924`) withholds the filters (`:1742`), summary (`:1748`), updating notice (`:1751`) and layout (`:1757`); only `{state}` (`:1756`) remains;
- `failed = currentProblem?.failure ?? detailFailure ?? classify(...)` (`:1486-1487`), and `:1689` renders the access copy for `status === 401`. That branch carries **no action**; the Retry button exists only in the generic branch at `:1691-1705` (`retryFailedApply`, `:1538-1543`).

**Net effect:** one 401 on one scoped read removes the whole report, fences the generation, offers no retry, and is indistinguishable from a real denial until a remount/reload or a generation change.

### 2.4 Which reads can carry that 401

All three V2 reads go through `execute` → `requestManagedV2Query`, hence all three carry `skipAuthRefresh`:

- **option store** (`ManagedDashboardView.tsx:1111-1113`) — body built by `buildManagedV2OptionsRequest` (`managedDashboardApi.ts:322-324`), i.e. `chart_ids: []` plus the option pages (`buildManagedV2Request`, `:300-314`). It is keyed on the **draft** selection (`:905-911`), so *toggling the category control issues this read immediately, before Apply*;
- **market** and **structure** scopes (`:901-908`), derived from `applied` only.

This sharpens the audit's ordering claim. The 401 does not have to arrive on an applied chart read: **interacting with the category control is itself enough to dispatch a scoped read**, and a 401 on it reaches `:1689` through the same `currentProblem` path. The category is the *trigger*, not the *authority*.

Reads are also serialized per `{actorId, sessionRevision, dashboardId}` by `managedDashboardReadAdmission` (`model/managedDashboardReadAdmission.ts:49-66`, acquired at `managedDashboardApi.ts:405-407`), so in a market→structure pair the second read always runs at a *later* wall-clock instant than the first — the mechanism research 214 measured.

### 2.5 The asymmetry, stated exactly

| Path | `skipAuthRefresh` | On 401 |
|---|---|---|
| V2 scoped read (`requestManagedV2Query`) | **yes** (`:411`) | intercepted and re-thrown; fenced; access copy, no retry |
| V1 option page (`requestManagedQuery`, `:593-605`) | no, `{ signal, skipErrorToast: true }` | `refreshAccess` then one replay, or terminal logout |
| dashboard detail (`dashboardApi.ts:203` adds it only for `singleSend`) | no for the mount read | refresh + replay |
| writes (users, ingestion, package admin, logout) | yes | terminal by design — correct for a mutation |

The same session state yields "retry" on one surface and "no access" on the other.

---

## 3. Backend: no category-scoped authorization exists

Route: `src/mkobi/api/routes/dashboard_queries.py:28-72` (`POST /dashboards/{dashboard_id}/package-query`), actor from the `CurrentUser` dependency, `AppException` propagated untouched (`:70-72`).

| Status | Only source(s) in this revision | Category-scoped? |
|---|---|---|
| **401** | the auth dependency `src/mkobi/api/deps.py:534,549,567,579,588,608,644,652` (`INVALID_TOKEN`, `TOKEN_REVOKED`, `AUTHENTICATION_FAILED`) — mapped at `src/mkobi/utils/exceptions.py:44-46` | **No.** `dashboard_query_service.py` raises no auth code: its 25 `raise AppException` sites use only `SERVICE_UNAVAILABLE` ×2 (534, 545), `DASHBOARD_NOT_FOUND` ×1 (675), `GRAPH_NOT_FOUND` ×3 (770, 1003, 1026), `VALIDATION_ERROR` ×15, `INTERNAL_ERROR` ×3 (1254, 1961, 2389) and `DASHBOARD_PACKAGE_GENERATION_CONFLICT` ×1 (1094) |
| **403** | `dashboard_query_service.py:663-666` → `ManagedDashboardGuard.authorize(..., VIEW, required=True)` (`managed_dashboard_guard.py:153-200`): no actor (`:162-168`), missing/inactive/forced-password-change actor (`:176-180`), no `DashboardAccess` row ≥ VIEW (`:183-200`); mapped at `utils/exceptions.py:48` | **No.** All three refusals are per **dashboard**, never per category |
| **404** | `DASHBOARD_NOT_FOUND` (`:673-676`), `GRAPH_NOT_FOUND` (`:770,1003,1026`) | No |
| **409** | `DASHBOARD_PACKAGE_GENERATION_CONFLICT` (`dashboard_query_service.py:1093-1105`) and `DASHBOARD_PACKAGE_DATA_INCOMPATIBLE` (`managed_dashboard_guard.py:66-92`, raised at `:92` and called from `dashboard_query_service.py:683`) | No |
| **422** | `VALIDATION_ERROR`, all fixed details: activated package required (`:680`), unknown measure (`:708`), measure not bound to every chart (`:727`), legacy entity fields / package without `entity_scope` (`:830,835`), search unsupported for a control (`:852`), `entity_scope` unsupported for a chart (`:890`), no retained market rank source (`:908`), structure year range (`:942`), unknown chart reference (`:970`), runtime graph mapping/identity inconsistent (`:995,1040`), no duration family (`:1220`), profile chart without a segment field (`:1722`), unknown option control (`:2470`) | No — every one is a declaration or selection mismatch; none reads an ACL |
| **500** | `INTERNAL_ERROR` "Profile scatter requires a structure scope" (`:1254`), "… requires an entity scope" (`:1961`), "Market rank is missing a displayed entity" (`:2384-2391`) | Possibly cost-correlated, never authorization |
| **503** | query deadline (`:532-536`) and DB statement timeout (`:537-547`) → `SERVICE_UNAVAILABLE` | Possibly cost-correlated |

The only category-sensitive backend code is context shaping, not authorization:

- `_own_selections` (`:2716-2737`) excludes a control's own selected values from its own discovery page (category at `:2721-2722`);
- `_option_context` (`:2739-2764`) clears the category field so a category cannot hide its own alternatives (`:2752-2753`), then the client re-merges the selection for display.

Neither reads an ACL, and neither can produce 401/403. Their category-dependent effect is **cost** (a wide category enlarges vocabulary/rank scans), whose worst case is the 500/503 rows — and those render `MANAGED_QUERY_FAILED_MESSAGE`, not the access copy (`ManagedDashboardView.tsx:1691-1705`, message at `managedDashboardViewState.ts:44`; pinned for 422/500/503 by `ManagedDashboardView.test.tsx:923-940`).

**Therefore a category cannot be an authorization decision at this revision. A category-correlated access screen must originate at the authentication boundary (401), or — less likely — coincide with an ownership/session loss, or be a 500/503 that the reporter misread.**

---

## 4. The verdict before the comparison cases

Ranked by discriminating power, with what each still needs:

| Rank | Candidate | Evidence at this revision | Rendered copy |
|---|---|---|---|
| 1 | Scoped-read **401** (expired/omitted bearer on a `skipAuthRefresh` read) | §2; measured precedent 214 §7.4 | access copy, no retry, generation fenced |
| 2 | Scoped-read **403** (genuine denial) | `guard.authorize` §3 | access copy, no retry, generation fenced |
| 3 | Ownership/identity loss (`!owned`, `:1724`) | `dashboardApi.ts:282` + `DashboardView.tsx:46-52` | access copy only in the rerender window; normally `Failed to load dashboard…` |
| 4 | Category-cost **500/503** | `:2384-2391`, `:532-547` | **different** copy (`MANAGED_QUERY_FAILED_MESSAGE`) |
| 5 | Backend category authorization | none exists §3 | — (rejected) |

Ranks 1 and 2 are indistinguishable in the UI; only the HTTP status, the RFC 9457 code and reload behaviour separate them. That is precisely why the fix in §8 must branch on status rather than on the symptom.

---

## 5. Comparison cases

### 5.1 Research 214 §7.4 / claim 17 — the measured precedent

`.ai/research/214-theiss-dashboard-read-and-filter-baseline.md:343-344`:

> The managed POST sets `skipAuthRefresh: true` … At 18:47 the 15-minute access token expired **between** the market and structure request of one pair: market 200, structure **401**, and the UI replaced the dashboard with `You do not have access to this dashboard.` (sections 0, cards 0). A reload recovered it … So a mid-read token expiry is a **terminal, misleading access-denied state until reload**.

Claim 17 in the claim ledger (*"Expired token mid-pair renders 'You do not have access' until reload"*, status `[M]` = measured, `:480-500`) is the same observation, and the read baseline records the same 401 in its request table (`:158`). The report's recommendation 5 says *"do not treat an expired token as 'no access' on managed reads"* (`:418`). The token lifetime is `access_token_expire_minutes` default **15** (`src/mkobi/config.py:685-691`; 214 cites `config.py:397`, an older line for the same field).

This is the *measured* half of candidate 1: an expired token between two reads of one pair produced exactly the reported screen, recovered only by reload.

### 5.2 Task 289 — adjacent, not overlapping

`.ai/tasks/done/289-classify-dashboard-access-check-faults_DONE.yaml` classified **access-check** faults: `core/permissions.py` returning `False` on unexpected exceptions, and the delete route mapping `ValueError` to `PERMISSION_DENIED`. Its files are permissions/deps/routes/services — it never touched `classifyManagedQueryError` or the managed chart read, and no 401 branch exists in the classifier today (`managedDashboardApi.ts:517-549`). 289 therefore did **not** cover this boundary.

### 5.3 What the comparison yields

Both the prior *measured* incident and the current *reported* symptom are "one scoped read, one 401, whole report replaced, reload fixes it". Neither establishes that the category *causes* the 401; both are consistent with "the credential expired at the moment the category dispatched a read". §7 gives the observation that separates them.

---

## 6. Independent verification of the audit's premises

The signed audit `.ai/tmp/audit-trr02-batch.md` is authoritative context; every premise it supplies for 340 was re-read in code. **No premise is materially wrong.** Corrections and additions:

| # | Audit claim | Verified? | Correction / refinement |
|---|---|---|---|
| 1 | Four render sites at `:250, :1689, :1724, :1774` | ✅ | exact |
| 2 | `:1724/:1774` gated out by `DashboardView.tsx:42/46` because `useDashboard` returns `undefined` | ✅ | refinement: `:1724` *is* reachable via a stale-prop rerender; `ManagedDashboardView.test.tsx:3121-3134` pins it. It is a live-looking surface for revocation, not for a category action |
| 3 | `requestManagedV2Query` sets `skipAuthRefresh: true` at `:411` | ✅ | exact |
| 4 | `tokenStore.ts:288-293` omits an expired bearer | ✅ | path is `src/shared/auth/tokenStore.ts` |
| 5 | `classifyManagedQueryError` has no 401 branch and documents host compensation (`:513-515`) | ✅ | exact; `managedDashboardApi.test.tsx:1022` pins `unknown` |
| 6 | `v2Terminal` treats 401 as terminal; `:1689` renders denial; fence at `:1091-1097` | ✅ | fence call is `:1095` inside the catch `:1091-1100` |
| 7 | Option reads refresh (`:600-605`) | ✅ | via `useManagedOptionPage` → `requestManagedQuery` (`:916-932`) |
| 8 | Backend 401 only from auth; 403 only from `guard.authorize`; 500/503 render different copy | ✅ | `exceptions.py` is `src/mkobi/utils/exceptions.py` (401 map `:44-46`, 403 `:48`) |
| 9 | No test pins the 401 branch (`ManagedDashboardView.test.tsx` has no `401` literal) | ✅ | confirmed by grep |
| 10 | Ranked candidates and required capture list | ✅ | **addition:** the option-store read (`chart_ids: []`) is dispatched by the category draft edit itself and shares the identical boundary, so the failing POST may be an options read, not a chart read |

The audit's §4.1 caveat ("do not attribute to `!owned`/`!authority` unless the capture shows the view still holding a dashboard") is honoured in §1 and carried into the ranked table in §4.

---

## 7. Reproduction

### 7.1 Live recipe (requires the stack, a principal and the failing dashboard)

Preconditions to pin before the run: branch SHA `6116c757…`, SPA build id, dashboard id on the reported revision, package key `theiss`, published revision + reset epoch + definition revision + fingerprint, and the actor's `DashboardAccess` row.

1. Log in; open the Theiss dashboard; apply period `2026 (or the reported interval)`, audience, mode, metric and brands. Confirm one market + one structure `package-query` response with `200`.
2. Record the access token's `exp` and the response `Date` header of the last successful read (the 15-minute lifetime is `config.py:685-691`).
3. Select `СРЕДСТВА ОТ БОЛИ В МЫШЦАХ И СУСТАВАХ` in the category control. **Do not Apply first** — the draft edit is what dispatches the option-store read; then Apply to dispatch the pair if it does not fail yet.
4. Capture, for the **first** failing `POST /dashboards/{id}/package-query`:
   - request: `chart_ids` (`[]` = option store, `['annual']` = market, `['channels']` = structure), `audience`, `entity_scope`, `profile_year`, options pages;
   - **HTTP status** and the RFC 9457 `code` (`AUTHENTICATION_FAILED` / `TOKEN_REVOKED` / `INVALID_TOKEN` = 401; `PERMISSION_DENIED` = 403; `INTERNAL_ERROR` = 500; `SERVICE_UNAVAILABLE` = 503), `detail`, `instance`;
   - whether `Authorization` was present at all;
   - whether the **market** read of the same interaction returned `200` immediately before;
   - whether any `POST /auth/refresh` occurred within the same minute (another surface refreshing proves the credential path is alive).
5. Discriminators, in order of power:
   - **401 + no `Authorization` + `exp` already passed** → rank 1 confirmed;
   - **403 `PERMISSION_DENIED`** → rank 2; then record which of the three guard refusals applies (the `detail` string distinguishes them) and the actor's `DashboardAccess` row;
   - **500/503** → rank 4; verify the on-screen string is **not** the access copy — `Failed to load the managed dashboard data.` for a chart read (`ManagedDashboardView.tsx:1691-1705`), or `Could not load the filter options. Try again.` for an option read (`:1710-1718`, `managedDashboardViewState.ts:98-99`);
   - **reload restores the same category** → 401 (a 403 survives the reload unchanged);
   - **other dashboards and the rest of the app still work, but the detail request for this dashboard also fails** → not a single scoped read; identity/session loss has its own signatures (the route guard redirects once no token remains, `shared/components/ProtectedRoute.tsx:48-50`; otherwise the host shows `Failed to load dashboard…`, `DashboardView.tsx:46-52`).
6. Control run: repeat 1-4 with a category that works, same identity and scope, and record both pairs.

### 7.2 jsdom recipe (no stack) — with the existing harness

`ManagedDashboardView.test.tsx` already renders the real host, query client, state, MUI controls and chart conversion and mocks only the HTTP boundary. The nearest existing case is `:1728-1742` ("retains market only on a transient structure error (%i)") which covers **403 and 503**. The recipe is to copy that case with `status = 401`:

1. `makeV2Dashboard()` with `snapshot.filters[0].default = 'Adults 18+'` (or choose + Apply);
2. hold the `channels` (structure) response, let the market response resolve;
3. reject the held structure promise with `apiError(401, ErrorCode.AUTHENTICATION_FAILED)`;
4. assert the access copy appears, the accepted market chart is gone, the filter controls are gone, no Retry and no `managed-apply-error` are rendered, and no metadata `GET` is issued.

This recipe proves the **host** half (classification + fence + surface). It cannot prove the request half: the mocked `axiosInstance` means no interceptor runs, so the bearer omission and `skipAuthRefresh` are only observable as the recorded call config (`managedDashboardApi.test.tsx:230,962`) or on a live stack.

### 7.3 Scratch run (uncommitted) — result

I ran exactly that recipe as a throwaway test, kept out of git (`.ai/tmp/*` is ignored at `.gitignore:273`):

- files: `.ai/tmp/340-structure-401.scratch.test.tsx`, `.ai/tmp/vitest.scratch.config.ts` (a config outside the frontend tree that reuses `frontend/vite.config.ts`'s root, `src/test/setup.ts` and jsdom environment), plus a temporary `.ai/tmp/node_modules` junction to `frontend/node_modules` so the out-of-tree test resolves packages — the junction was removed after the run;
- command (absolute config path required; `npm --prefix` does not change the child cwd): `npm --prefix frontend exec -- vitest run --config "C:\py_dev\mkobi\.worktrees\glowing-wolf\.ai\tmp\vitest.scratch.config.ts" 340-structure-401`
- result: **2 passed / 2**, `Duration 5.51s`, vitest `v4.1.7`.

Observed, on this revision:

1. **`401` on the structure read with the market read already accepted** → `MANAGED_ACCESS_DENIED_MESSAGE` is rendered; `Annual volume` and `Channel mix` both disappear; the `Audience` combobox disappears; no `Retry` button, no `managed-apply-error` testid, and **not** `MANAGED_QUERY_FAILED_MESSAGE`; no metadata `GET` is issued. This is the reported symptom, reproduced from a single 401, and it confirms the branch at `:1689` plus the fence at `:1095` end to end at the view level.
2. **A plain re-render does not heal it** — after a `rerenderDashboard` with the same dashboard and authority, the access copy remains and **no new `POST` is issued**. Only a remount, a reload or a generation change clears the fenced generation, which matches 214's "recovered only by reload".

Both observations are new relative to the committed suite: no committed test exercises a 401 on this path (F-4 of the audit).

---

## 8. Verdict and the exact remediation target for task 341

**Verdict: `go-with-changes`.** The target is the managed scoped-read **authentication boundary** (rank 1) — a boundary-level defect that is independent of the category, the chart and the audience. The rejected alternative is a category-specific backend change: there is no category-scoped authorization to change (§3), so "fixing category X" would encode a false model of the system and could only mask the boundary fault.

The fix must be **status-correct even if the incident cannot be live-confirmed**:

- **401 = session/credential fault.** Recoverable. At most **one** refresh-and-retry; on failure, an explicit session-recovery surface with a retry that re-issues the exact failed scope(s).
- **403 = genuine denial.** Keep the access-denied copy, **no retry**, no refresh, no token disclosure. Nothing in 341 may weaken this.
- **500/503 and 409/422/404 keep their current surfaces.** No change.

Ordered remediation target (all in `frontend/src`; no backend change, no permission or token-handling change):

1. `managedDashboardApi.ts:517-549` — give 401 its own kind (e.g. `'unauthenticated'`) in the classifier and the `ManagedQueryFailureKind` union (`:448-455`), instead of falling through to `unknown`. Update the contract test at `managedDashboardApi.test.tsx:1022` and the doc at `:501-516`.
2. `ManagedDashboardView.tsx:732-735` — remove `failure.status === 401` (and the bare `status === 401` shape) from `v2Terminal`; keep `forbidden`, `not_found`, `data_incompatible`, the response-mismatch error and the 409 kinds terminal.
3. `ManagedDashboardView.tsx:1689` — split the surface: `failed?.kind === 'forbidden'` keeps `MANAGED_ACCESS_DENIED_MESSAGE` with **no retry**; the unauthenticated kind renders a distinct session-recovery message with a Retry that calls `retryFailedApply` (`:1538-1543`) — which already re-issues exactly the failed scopes.
4. `managedDashboardApi.ts:392-433` — allow readers to recover like writers cannot: either drop `skipAuthRefresh` for this read, or catch the 401 once and retry through the interceptor's refresh path. **Invariant to preserve:** `managedDashboardReadAdmission` forbids re-entering `requestManagedV2Query` inside an acquired lease (`model/managedDashboardReadAdmission.ts:35-42`; one `acquire` site at `:405`), so a retry must happen **outside** the lease, with the same `authSessionRevision`, and must not create a second `acquire` in the same protected block.
5. Fence correctness — a retried 401 must not double-fence: `fence` already no-ops on an already-fenced generation (`:996`), but the new retry path must not clear `problem` for a *different* generation, and must not let the retained charts of a fenced generation come back (`ManagedDashboardView.test.tsx:3121-3134`, `:3095-3119`).
6. **Scope note:** the option-store read (`:1111-1113`, `chart_ids: []`) is the read a category toggle actually dispatches (§2.4). The fix must cover it — it is the same boundary and the same `execute` path, so items 1-4 apply unchanged, but the 341 test must include a *wrong-category-draft* interaction, not only an applied pair.

Out of scope for 341 (unchanged from the task card): chart source coverage, general session redesign, permissions, token/logging exposure.

### 8.1 Live evidence still needed to fully confirm

1. The HTTP status and RFC 9457 `code` of the first failing scoped `POST` for that category (401 vs 403 vs 500/503). Without it, 341's fix is *safe* (it branches on status) but the incident's rank-1 attribution stays unconfirmed.
2. Whether `Authorization` was present on that request, and the `Date`/`exp` relation.
3. Whether the market read returned 200 in the same pair (proves a mid-pair expiry, as in 214).
4. Whether any `POST /auth/refresh` ran in the same minute for another surface.
5. The actor's `DashboardAccess` row and the dashboard's permission at capture time (rules rank 2 in or out).
6. Whether a reload restores the same category (401) or not (403).
7. The pinned dashboard/package/publication revisions, so the report's inputs are reproducible; today they are not in this worktree (§0).

---

## 9. Commands run (recorded)

```
git rev-parse HEAD; git status --porcelain; git branch --show-current          # 6116c75…, clean
.\Makefile.ps1 fe-test-fast ManagedDashboardView.test.tsx managedDashboardApi.test.tsx managedDashboardFence.test.tsx
    -> Test Files 4 passed (4) | Tests 169 passed (169) | Duration 117.00s | vitest 4.1.7
       (4 files: the three named suites + UnmanagedDashboardView.test.tsx, which the
        substring filter "ManagedDashboardView.test.tsx" also matches — harmless, it passed)
npm --prefix frontend exec -- vitest list   # confirmed the 4-file match set
cmd /c mklink /J .ai\tmp\node_modules frontend\node_modules        # temporary, removed after the run
npm --prefix frontend exec -- vitest run --config "C:\py_dev\mkobi\.worktrees\glowing-wolf\.ai\tmp\vitest.scratch.config.ts" 340-structure-401
    -> Test Files 1 passed (1) | Tests 2 passed (2) | Duration 5.51s   (uncommitted scratch, §7.3)
grep: MANAGED_ACCESS_DENIED_MESSAGE, MANAGED_QUERY_FAILED_MESSAGE, skipAuthRefresh, 401,
      AUTHENTICATION_FAILED|INVALID_TOKEN|TOKEN_REVOKED, PERMISSION_DENIED, authorize(
read: ManagedDashboardView.tsx 238-277, 700-839, 890-1119, 1440-1579, 1648-1777
read: managedDashboardApi.ts 290-349, 386-515, 516-635, 900-944
read: DashboardView.tsx 1-61; dashboardApi.ts 255-304; tokenStore.ts 255-308; axiosInstance.ts 1-140
read: managedDashboardReadAdmission.ts 1-84
read: dashboard_queries.py 1-72; dashboard_query_service.py 525-584, 650-704, 2378-2417, 2700-2778;
      managed_dashboard_guard.py 130-209; utils/exceptions.py 1-45; config.py 680-699
read: ManagedDashboardView.test.tsx 1-378, 890-1019, 1060-1179, 1700-1769, 3090-3144
read: managedDashboardApi.test.tsx (401/unknown/skipAuthRefresh pins); research 214 §7.4/claim 17/§418;
      tasks/done/289-…yaml; .ai/tmp/audit-trr02-batch.md; plans/93 THF-01; roadmap TRR-02
```

**Not run, deliberately:** the mkobi dev/test Docker stack (held by another session), `test-all`/`check` (no production or test code changed), browser automation (no stack, no principal).

**Changed paths in this task:** this report only, plus the byte-identical task rename (see the commit). No file under `src/`, `frontend/src/` or `tests/` was modified; the scratch test/config live under the git-ignored `.ai/tmp/`.

---

**Signed:** Implementor (research task 340), milestone TRR-02 — 2026-12-10
**Verdict:** `go-with-changes` → target the managed scoped-read authentication boundary; 401 must become recoverable (at most one refresh-and-retry), 403 must stay a hard denial with no retry.
**Report:** `.ai/research/340-theiss-category-access-failure.md`
