---
phase: "13"
phase_name: "client-tier"
id_prefix: "FE"
mode: "problems-only"
report_status: "validated"
executor: "validator"
severity_taxonomy: ".kilo/commands/audit/phases/13-audit-client-tier.md#severity-taxonomy"
code_ref: "d7ff8516"
---

# Audit Findings — Validation Report

## Summary

Eleven audited findings (`FE-001`–`FE-011`) were re-derived from this tree (`d7ff8516`). Ten are
confirmed: six in place and four with a recorded correction to supporting detail, never to the
defect. One, `FE-005`, is re-graded from MEDIUM to HIGH against phase 13's own rubric, whose HIGH band
explicitly names "a value the server replaced still on screen after the mutation that changed it".
None is rejected, merged, re-typed, recorded as not substantiated, or left unsettled. All 43 anchors
resolve; one (`FE-006`) names a function whose `catch` lives in the adjacent registered loader.

Seven defects in the audit's own output are recorded as `VAL-FE-001`–`VAL-FE-007`, all LOW: an
inherited front-matter path that does not resolve, a collision check whose stated scope is untracked,
one composite evidence fence, one fix that leaves the owner unselected, one rollout pointer to a test
that does not exist, a Scope paragraph that omits the documentation and backend files the findings
cite, and a disambiguator gate that two findings cannot satisfy.

This pass wrote no source, test, documentation, `.kilo`/`.agents`/`.codex` or raw-findings file.

## Scope

**Examined:** all 43 anchors and 11 disambiguators of `FE-001`–`FE-011`; `shared/api/errorSurfaces.ts`
(`registerFeatureErrorMessages`, `getFeatureErrorMessage`), `shared/api/errorMessages.ts`,
`shared/api/axiosInstance.ts`, `shared/api/errorHandler.ts`, `shared/api/axiosRequestConfig.ts`;
`shared/config/env.ts`; `shared/auth/{identity,tokenStore,actions}.ts`;
`shared/components/ProtectedRoute.tsx`; `app/{providers,routes}.tsx`; the five feature error maps;
`features/auth/{ui/LoginForm,ui/RegisterForm,api/authApi,model/useAuth}`;
`features/dashboards/{api/dashboardApi,ui/DashboardList,ui/UnmanagedDashboardView,api/managedDashboardApi}`;
`features/dashboards/ui/managed/*` and `features/upload/index.ts`; `features/admin/ui/{DashboardManagement,
UserManagement,RegistrationRequests,LogViewer}` and `features/admin/api/adminApi.ts`;
`features/users/ui/{ChangePasswordPage,UserProfile}`, `features/users/api/userApi.ts`;
`shared/types/{formSchemas,api.types,ingestionBatch.types,managedDashboard.types}.ts`;
`shared/api/generated/{api,constraints}.ts`; `shared/__tests__/layering.test.ts`;
`frontend/scripts/generate-api-types.mjs`; `frontend/package.json`; `docs/07-frontend/{auth-flow,
frontend-security,architecture}.md`; `src/mkobi/config.py::EmailSettings`;
`src/mkobi/services/auth_service.py` (`register_request`, `approve_registration_request`);
`src/mkobi/api/routes/{auth,admin}.py`; the phase-13 severity taxonomy; the shared findings template;
the fifteen raw sibling reports, the twelve validated reports already written, and `docs/SPEC.md`.

**Tools:** static reading with `read`/`grep`; `git grep`, `git ls-files`, `git rev-parse`, PowerShell
`Select-String`/`Get-Content`; two `node` probes (an axios adapter rejecting with an RFC 9457 body, and
the blocked-domain predicate); a sentence scan over the existing `frontend/dist/assets/*.js`; and
`npm --prefix frontend run check`. No file was built, linted or tested by this pass; no browser, Docker
stack, pytest or vitest run was performed.

**Not verified:** no browser, devtools or assistive-technology session was run, so `FE-008`'s keyboard
behaviour remains reasoned from the composed `DataGrid`, not observed; no live server response was
exercised, so every finding is re-derived from code, the installed `axios`, or the already-built bundle;
`npm run lint`, `npm run build` and both test suites were not re-executed (the input's pasted outputs were
compared with the tree, and the bundle it produced at 02:39 was inspected rather than rebuilt); the
deployed credential-storage decision (phase 15), the inbound status/retry contract (phase 07), the
server-side `/admin` gate (phase 12) and the fixed-value homes (phase 08) are their owners' questions and
were not audited here. At pass start `git status` showed two modified documentation files
(`docs/06-backend/configuration.md`, `docs/99-reference/configuration-reference.md`) and the untracked
`.ai/audit/` tree; neither was touched by this pass.

## Findings

| ID | Audited band | Disposition | Final band | Anchor resolved |
|---|---|---|---|---|
| FE-001 | MEDIUM | confirmed | MEDIUM | yes (5/5) |
| FE-002 | MEDIUM | confirmed (cause overstatement corrected) | MEDIUM | yes (3/3) |
| FE-003 | MEDIUM | confirmed | MEDIUM | yes (4/4) |
| FE-004 | MEDIUM | confirmed (fix direction left open; `VAL-FE-004`) | MEDIUM | yes (6/6) |
| FE-005 | MEDIUM | **re-graded** (repro conditional corrected) | **HIGH** | yes (4/4) |
| FE-006 | MEDIUM | confirmed (evidence location corrected; `VAL-FE-003`) | MEDIUM | yes (3/3) |
| FE-007 | MEDIUM | confirmed (two supporting examples corrected) | MEDIUM | yes (4/4) |
| FE-009 | MEDIUM | confirmed | MEDIUM | yes (4/4) |
| FE-010 | MEDIUM | confirmed | MEDIUM | yes (4/4) |
| FE-008 | LOW | confirmed (scope nuance and rollout pointer corrected; `VAL-FE-005`) | LOW | yes (2/2) |
| FE-011 | LOW | confirmed | LOW | yes (4/4) |

The index order is the input's severity order, with numeric order inside a band. Every identifier is
preserved; none is renumbered.

### FE-001 - [MEDIUM] - CONFIRMED

**Anchor:** `frontend/src/features/dashboards/model/errorMessages.ts::dashboardErrorMessages`,
`frontend/src/features/auth/model/errorMessages.ts::authErrorMessages`,
`frontend/src/features/users/model/errorMessages.ts::userErrorMessages`,
`frontend/src/shared/api/errorSurfaces.ts::getFeatureErrorMessage`,
`frontend/src/shared/api/axiosInstance.ts::axiosInstance` — all five resolve. **Disambiguator:**
`registerFeatureErrorMessages` occurs in the same module but not inside the primary symbol (recorded as
`VAL-FE-007`). **Checked:** the input's `ran`, reproduced here against the existing bundle.

**Re-derived:** each feature module registers its map as a module side effect at its last line
(`auth` 18, `dashboards` 17, `users` 14, `admin` 16, `upload` 39). `getFeatureErrorMessage` reads only
the `featureErrorMessages` map populated by those calls, and `axiosInstance` uses it before the shared
fallback (`axiosInstance.ts:130`). A production import of a feature map exists only for `admin`
(`DashboardManagement.tsx:34`) and `upload` (`UploadModal.tsx:21`); the other three are imported only by
their own tests. My scan of the already-built `frontend/dist/assets/*.js` reproduces the input's result
exactly:

```text
$ Select-String -Path frontend/dist/assets/*.js -SimpleMatch -Pattern <one sentence per map>
users      -> (absent)
auth       -> (absent)
dashboards -> (absent)
upload     -> UploadModal-Blxg0dua.js
admin      -> AdminPanel-D1aL8V-2.js
```

**Cause tested separately:** "registration is an import-time side effect with no production import
edge" holds. The per-feature tests import their own module, so the suite is green while the shipped
graph lacks three maps — the vacuous-control shape the input names. The inference that
`getFeatureErrorMessage(ErrorCode.DASHBOARD_NOT_FOUND)` is `undefined` and the shared
`'Dashboard not found'` is shown follows mechanically; it was not executed inside the bundle.

**Band:** MEDIUM retained. Phase 13's MEDIUM band covers a declared contract whose behaviour diverges
with no data or privilege effect; not HIGH (no decision is contradicted), not LOW (three of five
declarations do not reach users).

**Type:** BEST-PRACTICE.

**Disposition:** confirmed; actionable. The fix names existing symbols and two viable edges (feature
entry import or explicit registration in `app/providers.tsx`); importing the map where the feature is
already lazily loaded is the no-growth option. No shipped test pins the absence.

### FE-002 - [MEDIUM] - CONFIRMED (one supporting overstatement corrected)

**Anchor:** `frontend/src/features/auth/ui/LoginForm.tsx::LoginForm.onSubmit`,
`frontend/src/shared/api/axiosInstance.ts::axiosInstance`,
`frontend/src/features/auth/model/errorMessages.ts::authErrorMessages` — all three resolve.
**Disambiguator:** `err instanceof Error` occurs inside `onSubmit` (line 45). **Checked:** the input's
`ran`, reproduced here with the installed `axios`.

**Re-derived:** `LoginForm.onSubmit`'s only failure branch is
`const message = err instanceof Error ? err.message : 'Login failed'` and `setError(message)`
(lines 45-46, rendered in the `Alert` at 65-69). `authApi.login` sends `/auth/login` with
`skipErrorToast: true` (`authApi.ts:119,129`) and the interceptor separately excludes the exact login
POST (`axiosInstance.ts:128`), so the form is the only surface. My probe with the workspace `axios`
reproduced the transport sentence and the available body:

```text
$ node --input-type=module -e "...adapter rejects 401 with body {detail:'Invalid credentials', code:'AUTHENTICATION_FAILED'}..."
isError: true
message: Request failed with status code 401
detail: Invalid credentials
code: AUTHENTICATION_FAILED
```

**Correction to the asserted cause:** the finding says the auth surface "does not use the shared
extraction chain (`extractApiError`) that every other feature uses". The register form does **not** use
`extractApiError` either; it reads `error.response?.data?.detail` by hand (`RegisterForm.tsx:30-32`).
"Every other feature" is therefore false, while the defect it supports is not: the login form reads
neither the body nor the vocabulary. The fix's target remains correct, and the register form is a
workable pattern for reading the structured body (with `extractApiError` the cleaner one).

**Band:** MEDIUM retained — the primary authentication surface shows a wrong sentence on every failed
sign-in, but no data, privilege or session decision is wrong and a failure is still visible; not HIGH,
not LOW.

**Type:** BEST-PRACTICE.

**Disposition:** confirmed; actionable. The input's ordering (`FE-001` before `FE-002`) is correct only
for the feature sentence: showing `extractApiError(err).message` (the served `detail`) works without
`FE-001`, while the authored auth wording requires the map to be loaded.

### FE-003 - [MEDIUM] - CONFIRMED

**Anchor:** `frontend/src/features/dashboards/ui/managed/ManagedDashboardActions.tsx::ManagedDashboardActions`,
`frontend/src/features/dashboards/ui/managed/useManagedBatchLane.ts::useManagedBatchLane`,
`frontend/src/features/upload/ui/ManagedBatchUploadModal.tsx::ManagedBatchUploadModal`,
`frontend/src/features/upload/index.ts::"Public surface of the upload feature"` — all four resolve.
**Disambiguator:** `ManagedBatchUploadModal` occurs inside the primary component's module and is used
by it. **Checked:** static.

**Re-derived:** production dashboards files import four upload internals, and upload imports one
dashboards type back:

```text
frontend/src/features/dashboards/ui/managed/ManagedDashboardActions.tsx:35,36,37
frontend/src/features/dashboards/ui/managed/managedDashboardViewState.ts:30,31
frontend/src/features/dashboards/ui/managed/managedDataActionsState.ts:19
frontend/src/features/dashboards/ui/managed/useManagedBatchLane.ts:30,36,40
frontend/src/features/upload/ui/ManagedBatchUploadModal.tsx:52  (reverse type edge)
$ git grep -nE "from ['\"][^'\"]*upload['\"]" -- frontend/src  -> (no barrel import)
```

**Specification-corpus answer (block 4 of phase 99):** `docs/07-frontend/architecture.md:289` says the
controller "is exported from `features/upload/index.ts`, so the dialog and a programmatic caller use
the same commands", and `docs/99-reference/api-capability-inventory.md:365` names the same barrel. The
surface is expected by the corpus and by the module's own contract; this is a missing integration, not
dead code. The only layering guard (`shared/__tests__/layering.test.ts:57-72`) walks `shared/` alone,
so a sibling edge is never refused.

**Band:** MEDIUM retained — the declared surface and the installed edges diverge with no immediate user
effect; not HIGH (the bundle builds and behaves), not LOW (the published surface has no consumer and the
dependency arrow runs both ways).

**Type:** SPEC-DEVIATION (the documented layering and the barrel's own contract are not implemented).

**Disposition:** confirmed; actionable. Route the dashboards imports through the barrel and delete the
internal ones. One clause of the fix needs care: re-exporting `DataActionReason` **from** the upload
barrel would make upload import dashboards for its own public surface and deepen the cycle; the stated
alternative, moving it to `shared/types`, is the coherent direction. Adding a sibling-boundary scan to
`layering.test.ts` is executable with the existing scanner.

### FE-004 - [MEDIUM] - CONFIRMED

**Anchor:** `frontend/src/features/users/ui/ChangePasswordPage.tsx::ChangePasswordPage.onFormSubmit`,
`frontend/src/features/admin/ui/DashboardManagement.tsx::DashboardManagement.createMutation`,
`frontend/src/features/admin/ui/UserManagement.tsx::UserManagement.roleMutation`,
`frontend/src/features/admin/ui/RegistrationRequests.tsx::RegistrationRequests.approveMutation`,
`frontend/src/features/admin/ui/LogViewer.tsx::LogViewer`,
`frontend/src/shared/api/axiosInstance.ts::axiosInstance` — all six resolve. **Disambiguator:**
`SIGN_IN_AGAIN_MESSAGE` is used inside `onFormSubmit` (line 46). **Checked:** static.

**Re-derived:** `axiosInstance` toasts every failure that carries a status, except `429`, an opted-out
request and the exact login POST (line 128). No admin API call opts out (`git grep skipErrorToast` over
`features/admin` returns nothing), and every admin mutation adds its own sentence:
`DashboardManagement.tsx:127,147,161`, `UserManagement.tsx:108`,
`RegistrationRequests.tsx:104`. The query surfaces add the same duplicate in another shape:
`DashboardList` and `LogViewer` call `getMyDashboards`/`getLogs` without `skipErrorToast` and render an
inline `Alert` (`DashboardList.tsx:22-27`, `LogViewer.tsx:127-131`). `ChangePasswordPage` fires two
success toasts for one success (45-46) and renders an inline error plus a toast for one failure
(51-52); its request does opt out (`userApi.ts:13`).

One precision: "any non-429 failure" is true only for a failure that carries an HTTP status; a
transport failure with no response never reaches the toast. The filed cases (a refused admin write,
a failed query refetch) all carry a status, so the defect stands.

**Band:** MEDIUM retained — one occurrence is announced twice or three times across the default admin
mutation path and several query surfaces; no state, data or privilege is wrong. Not HIGH (no decision
is contradicted); not LOW (it is the default outcome, not one weak element).

**Type:** BEST-PRACTICE.

**Disposition:** confirmed; substantiated but not executable as written until an owner is chosen — the
fix offers "either set `skipErrorToast` ... or delete the mutation toast" and "opt out and render
inline, or drop the inline duplicate" (recorded as `VAL-FE-004`). Either direction removes the duplicate;
the choice sets the error-surface policy and should be made once, not per surface.

### FE-005 - [MEDIUM -> HIGH] - CONFIRMED AND RE-GRADED

**Anchor:** `frontend/src/features/admin/ui/DashboardManagement.tsx::DashboardManagement.updateMutation`,
`frontend/src/features/admin/ui/RegistrationRequests.tsx::RegistrationRequests.approveMutation`,
`frontend/src/features/dashboards/api/dashboardApi.ts::useMyDashboards`,
`frontend/src/features/admin/ui/UserManagement.tsx::UserManagement` — all four resolve.
**Disambiguator:** `ADMIN_DASHBOARDS_QUERY_KEY` occurs inside `updateMutation` (line 135). **Checked:**
static.

**Re-derived:** the admin create and delete handlers invalidate both `['admin','dashboards']` and
`['dashboards','my']` (115-117, 154-155); the update handler invalidates only the admin list (135).
`approveRequest` invalidates only `['admin','registration-requests']` (96); `UserManagement` reads
`['admin','users']` (95). The backend approval creates a user, sets its first-login flag and commits
(`auth_service.py:596-615`), so that list genuinely changes. `useMyDashboards` uses the literal
`['dashboards','my']` (201) with the global `staleTime: 5 * 60 * 1000` (`providers.tsx:14`), so a
fresh cache entry is not refetched on mount. `useInvalidateDashboard` already exposes the missing
detail-key invalidation (`dashboardApi.ts:255-259`).

**Repro correction:** the edit case is reachable as written. The approval case is conditional: if
`['admin','users']` was never loaded, mounting User Management fetches it and shows the new account;
the stale list is observed only when the tab was opened earlier in the same window. The finding's
step 4 should state that precondition. The defect (no invalidation) is unaffected.

**Band:** re-graded MEDIUM -> HIGH. Phase 13's rubric places "a value the server replaced still on
screen after the mutation that changed it" in HIGH (`.kilo/commands/audit/phases/13-audit-client-tier.md`,
Severity Taxonomy, HIGH clause 1). After the edit, the server and the admin cache hold the new name while
`['dashboards','my']` still serves the old one until the five-minute window elapses; that is exactly the
clause. The input's counter-reason — "a stale label/membership, not wrong data or lost access" — is not
a carve-out the rubric states: the HIGH example is a replaced value, and a name is a value. Not CRITICAL:
the server remains authoritative, no privilege is granted or denied, and nothing is decided client-side.
The re-grade is recorded, not applied to the raw report.

**Type:** BEST-PRACTICE.

**Disposition:** confirmed at HIGH; actionable. Add `MY_DASHBOARDS_QUERY_KEY` and the detail key to
`updateMutation.onSuccess`, and `['admin','users']` to `approveMutation.onSuccess`. The rollout note is
accurate: the shipped invalidation assertions use `toContainEqual`, so an extra key does not fail them
(`DashboardManagement.test.tsx:341-342, 367-368`).

### FE-006 - [MEDIUM] - CONFIRMED (evidence location corrected)

**Anchor:** `frontend/src/features/auth/model/useAuth.ts::loadIdentity`,
`frontend/src/shared/auth/identity.ts::useAuthIdentity`,
`frontend/src/shared/components/ProtectedRoute.tsx::ProtectedRoute` — all three resolve.
**Disambiguator:** `removeToken` is not inside `loadIdentity`; it is called by the registered loader and
by two hooks (recorded as `VAL-FE-003`). **Checked:** static.

**Re-derived:** the token-clearing branch is the callback passed to `registerIdentityLoader`
(`useAuth.ts:52-61`), not a `catch` inside `loadIdentity` (33-48, no `try`). The callback's condition is
`!signal.aborted && isAuthenticatedSessionCurrent(revision) && !(error instanceof
AuthSessionSupersededError)`; every other failure — a 500 on `GET /auth/me`, a 502/503, a dropped
connection — calls `removeToken()` and rethrows. The global query retry is one attempt
(`providers.tsx:13`), and `ProtectedRoute` redirects when `useAuthToken()` is empty
(`ProtectedRoute.tsx:23-25`). The input's evidence fence is a composite of the loader body and the
callback, so the mechanism is right and the enclosing symbol is one level out.

**Nuance, not a refutation:** the first failure removes the token, so the retry starts with no token and
attempts a silent refresh before reading the profile again. A failure that clears within that retry can
therefore restore the session; the filed case (a fault that outlasts the retry) leaves the user signed
out. The httpOnly refresh cookie survives, so one manual reload restores it and no server state changed.

**Band:** MEDIUM retained — a server-valid session is discarded locally on a transient fault. Phase 13's
HIGH clauses do not name this direction (nothing the server decided against is shown; no class is
silent), and the recovery keeps it out of a higher band; not LOW, because the user is ejected from a
working session.

**Type:** BEST-PRACTICE.

**Disposition:** confirmed; actionable. Clear the credential only on an authentication verdict (the
interceptor's 401 path or an extracted `AUTHENTICATION_FAILED`/`TOKEN_REVOKED`/`INVALID_TOKEN`) and
rethrow the rest. The rollout note is accurate: a genuinely invalid credential must still be cleared by
the 401 path; `ChangePasswordPage.test.tsx:81` pins the failed-change path and `authApi.test.ts` covers
the 401 refresh case.

### FE-007 - [MEDIUM] - CONFIRMED (two supporting examples corrected)

**Anchor:** `frontend/src/shared/types/api.types.ts::UserProfile`,
`::ProcessingStatusResponse`, `::UploadResponse`,
`frontend/src/shared/api/generated/api.ts::components` — all four resolve. **Disambiguator:**
`force_password_change` occurs inside `UserProfile` (line 54). **Checked:** static, plus the contract
check re-run.

**Re-derived:** the generated `UserRead` (`generated/api.ts:3886-3917`) declares required `is_active`
and optional `updated_at`; the hand-declared `UserProfile` (`api.types.ts:48-55`) declares neither.
The generated `UploadResponse.status` is `components["schemas"]["ProcessingStatus"]`; the hand-declared
one is `string` (`api.types.ts:95-102`). Nothing relates the two declarations, and
`npm --prefix frontend run check` — re-run here — proves only that the generated files match
`openapi.json`:

```text
Generated API contract is current: .../frontend/src/shared/api/generated/api.ts
Generated API contract is current: .../frontend/src/shared/api/generated/constraints.ts
```

**Corrections to supporting examples:** (1) `managedDashboard.types.ts` does **not** derive fields from
`components['schemas'][...]`; it re-exports numeric bound *values* from `generated/constraints.ts`.
The derived schema types live in `ingestionBatch.types.ts:32` and `managedDashboardApi.ts:96-107`.
(2) "No test in `frontend/src/**/__tests__` compares the hand-written set to the generated one" is false
for that managed pair: `managedDashboardContractProjection.test.ts:129-130` asserts the hand-written
request and response are assignable to the wire projections. The unguarded set is specifically the
`api.types.ts` mirrors, which the finding's primary anchors name; the title's "never" should be read
that way.

**Band:** MEDIUM retained — phase 13's taxonomy names "a response shape declared by hand that the server
may not serve" as MEDIUM. There is no current break, so not HIGH.

**Type:** BEST-PRACTICE.

**Disposition:** confirmed; actionable, and the executable pattern already exists: extend the
`managedDashboardContractProjection` approach to the `api.types.ts` mirrors, or derive them from
`components['schemas']`. Deriving will surface the two known drifts (`is_active`, `updated_at`) at
compile time, so it must land with whatever UI consumes or ignores them — the input states this.

### FE-009 - [MEDIUM] - CONFIRMED

**Anchor:** `frontend/src/shared/types/formSchemas.ts::registerSchema`, `::BLOCKED_DOMAINS`,
`src/mkobi/config.py::EmailSettings`,
`src/mkobi/services/auth_service.py::AuthService.register_request` — all four resolve.
**Disambiguator:** `BLOCKED_DOMAINS` is used inside `registerSchema`'s refine (line 123). **Checked:**
the input's `ran`, reproduced here.

**Re-derived:** the client compares the raw domain segment against a two-literal list with
`Array.includes` (`formSchemas.ts:8,121-124`). The server lowercases the domain and compares against
`EmailSettings.blocked_domains`, a deployment setting whose default is the same two literals
(`config.py:1454-1461`; `auth_service.py:331,353`). The route maps the service's `ValueError` to
`ErrorCode.VALIDATION_ERROR` with the constant detail `"Invalid registration request"`
(`api/routes/auth.py:814-822`). My probe reproduces the divergence:

```text
$ node -e "...BLOCKED.includes(email.split('@')[1])..."
client accepts: true (domain=TempMail.com)
server lowercases to: tempmail.com -> blocked: true
```

**Band:** MEDIUM retained — phase 13's taxonomy names "an input rule the two sides do not share" as
MEDIUM; the server remains authoritative and no data is lost, so not HIGH.

**Type:** BEST-PRACTICE.

**Disposition:** confirmed; actionable with one ordering note. Making the predicate case-insensitive is
a one-line change and is executable now. Sourcing the list "from a published contract value" is blocked
by the setting's own visibility: `blocked_domains` is declared `SettingVisibility.INTERNAL` with
`services/auth_service.py` as its only consumer (`config.py:1456-1460`), so publishing it is a
configuration-policy decision (phases 02/08), not a client change. Dropping the client duplicate and
letting the server's typed refusal carry the decision is the coherent direction; the one-home question
stays phase 08's, as the input states.

### FE-010 - [MEDIUM] - CONFIRMED

**Anchor:** `frontend/src/features/dashboards/ui/DashboardList.tsx::DashboardList`,
`frontend/src/features/admin/ui/LogViewer.tsx::LogViewer`,
`frontend/src/features/users/ui/UserProfile.tsx::UserProfile`,
`frontend/src/features/dashboards/ui/UnmanagedDashboardView.tsx::UnmanagedDashboardView` — all four
resolve. **Disambiguator:** `if (error)` occurs inside `DashboardList` (line 22). **Checked:** static.

**Re-derived:** `DashboardList` returns the bare `Alert` before any data branch (22-28); `UserProfile`
does the same (65-71); the profile query retains its previous `data` on a failed refetch, so the last
profile is dropped from the view. `LogViewer` renders `isError && <Alert>Failed to load logs:
{error.message}</Alert>` (127-131) above `rows` built from the retained `logs` (64-71), with no
staleness marker. `UnmanagedDashboardView` is the counter-pattern: it computes `isStale` from
`dataError`, retained `aggregatedData` and `dataUpdatedAt` (206-214), suppresses the failure alert for
that state (269) and shows `STALE_DATA_MESSAGE` (275-279).

**Band:** MEDIUM retained. The HIGH clause "an error rendered beside a result the server has withdrawn"
does not apply: a failed refetch withdraws nothing — the result is the last accepted one and its
freshness is unknown — and the input itself treats the dashboard view's retain-and-mark rule as the
correct pattern. There is no data corruption, so not HIGH; the inconsistency is user-visible on three
surfaces, so not LOW.

**Type:** BEST-PRACTICE.

**Disposition:** confirmed; actionable. Extracting the dashboard view's retained-data rule into a shared
query-state hook/component and applying it to the three surfaces is executable; `aggregated-stale-data.
test.tsx` is the pattern to copy, and the input names it.

### FE-008 - [LOW] - CONFIRMED (scope nuance and rollout pointer corrected)

**Anchor:** `frontend/src/features/dashboards/ui/DashboardList.tsx::DashboardList`,
`frontend/src/app/routes.tsx::AppRoutes` — both resolve. **Disambiguator:** `onRowClick` occurs inside
`DashboardList` (94). **Checked:** static; the keyboard behaviour is reasoned, as the input states.

**Re-derived:** the list's only navigation affordance is `onRowClick` calling
`navigate('/dashboard/' + row.id)` (94-96); the name column is a plain `GridColDef` with no
`renderCell`, so it renders text, not a link or button; `/dashboard/:id` is a declared route
(`routes.tsx:91-99`). A pointerless user can reach the detail only by typing the address.

**Scope nuance:** "the only path into a dashboard" holds for the list surface, not for the whole
application: after an admin package creation, `handleCreated` navigates to `/dashboard/{id}`
(`DashboardManagement.tsx:226-228`). That is an admin-only creation-time path, not a list affordance,
so the user-facing claim stands.

**Rollout correction:** the input says "`DashboardView.test.tsx`/`DashboardList` interaction tests that
click the row must remain green". No test renders `DashboardList` (a `DashboardList` search over
`*.test.tsx` returns nothing), and `DashboardView.test.tsx` exercises detail data, not a row click
(recorded as `VAL-FE-005`). The fix has no row-click guard to keep green; the new keyboard test is the
guard.

**Band:** LOW retained — phase 13's LOW band covers "a surface that composes or overrides semantics more
weakly than the platform beneath it"; nothing is exposed or lost and the content is reachable by a typed
location.

**Type:** BEST-PRACTICE.

**Disposition:** confirmed; actionable. Rendering the name cell as a router `Link` (or `ButtonBase`)
inside the row, keeping `onRowClick` as a convenience, names existing symbols and does not disturb the
grid's data flow.

### FE-011 - [LOW] - CONFIRMED

**Anchor:** `docs/07-frontend/auth-flow.md::"password min 6 characters"`,
`::"window.location.href"`, `::"interceptor shows a toast"`,
`docs/07-frontend/frontend-security.md::"window.location.href"` — all four tokens resolve.
**Disambiguator:** `loginSchema` occurs on the same document line (94) but not inside the quoted token
(recorded as `VAL-FE-007`). **Checked:** static.

**Re-derived — all three statements are false in this tree:**

```text
docs/07-frontend/auth-flow.md:94   password min 6 characters
frontend/src/shared/types/formSchemas.ts:114   password: z.string().min(1, ...)
docs/07-frontend/auth-flow.md:267  redirects via `window.location.href`
frontend/src/features/auth/model/useAuth.ts:84  void navigate('/profile/change-password?force=true')
docs/07-frontend/auth-flow.md:98   The interceptor shows a toast
frontend/src/shared/api/axiosInstance.ts:128  ... && !isExactPost(config, '/auth/login')
```

`frontend-security.md:192-194` repeats the `window.location.href` claim and explains why it is used;
the code uses React Router's `navigate`, which preserves the in-memory credential the document's own
reasoning is trying to protect.

**Which side moves (block 4 of phase 99):** the code is load-bearing and the choices are defensible
(a shorter login minimum, a client-side navigation, a login surface that owns its own failure); the
documentation is the artefact that is wrong. Documentation moves.

**Band:** LOW retained — no runtime behaviour is wrong because of the text; verification instructions
and future agents are.

**Type:** DOC-UPDATE.

**Disposition:** confirmed; actionable as a documentation-only change. The input's proposed replacement
wording is executable; no test is required, and a docs-consistency check asserting the three quotes
against `loginSchema`/`useAuth`/`axiosInstance` is optional.

## Distribution

| Severity | Audited | Confirmed in place | Confirmed with adjustment | Re-graded | Merged | Rejected | Not substantiated | Unsettled |
|---|---|---|---|---|---|---|---|---|
| CRITICAL | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| HIGH | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| MEDIUM | 9 | 5 | 3 | 1 (`FE-005` -> HIGH) | 0 | 0 | 0 | 0 |
| LOW | 2 | 1 | 1 | 0 | 0 | 0 | 0 | 0 |
| **Total** | **11** | **6** | **4** | **1** | **0** | **0** | **0** | **0** |

After the recorded re-grade the actionable bands are HIGH 1 (`FE-005`), MEDIUM 8 (`FE-001`, `FE-002`,
`FE-003`, `FE-004`, `FE-006`, `FE-007`, `FE-009`, `FE-010`), LOW 2 (`FE-008`, `FE-011`). Validation-level
findings are counted separately below and are never interleaved with these bands.

## Validation-Level Findings

These are defects in the audit output, graded on the phase-99 scale. The `VAL-FE-` range is not used by
any sibling validated report. None changes an audited finding's verdict.

| ID | Severity | Anchor | Title |
|---|---|---|---|
| VAL-FE-001 | LOW | `.ai/audit/13-client-tier/findings.md::"severity_taxonomy:"` | The front-matter taxonomy path does not resolve |
| VAL-FE-002 | LOW | `.ai/audit/13-client-tier/findings.md::"Identifier collision check:"` | The collision check's stated scope is not the scope it examined |
| VAL-FE-003 | LOW | `.ai/audit/13-client-tier/findings.md::"**Anchor:** `frontend/src/features/auth/model/useAuth.ts::loadIdentity`"` | `FE-006`'s evidence fence is a composite of two symbols |
| VAL-FE-004 | LOW | `.ai/audit/13-client-tier/findings.md::"choose one owner per context"` | `FE-004`'s fix offers two live directions per surface and chooses neither |
| VAL-FE-005 | LOW | `.ai/audit/13-client-tier/findings.md::"`DashboardList` interaction tests"` | `FE-008`'s rollout pointer names a test that does not exist |
| VAL-FE-006 | LOW | `.ai/audit/13-client-tier/findings.md::"**Examined:**"` | The Scope paragraph omits the documentation and backend files the findings cite |
| VAL-FE-007 | LOW | `.ai/audit/13-client-tier/findings.md::"**Disambiguator:**"` (FE-001, FE-011) | The disambiguator gate is not satisfied by two primary anchors |

### VAL-FE-001 - [LOW] The front-matter taxonomy path does not resolve

**Observation:** the input sets `severity_taxonomy:
".codex/audit-phases.md13-audit-client-tier.md#severity-taxonomy"`. No `.codex/audit-phases.md` file
exists in this checkpoint (`.codex` holds `config.toml`, `agent-permissions.md`, `agents/` and
`templates/`), and no file beginning `audit-phases.md13` exists anywhere. The taxonomy of record is
`.kilo/commands/audit/phases/13-audit-client-tier.md#severity-taxonomy`. The value reproduces the shared
template's placeholder (`.codex/templates/audit-findings.md:7`) verbatim, so the defect is inherited
from the controlled artefact, not invented by the phase-13 pass; the same defect is recorded in the
earlier validated reports. The input's Summary also describes mechanisms ("a raw browser/network status
sentence", "a second, unchecked copy of the server's response shapes") where the template asks for
"2–4 non-technical sentences ... No mechanism"; recorded here as the same artefact's conformance drift,
not as a second identifier.

**Band:** LOW — template metadata that does not resolve; no verdict depends on it, and every band above
was re-derived against the resolving phase file.

**Disposition:** recorded, not repaired (the template and the raw report are not edited from this run).
This validated report sets the field to the resolving path.

### VAL-FE-002 - [LOW] The collision check's stated scope is not the scope it examined

**Observation:** the input says no `FE-*` identifier exists anywhere "(`git grep -n
"FE-[0-9][0-9][0-9]"` over `.ai`, `docs`, `src`, `tests`, `frontend`)". `git grep` searches tracked
paths only, and `.ai/audit/` is untracked in this checkpoint (`git status --porcelain` reports
`?? .ai/audit/`; `git ls-files .ai` lists 513 tracked files, none under `audit/`). The check therefore
could not see any audit report, including its own, so the `.ai` half of the stated scope is vacuous —
the vacuous-control shape this phase exists to detect. Re-derived with a whole-worktree search:
`FE-[0-9]{3}` occurs only in this phase's report and in one sibling validated report written after this
pass (`.ai/audit/99-validation/04-authentication-validated-findings.md:656`, a forward cross-reference
to `13 FE-009`); source, tests, documentation, `frontend/`, `.kilo` and `.codex` contain none. The
ruling (start at `FE-001`, no collision) is therefore correct, but not for the reason stated.

**Band:** LOW — a control that ran and reported clean over a scope that cannot see the namespace it
claims; the conclusion reproduces independently.

**Disposition:** recorded, not repaired. A future run should search the working tree (or add the
report directory to the search) and state the method that was actually used.

### VAL-FE-003 - [LOW] FE-006's evidence fence is a composite of two symbols

**Observation:** `FE-006` anchors `useAuth.ts::loadIdentity` and pastes as "the boot branch (static
excerpt)" a fence that ends in `} catch (error) { ... removeToken() }`. `loadIdentity` (`useAuth.ts:33-48`)
contains no `try`/`catch`; the catch belongs to the callback passed to `registerIdentityLoader`
(`useAuth.ts:52-61`), which wraps `loadIdentity`. The disambiguator `removeToken` is likewise outside the
primary symbol. The mechanism the finding describes is correct for the registered loader, so the
verdict is unaffected; the fix target should name the loader callback rather than `loadIdentity` alone.

**Band:** LOW — anchor and evidence location drift with no remediation consequence; the claim reproduces
on the executing path.

**Disposition:** recorded, not repaired.

### VAL-FE-004 - [LOW] FE-004's fix offers two live directions per surface and chooses neither

**Observation:** the fix says "either set `skipErrorToast: true` in `adminApi.ts` and keep the mutation's
typed toast, or delete the mutation `toast.error` and let the interceptor speak", and for the query
surfaces "opt out and render inline, or drop the inline duplicate". Both directions remove the duplicate
notice, but they set opposite ownership contracts (caller-owned vs interceptor-owned) and the report
chooses neither. The target symbols exist in both directions, so the change is executable once an owner
is selected; the decision is policy, not architecture.

**Band:** LOW — block 5's "substantiated but unusable" outcome: the reader must make one choice before
acting; no band or verdict is affected.

**Disposition:** recorded, not repaired; the required action is a single ownership decision recorded in
the roadmap before `FE-004` is executed.

### VAL-FE-005 - [LOW] FE-008's rollout pointer names a test that does not exist

**Observation:** the rollout section says "`DashboardView.test.tsx`/`DashboardList` interaction tests
that click the row must remain green". No test renders `DashboardList` (a `DashboardList` search over
`frontend/src/**/*.test.tsx` returns nothing), and `DashboardView.test.tsx` exercises detail-view data,
not a row click. The fix is unaffected, but the stated guard to keep green does not exist, so a reader
checking it before changing the row would find nothing to run.

**Band:** LOW — a rollout pointer that does not resolve; no finding or band changes.

**Disposition:** recorded, not repaired; the new keyboard-activation test is the only guard the change
needs.

### VAL-FE-006 - [LOW] The Scope paragraph omits the documentation and backend files the findings cite

**Observation:** the input's `**Examined:**` sentence lists only "the browser tier under `frontend/src`".
Two findings anchor outside that list: `FE-011` on `docs/07-frontend/auth-flow.md` and
`docs/07-frontend/frontend-security.md`, and `FE-009` on `src/mkobi/config.py::EmailSettings` and
`src/mkobi/services/auth_service.py::AuthService.register_request`. The findings' subjects are in scope
(client auth behaviour and client-versus-server input rules), so this is not a mis-filed finding; it is a
scope paragraph that does not name the evidence it used, which is the `VAL-08-011` shape ("the seam check
cannot be applied cleanly"). Compared with the sibling phase 12 report, whose `Examined` sentence names
the documents it cites, the omission is avoidable.

**Band:** LOW — the user-facing concern is correctly placed in phase 13; only the scope declaration
understates what was examined.

**Disposition:** recorded, not repaired. A future run should add `docs/07-frontend` and the backend
settings/service files it compares against to the `Examined` list, so the seam check can be applied
without inference.

### VAL-FE-007 - [LOW] The disambiguator gate is not satisfied by two primary anchors

**Observation:** the template requires the disambiguator to be "a token from inside the PRIMARY anchor".
`FE-001`'s primary anchor is the const `errorMessages.ts::dashboardErrorMessages`, while its
disambiguator `registerFeatureErrorMessages` is the module-level registration call at line 17 — outside
the const's literal body. `FE-011`'s primary anchor is a documentation token
(`"password min 6 characters"`), and its disambiguator `loginSchema` occurs on the same document line
(94) but not inside the quoted token; this is the same gate ambiguity recorded as `VAL-04-009` for
phase 04. Both anchors resolve and both findings reproduce, so no verdict is affected.

**Band:** LOW — a template gate that cannot be satisfied by the anchor forms chosen; the identifiers and
claims are sound.

**Disposition:** recorded, not repaired. `FE-001` could use a token from inside the map (for example
`DASHBOARD_NOT_FOUND`); a documentation-token anchor needs the template's non-code rule to state how its
disambiguator is satisfied.

## Cross-Finding Analysis

- **Namespace ruling (block 7).** Phase 13 declares `FE-` in its own Report Output
  (`.kilo/commands/audit/phases/13-audit-client-tier.md:171`). The raw report mints `FE-001`–`FE-011`
  with no duplicates; `FE-008` is indexed after `FE-010` because the index is severity-ordered, not
  because an identifier is missing. In-source markers: none — no `FE-[0-9]{3}` occurs in `src`,
  `tests`, `docs`, `frontend`, `.kilo` or `.codex`; the only occurrences outside this report are the
  forward cross-reference in the phase-04 validated report noted under `VAL-FE-002`. The compound form
  is the front-matter phase value `13` paired with `FE`; the template enumerates no prefixes. No
  sibling report reuses `FE-`. **Ruling:** the pass reuses the declared namespace and mints no second
  one; starting at `001` is correct. The only provenance defect is the method by which the collision
  check was performed (`VAL-FE-002`), not its result.

- **Vacuous-control angle (block 2).** Every gate the input leans on was established separately:
  `npm run lint` and `npm run build` (exist; scope = syntax/types/bundling; decide nothing about runtime
  registration or cache invalidation — `FE-001`, `FE-005`, `FE-007`); `npm run check` (exists; scope =
  the generated files only; cannot see the hand-written mirrors — `FE-007`, re-run here);
  `shared/__tests__/layering.test.ts` (exists; walks `shared/` only; cannot refuse a sibling edge —
  `FE-003`); the per-feature error-map tests (exist; they import the module they test, so they pass
  while the shipped graph lacks it — `FE-001`); `authFlow.test.tsx` (asserts a lowercase blocked domain
  and passes while the mixed-case path is broken — `FE-009`); `aggregated-stale-data.test.tsx` (pins
  the correct retained-data rule for one surface only — `FE-010`). Each is present, each declares a
  narrower scope than the claim it would need to support, and each decided nothing about the filed
  defect. The input applies the angle correctly; the one control whose own stated scope is vacuous is
  its collision check (`VAL-FE-002`).

- **Shared angles this phase defines (block 11 of phase 99).** Phase 13 does not name the
  vacuous-control angle or the cross-resource side-effect angle, so there is no binding to drift. It
  applies the first substantively (above). The nearest cross-resource instance is `FE-005` (two caches,
  one unit of truth: the server), but phase 13 does not bind the angle by name and this report does not
  re-file it as one; the live instance stays `FE-005`'s.

- **Merge adjudication (block 6 of phase 99).** The input proposes three merges; none is upheld as a
  merge. `FE-001` + `FE-002` + `FE-004` share a theme (error-surface ownership) but three different
  executable defects: a missing import edge, a wrong extraction in one form, and a second notifier.
  Loading the maps (`FE-001`) fixes neither the login form's `err.message` read nor the duplicate
  toasts; the three stay separate with an ordering dependency. `FE-003` + `FE-007` are both
  "declaration without an executable edge", but the artefacts (feature barrel vs wire-type contract)
  and the fixes (import migration vs type assertion) are independent. `FE-005` + `FE-010` both concern
  query-state ownership, but invalidation and render policy are separate changes; a shared helper may
  hold both, which is a cross-reference, not one root cause. The same-root-cause test — one fix removes
  both defects — fails in all three pairs. They remain cross-referenced, not merged.

- **Cross-phase ownership (block 6 of phase 99).** Compared against the fifteen raw sibling reports and
  the twelve validated reports already written. No duplicate claim exists. `FE-009`'s single-home
  question is phase 08's (the list is a fixed value) and the input says so; the client rule divergence
  is phase 13's block 8. `FE-002`/`FE-010`'s status and retry contract is phase 07's; `FE-006`'s
  credential-store acceptability is phase 15's; the general type gate is phase 08's (`QLT-007`), while
  the boundary inventory `FE-007` files is phase 13's block 10. Adjacent, not conflicting: phase 04's
  `AUTH` finding on email case is about the local part's identity, not the domain blocklist; phase 08's
  `QLT-001` is the dashboard-name rule, not `FE-009`; phase 15's `SEC-203` is the development-build
  Web Storage branch, not the boot failure in `FE-006`; phase 12's `AUTZ` findings are server-side
  gates, not the client `/admin` guard. The input's five deferrals name live owners and match phase
  13's scope boundaries.

- **Seam check (this phase's own).** `FE-011`'s zone (`docs/07-frontend/*`) is outside the input's
  literal `Examined` list, and `FE-009`'s secondary anchors are backend files; the subject of each is
  inside phase 13's scope (client auth behaviour, client-versus-server input rules), so neither is a
  mis-filed finding. The defect is the scope paragraph (`VAL-FE-006`), not the filing. No other finding
  leaves the phase's declared subject.

- **Does the input rest on its declared blocks and evidence fields (block 9).** Ten of eleven findings
  map to a block the phase names (1, 2, 4, 5, 6, 7, 8, 9, 10, 11). `FE-011` is the exception: it
  arrives from a documentation-accuracy angle that no block names, and the input maps it to block 11
  (reachability), which is not its question. Every `ran` finding carries a pasted probe or build scan;
  every `static` finding rests on code. No finding rests on the input's evidence fields alone, and none
  rests on a passing check. Phase 13's Report Output line "every finding needs runtime evidence"
  conflicts with the block preface's "a static proof that a stated property does not hold"; the input
  used the block rule and labelled eight findings `static`. That is a phase-file tension, recorded here
  as a residual, not an input defect.

## Fix Order

- **Dependencies:** `FE-001` before `FE-002` (the authored auth sentence needs the map in the graph;
  the served `detail` does not), and before any single-owner cleanup of `FE-004`. `FE-004`'s fix needs
  the ownership decision `VAL-FE-004` records. `FE-007` before `FE-009` only if the blocklist is moved
  into a generated published value. `FE-005` and `FE-006` are independent of everything else and can
  land first; `FE-005` must be scheduled at HIGH.

- **Merge candidates:** none upheld. The input's three proposals are cross-references, as recorded
  above; `FE-001` + `FE-002` + `FE-004`, `FE-003` + `FE-007` and `FE-005` + `FE-010` each keep their own
  identifiers and verification.

- **Conflicting evidence:** none. `FE-004`'s "callers re-toast" and `authApi.ts`'s deliberate
  `skipErrorToast: true` are compatible — the writers opt out, the admin and query surfaces do not,
  which is the inconsistency filed. `FE-002`'s reading of the structured body is supported by the
  register form's manual `response.data.detail` read, not contradicted by it.

- **Cross-phase conflicts:** none. The five deferrals (07, 08, 12, 15, 09) are consistent with phase
  13's scope boundaries and with the sibling reports; none re-files another phase's concern.

- **Rollout risk:** `FE-001`/`FE-002` — the three unloaded vocabularies begin resolving where the shared
  fallback was used and the login error text changes from a transport status to a reason;
  `authFlow.test.tsx` asserts client-side validation only and does not pin the transport string (checked).
  `FE-003` — migrating imports must keep the controller and modal identity; the two dashboards test
  files import upload internals directly and need updating with the migration (checked). `FE-004` —
  `DashboardManagement.test.tsx` asserts `toast.error` by `toHaveBeenCalledWith`, not by count (checked);
  the owner must be chosen first. `FE-005` — the invalidation assertions use `toContainEqual`, so extra
  keys are tolerated (checked); the approval symptom needs a previously loaded `['admin','users']`.
  `FE-006` — a genuinely invalid credential must still be cleared by the 401 path;
  `ChangePasswordPage.test.tsx:81` and `authApi.test.ts` pin it (checked). `FE-007` — deriving types
  surfaces `is_active`/`updated_at` at compile time; land it with the UI that consumes or ignores them.
  `FE-008` — there is no row-click test to keep green (`VAL-FE-005`); the new keyboard test is the guard.
  `FE-009` — the lowercase blocked-domain test in `authFlow.test.tsx:194-209` must stay green. `FE-010` —
  `aggregated-stale-data.test.tsx` is the pattern to copy. `FE-011` — documentation only.

- **Required fixes for the actionable set:** record `FE-005` at HIGH; select the single error-surface
  owner before `FE-004`; keep the `FE-001` -> `FE-002` order; add both missing invalidation keys for
  `FE-005`; correct the three documents for `FE-011`. **Advisory:** repair the audit-output defects
  (`VAL-FE-001`–`VAL-FE-007`) at the next phase-99 run; none blocks remediation.

- **Execution readiness:** all fix targets exist in `d7ff8516` (the tree this report describes); no plan
  depends on a symbol that has moved; the dependency order above is sufficient; no change proposed here
  removes an executable test without naming its replacement.

## Appendices

### Appendix A — commands that were re-run, and their output

```text
$ git rev-parse --short HEAD
d7ff8516
$ git status --porcelain
 M docs/06-backend/configuration.md
 M docs/99-reference/configuration-reference.md
?? .ai/audit/
```

*(supports: this report describes `d7ff8516`; the two modified documents pre-date this pass and were not
touched by it)*

```text
$ Select-String -Path frontend/dist/assets/*.js -SimpleMatch -Pattern <one sentence per feature map>
users      -> (absent)          # 'Current password is incorrect'
auth       -> (absent)          # 'Invalid email or password'
dashboards -> (absent)          # 'Dashboard not found or has been deleted'
upload     -> UploadModal-Blxg0dua.js
admin      -> AdminPanel-D1aL8V-2.js
```

*(supports `FE-001`: the same three maps are absent from every emitted chunk, the other two are present.
The bundle is `npm --prefix frontend run build` output dated 02:39, newer than every touched source file
and not rebuilt by this pass.)*

```text
$ node --input-type=module -e "...axios adapter rejects 401 with {detail:'Invalid credentials', code:'AUTHENTICATION_FAILED'}..."
isError: true
message: Request failed with status code 401
detail: Invalid credentials
code: AUTHENTICATION_FAILED
```

*(supports `FE-002`: the form's only branch renders the transport sentence; the served reason is on the
body)*

```text
$ node -e "...BLOCKED.includes(email.split('@')[1]) for user@TempMail.com..."
client accepts: true (domain=TempMail.com)
server lowercases to: tempmail.com -> blocked: true
```

*(supports `FE-009`: the client accepts what the server refuses)*

```text
$ npm --prefix frontend run check
Generated API contract is current: .../frontend/src/shared/api/generated/api.ts
Generated API contract is current: .../frontend/src/shared/api/generated/constraints.ts
```

*(supports `FE-007`: the contract check covers only the generated half)*

```text
frontend/src/features/admin/ui/DashboardManagement.tsx:34:  adminErrorMessages (production import)
frontend/src/features/upload/ui/UploadModal.tsx:21:        uploadErrorCopy (production import)
$ git grep -n "model/errorMessages|errorMessages'" over auth|dashboards|users  -> tests only
$ git grep -nE "from ['\"][^'\"]*upload['\"]" -- frontend/src                 -> (no barrel import)
frontend/src/features/upload/ui/ManagedBatchUploadModal.tsx:52               -> reverse type edge
frontend/src/features/auth/model/useAuth.ts:57,105,126                        -> removeToken()
frontend/src/features/admin/ui/DashboardManagement.tsx:115,117,135,154,155    -> invalidations
frontend/src/features/admin/ui/RegistrationRequests.tsx:96                   -> invalidation
frontend/src/features/dashboards/ui/DashboardList.tsx:94                     -> onRowClick
docs/07-frontend/auth-flow.md:94,98,267; frontend/src/shared/types/formSchemas.ts:114;
frontend/src/features/auth/model/useAuth.ts:84; frontend/src/shared/api/axiosInstance.ts:128
```

*(supports `FE-001`, `FE-003`, `FE-005`, `FE-008`, `FE-011`: every cited line resolves as stated)*

### Appendix B — coverage ledger

| Phase-99 block | Reached | Items re-derived |
|---|---|---|
| 1. Claim re-derived from the executing path | yes | 11/11 findings; 43/43 anchors; disambiguators inside the primary symbol for 8/11 (`FE-001` and `FE-011` in `VAL-FE-007`, `FE-006` in `VAL-FE-003`); causes tested separately for all 11; 4 corrections (`FE-002`, `FE-006`, `FE-007`, `FE-008`) and 1 repro condition (`FE-005`) |
| 2. Vacuous-control angle | yes | 7 controls examined (lint, build, `npm run check`, `layering.test.ts`, feature-map unit tests, `authFlow.test.tsx`, `aggregated-stale-data.test.tsx`); each exists, declares a narrower scope, and decided nothing about the filed defect; 1 control whose own scope is vacuous (`VAL-FE-002`) |
| 3. Grade against phase 13's rubric | yes | 11 bands compared; 10 retained; 1 re-graded MEDIUM->HIGH (`FE-005`); 0 bands populated without a mechanism |
| 4. Which side moves | yes | 10 code-load-bearing; 1 documentation-load-bearing (`FE-011`, DOC-UPDATE); specification corpus asked for `FE-003` (`docs/07-frontend/architecture.md:289`, `docs/99-reference/api-capability-inventory.md:365`), so missing integration, not dead code; no finding rejected on this ground |
| 5. Recommendation executable | yes | 9 executable with named targets; `FE-004` substantiated but unusable until an owner is chosen (`VAL-FE-004`); `FE-003`'s first `DataActionReason` alternative would invert the dependency; `FE-009`'s "publish the list" clause is blocked by the setting's INTERNAL visibility |
| 6. Cross-phase conflict, ownership, merge, seam | yes | fifteen raw sibling reports and twelve validated reports compared; 0 duplicate claims; 0 ownership conflicts; 0 merges upheld (3 cross-references); 5 deferrals (07, 08, 12, 15, 09) re-derived as live owners; 1 scope-paragraph omission (`VAL-FE-006`); 0 mis-filed findings |
| 7. Finding-ID namespace | yes | 1 prefix declared (`FE-`); 11 minted (`FE-001`–`FE-011`); 0 in-source markers; 0 collisions; compound form `13`+`FE`; no sibling reuse; 1 provenance method defect (`VAL-FE-002`) |
| 8. Shared template contract | yes | 7 front-matter fields present; 11 per-finding fields on 11/11; 1 unresolvable taxonomy path (`VAL-FE-001`); 1 disambiguator-gate defect covering 2 findings (`VAL-FE-007`); required sections (Summary, Scope, Findings, Distribution, Cross-Finding Analysis, Fix Order, Appendices) present; no Zone field in the resolving template (`.codex/templates/audit-findings.md`) |
| 9. Input rests on its declared blocks | yes | 10/11 map to a named block; `FE-011` arrives from a documentation angle no block names; every `ran` claim has a pasted probe, every `static` claim a code path; 0 findings rest on a passing check; the phase's "runtime evidence" line and its static-proof clause conflict (recorded) |
| 10. Report as artefact | yes | tally 11 = 6 in place + 4 adjusted + 1 re-graded; identifiers preserved; `FE` and `VAL-FE` tables separate; every mandated field present; 0 unsettled claims recorded as confirmed |
| 11. Shared angles defined once | yes | phase 13 names neither shared angle, so no binding drift; the vacuous-control angle is applied substantively (block 2); the cross-resource side-effect angle is not bound by this phase; the nearest instance (`FE-005`) is not re-filed as one |

### Appendix C — residual limits

- **No browser, devtools or assistive-technology run.** `FE-008` is re-derived from the composed
  `DataGrid` (one `onRowClick`, a plain-text name column, a declared detail route); whether MUI X v9
  reacts to Enter on a focused row was not observed. The finding is retained at LOW on the static
  composition, which is the input's own limit.
- **No live server was exercised.** `FE-002`'s reproduction uses the installed `axios` adapter, not the
  running application; `FE-009`'s server side is read from `auth_service.py` and the route mapping, not
  from an HTTP call. The input states the same limit.
- **The frontend gates were not re-executed.** `npm run lint`, `npm run build`, `fe-test` and the
  pytest suites were not run by this pass; the input's pasted outputs were compared with the tree, and
  the existing `dist` bundle (02:39) was inspected rather than rebuilt. `npm --prefix frontend run check`
  was re-run and reproduced. The tree's only changes at pass start were two documentation files, which
  do not affect the bundle.
- **No Docker stack was started**, so no deployed-build variant, cookie behaviour or route transition
  was measured; those remain phases 10 and 15.
- **Sibling reports were compared for contested claims only.** The fifteen raw reports and twelve
  validated reports were searched for the subjects of the eleven findings; their own claims were not
  re-audited. The phase-04 validated cross-reference to `FE-009` was read, not re-derived.
- **No file was modified except this validated report.** No source, test, documentation, `.kilo`,
  `.agents` or `.codex` file and not the raw findings report was edited.











