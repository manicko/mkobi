---
phase: "13"
phase_name: "client-tier"
id_prefix: "FE"
mode: "problems-only"
report_status: "draft"
severity_taxonomy: ".codex/audit-phases.md13-audit-client-tier.md#severity-taxonomy"
code_ref: "d7ff8516"
---

# Audit Findings — Client Tier

## Summary

Eleven findings, none critical and none high; the most consequential are medium. A user who fails to sign in is shown a raw browser/network status sentence instead of the reason the server gave, and several other user-facing failures are announced twice or not in the wording the application authored. Separately, an ordinary short-lived server error during start-up can sign a still-valid session out, an administrator's edit can leave an old dashboard name on screen, and the client keeps a second, unchecked copy of the server's response shapes.

## Scope

**Examined:** the browser tier under `frontend/src`: the shared request client and its interceptors (`shared/api/axiosInstance.ts`, `refreshHandler.ts`, `errorHandler.ts`, `errorMessages.ts`, `errorSurfaces.ts`), credential state and session continuity (`shared/auth/*`), the route table and providers (`app/*`), the route guards and layout (`shared/components/*`), form rules (`shared/types/formSchemas.ts`), hand-declared wire types (`shared/types/api.types.ts`) and the generated OpenAPI projection (`shared/api/generated/*`), and the five feature slices (`auth`, `dashboards`, `upload`, `users`, `admin`) including their API modules, failure surfaces, caches, and interactive controls.

**Tools:** `git grep`, `Select-String`, `npm --prefix frontend run build` (tsc + vite), `npm --prefix frontend run check` (generated-contract drift), `npm --prefix frontend run lint`, and `node` probes against the installed `axios` and against the produced `frontend/dist/assets` bundle. No source file was edited; only this report was written.

**Not verified:** no browser, devtools or assistive-technology session was run, so focus order and screen-reader announcements are reasoned from the composed MUI/react-dropzone elements, not observed. No Docker stack was started, so no live server response was exercised. Whether the memory-held access token is an acceptable credential store for the page is phase 15's; the server-side access decision behind `/admin` is phase 12's; HTTP status and retry contracts are phase 07's; the one-home status of fixed values is phase 08's. Each is named where it bears on a finding.

**Identifier collision check:** no `FE-*` identifier exists anywhere in the tree (`git grep -n "FE-[0-9][0-9][0-9]"` over `.ai`, `docs`, `src`, `tests`, `frontend`), so this pass starts at `FE-001`.

## Findings

| ID | Severity | Anchor | Title |
|---|---|---|---|
| FE-001 | MEDIUM | `frontend/src/features/dashboards/model/errorMessages.ts::dashboardErrorMessages` | Three of five feature error vocabularies never execute, so the interceptor resolves generic wording |
| FE-002 | MEDIUM | `frontend/src/features/auth/ui/LoginForm.tsx::LoginForm.onSubmit` | Any failed sign-in displays the transport status sentence, discarding the server's RFC 9457 reason |
| FE-003 | MEDIUM | `frontend/src/features/dashboards/ui/managed/ManagedDashboardActions.tsx::ManagedDashboardActions` | Dashboards and upload reach into each other's internals; the upload public surface is never imported |
| FE-004 | MEDIUM | `frontend/src/features/users/ui/ChangePasswordPage.tsx::ChangePasswordPage.onFormSubmit` | One occurrence raises two notices, and callers re-toast what the interceptor already toasted |
| FE-005 | MEDIUM | `frontend/src/features/admin/ui/DashboardManagement.tsx::DashboardManagement.updateMutation` | An edit and an approval leave another cache serving the pre-mutation value |
| FE-006 | MEDIUM | `frontend/src/features/auth/model/useAuth.ts::loadIdentity` | A transient profile failure during boot clears the credential and signs a still-valid session out |
| FE-007 | MEDIUM | `frontend/src/shared/types/api.types.ts::UserProfile` | Hand-declared response mirrors are never compared with the generated contract they duplicate |
| FE-009 | MEDIUM | `frontend/src/shared/types/formSchemas.ts::registerSchema` | The registration domain rule is case-sensitive and restates a server-configurable list |
| FE-010 | MEDIUM | `frontend/src/features/dashboards/ui/DashboardList.tsx::DashboardList` | A failed background refresh is presented three different ways; one surface hides good data, one mixes it with an error |
| FE-008 | LOW | `frontend/src/features/dashboards/ui/DashboardList.tsx::DashboardList` | The only path into a dashboard is a mouse row click; no keyboard-activatable control opens it |
| FE-011 | LOW | `docs/07-frontend/auth-flow.md::"password min 6 characters"` | The authentication flow document states login and force-redirect behaviour the code does not implement |

#### FE-001 — [MEDIUM] Three of five feature error vocabularies never execute, so the interceptor resolves generic wording

**Anchor:** `frontend/src/features/auth/model/errorMessages.ts::authErrorMessages`
**Anchor:** `frontend/src/features/dashboards/model/errorMessages.ts::dashboardErrorMessages`
**Anchor:** `frontend/src/features/users/model/errorMessages.ts::userErrorMessages`
**Anchor:** `frontend/src/shared/api/errorSurfaces.ts::getFeatureErrorMessage`
**Anchor:** `frontend/src/shared/api/axiosInstance.ts::axiosInstance`
**Disambiguator:** `registerFeatureErrorMessages`
**Checked:** ran
**Why this band:** MEDIUM — the declared contract (a feature owns the sentence for its codes) and the shipped behaviour (a generic shared sentence) diverge; no data or privilege is affected, so not HIGH, and the fallback is not silent, so not a missing branch. Not LOW: an operator/agent editing a feature's vocabulary would believe the edit reaches users, and three edits do not.
**Problem:** Each feature error map registers itself as a module side effect — `registerFeatureErrorMessages(...)` runs at import time — but the interceptor's registry is only populated if something in the shipped module graph imports that module. `admin` and `upload` are imported by a production component; `auth`, `dashboards` and `users` are imported only by their own unit tests. In a production build the strings for those three features are absent from every emitted chunk while the admin and upload strings are present, which shows those three modules were not included and therefore never registered.
**Repro:** 1. `npm --prefix frontend run build`. 2. Scan every file in `frontend/dist/assets/*.js` for one sentence from each feature map. 3. `admin` and `upload` are found; `auth`, `dashboards`, `users` are absent. 4. Consequently `getFeatureErrorMessage(ErrorCode.DASHBOARD_NOT_FOUND)` returns `undefined` in the shipped bundle and `getErrorMessage` falls back to the shared `'Dashboard not found'` instead of `'Dashboard not found or has been deleted'`.
**Impact:** the on-call developer and any agent reading the feature maps will expect dashboard-, auth- and profile-specific sentences that users never receive. The same absent registration is what makes FE-002 possible: the authored `'Invalid email or password'`/`'Too many login attempts'` sentences cannot appear on the login surface because the map is not loaded and the login form never consults it.
**Root cause:** registration is an import-time side effect with no production import edge; the per-feature unit tests import the module themselves, so the suite passes while the shipped bundle lacks it.
**Fix:** give each feature vocabulary a real consumer — import `authErrorMessages`, `dashboardErrorMessages`, and `userErrorMessages` from the feature's entry component/lazy route (or register them explicitly at app start in `app/providers.tsx`) so the edge exists in every build variant.
**Verify:** new test needed: test_every_feature_error_map_is_registered_in_the_application_graph
**Related:** FE-002, FE-004

**Evidence — build and bundle scan** *(supports: "three maps are absent from the shipped bundle")*:
```text
$ npm --prefix frontend run build
✓ 2190 modules transformed.
dist/assets/AdminPanel-D1aL8V-2.js                 32.69 kB
dist/assets/UploadModal-Blxg0dua.js                 7.39 kB
...
✓ built in 3.84s

$ node --input-type=module -e "..."   # scan dist/assets/*.js for one sentence per map
auth       (absent)
dashboards (absent)
users      (absent)
admin      AdminPanel-D1aL8V-2.js
upload     UploadModal-Blxg0dua.js
```

**Evidence — `git grep -n "model/errorMessages" -- frontend/src` and registrations** *(supports: "only admin/upload are imported by production code")*:
```text
frontend/src/features/admin/ui/DashboardManagement.tsx:34:import { adminErrorMessages } from '../model/errorMessages'
frontend/src/features/upload/ui/UploadModal.tsx:21:import { uploadErrorCopy } from '../model/errorMessages'

git grep -n "errorMessages'" -- frontend/src/features/auth frontend/src/features/dashboards frontend/src/features/users
frontend/src/features/auth/model/__tests__/errorMessages.test.ts:3:import { authErrorMessages } from '../errorMessages'
frontend/src/features/dashboards/model/__tests__/errorMessages.test.ts:3:import { dashboardErrorMessages } from '../errorMessages'
frontend/src/features/users/model/__tests__/errorMessages.test.ts:3:import { userErrorMessages } from '../errorMessages'
```

#### FE-002 — [MEDIUM] Any failed sign-in displays the transport status sentence, discarding the server's RFC 9457 reason

**Anchor:** `frontend/src/features/auth/ui/LoginForm.tsx::LoginForm.onSubmit`
**Anchor:** `frontend/src/shared/api/axiosInstance.ts::axiosInstance`
**Anchor:** `frontend/src/features/auth/model/errorMessages.ts::authErrorMessages`
**Disambiguator:** `err instanceof Error`
**Checked:** ran
**Why this band:** MEDIUM — the primary authentication surface shows the user a wrong sentence on every failed sign-in; there is no data, privilege or session consequence, and a variant of the failure is still visible, so not HIGH or CRITICAL. Not LOW: the defect is reachable on the most common auth outcome and contradicts the documented contract.
**Problem:** `LoginForm` is deliberately excluded from the interceptor's toast, so its `catch` is the only failure branch. That branch reads `err.message` from the re-thrown Axios error, which is the transport sentence (`Request failed with status code 401`), never `error.response.data.detail` (the RFC 9457 `detail`) and never the auth feature vocabulary. Axios carries the structured body on the error; the form ignores it.
**Repro:** 1. Create an axios instance whose adapter rejects with an `AxiosError` carrying `response.data = { detail: 'Invalid credentials', code: 'AUTHENTICATION_FAILED' }` and status 401. 2. `err instanceof Error` is true and `err.message` is `Request failed with status code 401`. 3. `err.response.data.detail` is `Invalid credentials`. 4. `LoginForm` renders `err.message` in its `Alert`, so the user sees the transport sentence.
**Impact:** a user entering a wrong password, hitting the login rate limit, or meeting a 503 is shown an opaque implementation detail rather than "Invalid email or password"/"Too many attempts"/"Service temporarily unavailable"; this is the first screen every user meets and the one place account-information non-disclosure is asserted.
**Root cause:** the auth surface does not use the shared extraction chain (`extractApiError`) that every other feature uses; it reads the raw `Error.message`, and the feature vocabulary that would map the code is never loaded (FE-001).
**Fix:** in `LoginForm.onSubmit`, call `extractApiError(err)` and render `getErrorMessage(code, authErrorMessages, detail)` (or `getFeatureErrorMessage`), exactly as the register form reads the structured body, instead of `err.message`.
**Verify:** new test needed: test_login_failure_shows_server_reason_and_auth_wording
**Related:** FE-001

**Evidence — reproduced with the installed axios** *(supports: "the message shown is the transport sentence; the reason is on the body")*:
```text
$ node --input-type=module -e "...adapter reject 401 with body {detail:'Invalid credentials', code:'AUTHENTICATION_FAILED'}..."
isError: true
message shown by LoginForm: Request failed with status code 401
server detail available at response.data.detail: Invalid credentials
server code available at response.data.code: AUTHENTICATION_FAILED
```

**Evidence — `git grep -n "err instanceof Error" -- frontend/src/features/auth/ui/LoginForm.tsx`** *(supports: "the only branch reads Error.message")*:
```text
frontend/src/features/auth/ui/LoginForm.tsx:45:      const message = err instanceof Error ? err.message : 'Login failed'
frontend/src/features/auth/ui/LoginForm.tsx:46:      setError(message)
```

#### FE-003 — [MEDIUM] Dashboards and upload reach into each other's internals; the upload public surface is never imported

**Anchor:** `frontend/src/features/dashboards/ui/managed/ManagedDashboardActions.tsx::ManagedDashboardActions`
**Anchor:** `frontend/src/features/dashboards/ui/managed/useManagedBatchLane.ts::useManagedBatchLane`
**Anchor:** `frontend/src/features/upload/ui/ManagedBatchUploadModal.tsx::ManagedBatchUploadModal`
**Anchor:** `frontend/src/features/upload/index.ts::"Public surface of the upload feature"`
**Disambiguator:** `ManagedBatchUploadModal`
**Checked:** static
**Why this band:** MEDIUM — the declared layering (each feature exposes a public surface; siblings import only that surface) and the installed edges diverge; the bundle still builds and behaves, so there is no immediate user effect, which keeps it out of HIGH. Not LOW: the intended single published surface is not merely weak, it is never imported, and a second feature depends on arbitrary internals of the first.
**Problem:** `features/upload/index.ts` declares itself the public surface and says verbatim that "the dashboard host (024), the managed dialog (020/021) and any programmatic caller import the same commands from here." Nothing imports it. Instead, the dashboards slice reaches four internals of upload — `api/batchCapabilitiesApi`, `model/useManagedBatchController`, `model/managedBatchPersistence`, `ui/ManagedBatchUploadModal` — and upload reaches back into `dashboards/ui/managed/managedDataActionsState` for a type. The dependency arrow therefore runs both ways through file paths rather than through either feature's published surface.
**Repro:** 1. `git grep -n "upload/model/useManagedBatchController\|upload/model/managedBatchPersistence\|upload/ui/ManagedBatchUploadModal\|upload/api/batchCapabilitiesApi" -- frontend/src/features/dashboards` lists production imports in four dashboards modules. 2. `git grep -n "dashboards/ui/managed" -- frontend/src/features/upload` lists the reverse edge. 3. `git grep -n "features/upload'\|from '../upload'\|upload/index" -- frontend/src` returns nothing, so the declared barrel has no consumer.
**Impact:** the maintainer cannot change an upload controller or persistence symbol without checking consumers in another feature; the barrel's guarantees (one symbol set, one import) are fictional, and the only automated layering guard (`shared/__tests__/layering.test.ts`) enforces shared→features/app only, so a further sibling edge will not be refused.
**Root cause:** the published surface was added as documentation-by-convention but the call sites were never migrated; no lint rule or test enforces sibling-feature boundaries, and the reverse type import was accepted because it is type-only.
**Fix:** route every dashboards→upload import through `features/upload/index.ts` (re-export `DataActionReason` from there or move it to `shared/types`), then delete the direct internal imports; add a sibling-boundary check to `layering.test.ts` that flags a `features/<a>` file importing `features/<b>` internals rather than its `index.ts`.
**Verify:** new test needed: test_features_import_only_sibling_public_surfaces
**Related:** FE-007

**Evidence — `git grep -n ... -- frontend/src/features/dashboards`** *(supports: "dashboards imports upload internals")*:
```text
frontend/src/features/dashboards/ui/managed/ManagedDashboardActions.tsx:35:} from '../../../upload/model/useManagedBatchController'
frontend/src/features/dashboards/ui/managed/ManagedDashboardActions.tsx:36:import type { BatchWriteIntentResolution } from '../../../upload/model/managedBatchPersistence'
frontend/src/features/dashboards/ui/managed/ManagedDashboardActions.tsx:37:import { ManagedBatchUploadModal } from '../../../upload/ui/ManagedBatchUploadModal'
frontend/src/features/dashboards/ui/managed/managedDashboardViewState.ts:30:import type { ManagedBatchController } from '../../../upload/model/useManagedBatchController'
frontend/src/features/dashboards/ui/managed/managedDataActionsState.ts:19:} from '../../../upload/model/useManagedBatchController'
frontend/src/features/dashboards/ui/managed/useManagedBatchLane.ts:30:import { batchCapabilitiesApi } from '../../../upload/api/batchCapabilitiesApi'
frontend/src/features/dashboards/ui/managed/useManagedBatchLane.ts:36:} from '../../../upload/model/useManagedBatchController'
frontend/src/features/dashboards/ui/managed/useManagedBatchLane.ts:40:} from '../../../upload/model/managedBatchPersistence'
```

**Evidence — reverse edge and the unconsumed barrel** *(supports: "the arrow runs both ways and the barrel is never imported")*:
```text
$ git grep -n "dashboards/ui/managed" -- frontend/src/features/upload
frontend/src/features/upload/ui/ManagedBatchUploadModal.tsx:52:import type { DataActionReason } from '../../dashboards/ui/managed/managedDataActionsState'

$ git grep -n "features/upload'\|from '../upload'\|upload/index" -- frontend/src
(none)
```

#### FE-004 — [MEDIUM] One occurrence raises two notices, and callers re-toast what the interceptor already toasted

**Anchor:** `frontend/src/features/users/ui/ChangePasswordPage.tsx::ChangePasswordPage.onFormSubmit`
**Anchor:** `frontend/src/features/admin/ui/DashboardManagement.tsx::DashboardManagement.createMutation`
**Anchor:** `frontend/src/features/admin/ui/UserManagement.tsx::UserManagement.roleMutation`
**Anchor:** `frontend/src/features/admin/ui/RegistrationRequests.tsx::RegistrationRequests.approveMutation`
**Anchor:** `frontend/src/features/admin/ui/LogViewer.tsx::LogViewer`
**Anchor:** `frontend/src/shared/api/axiosInstance.ts::axiosInstance`
**Disambiguator:** `SIGN_IN_AGAIN_MESSAGE`
**Checked:** static
**Why this band:** MEDIUM — the user is shown a duplicate/contradictory announcement for one event across many surfaces; no state, data or privilege is wrong, so not HIGH. Not LOW: it is not one weak element but the default outcome of every admin mutation and several list failures.
**Problem:** `axiosInstance` owns a toast policy: any non-429 failure without `skipErrorToast` is toasted once from `extractApiError`. Yet the admin API module sets `skipErrorToast` nowhere, and each mutation's `onError` calls `toast.error` again with a different sentence (`Failed to update role`, `Insufficient permissions for administrative operation`, …), so a single refused write produces two toasts. Query surfaces add a third mode: `DashboardList` and `LogViewer` render an inline `Alert` from the same error the interceptor already toasted. Separately, `ChangePasswordPage` issues two success toasts for one successful change (`'Password changed successfully'` then `SIGN_IN_AGAIN_MESSAGE`), and on failure renders an inline `Alert` plus a `toast.error` for the same error.
**Repro:** 1. As an admin, change a user's role while the server refuses it (e.g. 403). 2. `changeUserRole` sends no `skipErrorToast`; the response interceptor calls `toast.error(<localized code>: <detail>)`. 3. The mutation's `onError` calls `toast.error('Failed to update role')`. 4. Two distinct toasts appear for one refusal. 5. In `/profile/change-password`, one success renders both `'Password changed successfully'` and `SIGN_IN_AGAIN_MESSAGE`.
**Impact:** the admin cannot tell whether one action failed once or twice, and the two sentences can name different causes (generic handler text vs the server's code); support/QA screenshots become ambiguous. The change-password screen tells the user the same success twice.
**Root cause:** the single-owner error-surface policy is documented in `shared/api/axiosRequestConfig.ts` but not enforced; callers cannot observe whether the interceptor already fired, and there is no lint/type rule requiring one owner per request.
**Fix:** choose one owner per context. For admin mutations, either set `skipErrorToast: true` in `adminApi.ts` and keep the mutation's typed toast, or delete the mutation `toast.error` and let the interceptor speak; apply the same rule to `LogViewer`/`DashboardList` (opt out and render inline, or drop the inline duplicate). Collapse `ChangePasswordPage.onFormSubmit` to one success sentence and one failure surface.
**Verify:** new test needed: test_one_failure_raises_exactly_one_notice_per_surface
**Related:** FE-001, FE-002

**Evidence — notification sites and the log-viewer inline branch** *(supports: "callers re-notify; one success twice")*:
```text
frontend/src/features/users/ui/ChangePasswordPage.tsx:45:      toast.success('Password changed successfully')
frontend/src/features/users/ui/ChangePasswordPage.tsx:46:      toast.success(SIGN_IN_AGAIN_MESSAGE)
frontend/src/features/users/ui/ChangePasswordPage.tsx:51:      setError(message)
frontend/src/features/users/ui/ChangePasswordPage.tsx:52:      toast.error(message)
frontend/src/features/admin/ui/DashboardManagement.tsx:127:      toast.error(userMessage)
frontend/src/features/admin/ui/DashboardManagement.tsx:147:      toast.error(userMessage)
frontend/src/features/admin/ui/DashboardManagement.tsx:161:      toast.error(userMessage)
frontend/src/features/admin/ui/UserManagement.tsx:108:      toast.error('Failed to update role')
frontend/src/features/admin/ui/RegistrationRequests.tsx:104:      toast.error('Failed to approve request')
frontend/src/features/admin/ui/LogViewer.tsx:127:      {isError && (
frontend/src/features/admin/ui/LogViewer.tsx:129:          Failed to load logs: {error instanceof Error ? error.message : 'Unknown error'}
```

**Evidence — admin API never opts out of the interceptor toast** *(supports: "the interceptor also fires for the same request")*:
```text
$ git grep -n "skipErrorToast" -- frontend/src/features/admin/api/adminApi.ts frontend/src/features/admin/api/dashboardPackageApi.ts
(no matches)
```

#### FE-005 — [MEDIUM] An edit and an approval leave another cache serving the pre-mutation value

**Anchor:** `frontend/src/features/admin/ui/DashboardManagement.tsx::DashboardManagement.updateMutation`
**Anchor:** `frontend/src/features/admin/ui/RegistrationRequests.tsx::RegistrationRequests.approveMutation`
**Anchor:** `frontend/src/features/dashboards/api/dashboardApi.ts::useMyDashboards`
**Anchor:** `frontend/src/features/admin/ui/UserManagement.tsx::UserManagement`
**Disambiguator:** `ADMIN_DASHBOARDS_QUERY_KEY`
**Checked:** static
**Why this band:** MEDIUM — the server-owned value is replaced but a second cache still serves the old one for up to the global five-minute stale window; the effect is a stale label/membership, not wrong data or lost access, so not HIGH. Not LOW: it is a real post-mutation state the user can observe, and create/delete already invalidate the same cache, proving the requirement is known.
**Problem:** the admin dashboard create and delete handlers invalidate both `['admin','dashboards']` and `['dashboards','my']`; the edit handler invalidates only the admin list. A rename or description edit therefore leaves the regular "My Dashboards" list (and the cached detail key) describing the old value. Likewise `approveRequest` invalidates only `['admin','registration-requests']`; the approval provisions a user, but the User Management query `['admin','users']` is not invalidated, so switching to that tab within the stale window shows a list without the newly approved account.
**Repro:** 1. Open `/admin`, note a dashboard name, open `/dashboards` so `['dashboards','my']` is cached. 2. Within five minutes, edit that dashboard's name in `/admin`. 3. Return to `/dashboards`; the query is still fresh (`staleTime: 5 * 60 * 1000`), so no refetch runs and the old name renders. 4. Approve a registration request, then open the User Management tab within the same window; the new user is absent.
**Impact:** an administrator and any collaborating user see contradictory dashboard names across two screens, and an approved account appears not to exist; both erode trust in the admin flow and are indistinguishable from a failed operation.
**Root cause:** invalidation keys are hand-listed per handler instead of varying with the mutation's owned entities; `useInvalidateDashboard` exists for exactly this but the admin handlers do not use it.
**Fix:** in `DashboardManagement.updateMutation.onSuccess`, also invalidate `MY_DASHBOARDS_QUERY_KEY` and `['dashboards', id]`; in `RegistrationRequests.approveMutation.onSuccess`, also invalidate `['admin','users']`. Reuse the shared key factories rather than restating them.
**Verify:** new test needed: test_admin_dashboard_edit_and_registration_approval_invalidate_all_affected_caches
**Related:** FE-007

**Evidence — every `invalidateQueries` in the two handlers** *(supports: "edit and approve omit the second cache")*:
```text
frontend/src/features/admin/ui/DashboardManagement.tsx:115:      void queryClient.invalidateQueries({ queryKey: ADMIN_DASHBOARDS_QUERY_KEY })
frontend/src/features/admin/ui/DashboardManagement.tsx:117:      void queryClient.invalidateQueries({ queryKey: MY_DASHBOARDS_QUERY_KEY })
frontend/src/features/admin/ui/DashboardManagement.tsx:135:      void queryClient.invalidateQueries({ queryKey: ADMIN_DASHBOARDS_QUERY_KEY })
frontend/src/features/admin/ui/DashboardManagement.tsx:154:      void queryClient.invalidateQueries({ queryKey: ADMIN_DASHBOARDS_QUERY_KEY })
frontend/src/features/admin/ui/DashboardManagement.tsx:155:      void queryClient.invalidateQueries({ queryKey: MY_DASHBOARDS_QUERY_KEY })
frontend/src/features/admin/ui/RegistrationRequests.tsx:96:      void queryClient.invalidateQueries({ queryKey: ['admin', 'registration-requests'] })
frontend/src/features/admin/ui/RegistrationRequests.tsx:111:      void queryClient.invalidateQueries({ queryKey: ['admin', 'registration-requests'] })
```

#### FE-006 — [MEDIUM] A transient profile failure during boot clears the credential and signs a still-valid session out

**Anchor:** `frontend/src/features/auth/model/useAuth.ts::loadIdentity`
**Anchor:** `frontend/src/shared/auth/identity.ts::useAuthIdentity`
**Anchor:** `frontend/src/shared/components/ProtectedRoute.tsx::ProtectedRoute`
**Disambiguator:** `removeToken`
**Checked:** static
**Why this band:** MEDIUM — a valid server session is locally discarded on a transient fault, which is an operational fault with broad reach, but the httpOnly refresh cookie survives so one reload restores the session and no server state is changed; that recovery keeps it out of HIGH. It is not LOW: the user is ejected from a working session by an unrelated server error.
**Problem:** on boot the identity loader first performs a silent refresh (setting the access token) and then reads `/auth/me`. Its `catch` removes the token for every failure that is not an `AuthSessionSupersededError` and not aborted — including a 500, 502/503 and a network error. The global query retry is one attempt, so a fault that outlasts that single retry leaves `useAuthIdentity` reporting `user: null, isLoading: false`; `ProtectedRoute` then sees no `accessToken` and redirects to `/login`. Nothing distinguishes "the server says this credential is invalid" from "the profile read failed".
**Repro:** 1. In a production build, reload the page with a valid refresh cookie. 2. Let `POST /auth/refresh` succeed and `GET /auth/me` fail with 500 on both the first attempt and the single retry (or drop the connection for both). 3. Each `loadIdentity` catch calls `removeToken()` and rethrows. 4. `ProtectedRoute` renders `<Navigate to="/login">` even though the refresh cookie is valid; only a manual reload (or a fresh login) recovers.
**Impact:** a backend/database hiccup during deploys or a flaky network signs booting users out of a session the server still considers valid, and the user has no signal that a retry would work.
**Root cause:** the error handler treats all failures alike; only 401/403 after the refresh path settles should clear the credential, while 5xx/transport errors are retryable.
**Fix:** in `loadIdentity`'s catch, clear the token only when the failure is an authentication verdict (e.g. `extractApiError(error).code` is `AUTHENTICATION_FAILED`/`TOKEN_REVOKED`/`INVALID_TOKEN`, or the interceptor surfaced a 401); for other classes rethrow so React Query's retry/error state keeps the session and the next mount can refresh again.
**Verify:** new test needed: test_transient_profile_failure_does_not_clear_valid_session
**Related:** FE-002

**Evidence — `git grep -n "removeToken()" -- frontend/src/features/auth/model/useAuth.ts`** *(supports: "every catch clears the credential")*:
```text
frontend/src/features/auth/model/useAuth.ts:57:      removeToken()
frontend/src/features/auth/model/useAuth.ts:105:        removeToken()
frontend/src/features/auth/model/useAuth.ts:126:          removeToken()
```

**Evidence — the boot branch (static excerpt)** *(supports: "the refresh succeeded before the profile read failed")*:
```text
const token = getToken()
if (!token) {
  const refreshed = await apiRefreshToken(revision)
  requireCurrent()
  setToken(refreshed.access_token)
}
const profile = await apiGetProfile(revision, signal)
...
} catch (error) {
  if (!signal.aborted && isAuthenticatedSessionCurrent(revision) && !(error instanceof AuthSessionSupersededError)) {
    removeToken()
  }
  throw error
}
```

#### FE-007 — [MEDIUM] Hand-declared response mirrors are never compared with the generated contract they duplicate

**Anchor:** `frontend/src/shared/types/api.types.ts::UserProfile`
**Anchor:** `frontend/src/shared/types/api.types.ts::ProcessingStatusResponse`
**Anchor:** `frontend/src/shared/types/api.types.ts::UploadResponse`
**Anchor:** `frontend/src/shared/api/generated/api.ts::components`
**Disambiguator:** `force_password_change`
**Checked:** static
**Why this band:** MEDIUM — the boundary inventory is hand-declared for most endpoints and nothing compares it with the generated projection, so a served shape and a declared shape may differ with nothing to notice; there is no current break, which keeps it out of HIGH. This is the taxonomy's "a response shape declared by hand that the server may not serve".
**Problem:** `npm run generate` produces `shared/api/generated/api.ts` from `openapi.json`, and `npm run check` proves that file is current, but the application reads most responses through a second, independently maintained set of interfaces in `shared/types/api.types.ts`. Only `ingestionBatch.types.ts`, `managedDashboard.types.ts` and `managedDashboardApi.ts` derive selected fields from `components['schemas'][...]`; the rest are restated. Two tiers of the same wire shape can drift without `tsc` noticing, because the hand-written interface never references the generated one. The divergence already visible in the tree is concrete: generated `UserRead` serves required `is_active: boolean` and optional `updated_at`, while hand-written `UserProfile` declares neither; generated `UploadResponse.status` is the `ProcessingStatus` union while the hand-written one widens it to `string`. Neither difference fails a build or a test.
**Repro:** 1. `npm --prefix frontend run check` confirms `generated/api.ts` matches `openapi.json`. 2. Remove a field from a backend response model and regenerate. 3. The generated interface changes; `shared/types/api.types.ts` does not; `tsc -b` still succeeds. 4. The application reads the removed field as `undefined` at runtime. No test in `frontend/src/**/__tests__` compares the hand-written set to the generated one.
**Impact:** a backend field rename or removal reaches users as `undefined` (blank table cells, `undefined` in "Showing N of M" lines, a thrown `formatDate`) rather than a compile failure; the maintainer cannot rely on the type gate to catch wire drift, and readers cannot tell which of the two declarations is authoritative.
**Root cause:** two declarations of one wire contract, one generated and one hand-maintained, with a check only for the generated half and no assignability assertion across them.
**Fix:** derive each hand-written response type from `components['schemas'][...]` (as `BatchStatus` already derives its timing fields), or add a compile-time compatibility assertion (`type _ = Assert<MutualAssignable<UserProfile, components['schemas']['UserRead']>>`) plus a test that iterates the generated schemas and fails on an unaccounted hand-written twin.
**Verify:** new test needed: test_hand_declared_wire_types_match_generated_contract
**Related:** FE-003, FE-005

**Evidence — the generated `UserRead` vs the hand-declared `UserProfile`** *(supports: "two declarations of one shape; `is_active`/`updated_at` missing from the mirror")*:
```text
frontend/src/shared/api/generated/api.ts:3886:    UserRead: {
frontend/src/shared/api/generated/api.ts:3891:      created_at: string;
frontend/src/shared/api/generated/api.ts:3896:      display_name: string;
frontend/src/shared/api/generated/api.ts:3901:      email: string;
frontend/src/shared/api/generated/api.ts:3906:      force_password_change?: boolean;
frontend/src/shared/api/generated/api.ts:3911:      id: string;
frontend/src/shared/api/generated/api.ts:3913:      is_active: boolean;
frontend/src/shared/api/generated/api.ts:3914:      role: components["schemas"]["UserRole"];
frontend/src/shared/api/generated/api.ts:3916:      updated_at?: string | null;

frontend/src/shared/types/api.types.ts:48:export interface UserProfile {
frontend/src/shared/types/api.types.ts:49:  id: string
frontend/src/shared/types/api.types.ts:50:  email: string
frontend/src/shared/types/api.types.ts:51:  role: UserRole
frontend/src/shared/types/api.types.ts:52:  display_name: string
frontend/src/shared/types/api.types.ts:53:  created_at: string
frontend/src/shared/types/api.types.ts:54:  force_password_change: boolean
frontend/src/shared/types/api.types.ts:55:}
```

**Evidence — the contract check covers only the generated file** *(supports: "`npm run check` cannot see the hand-written mirror")*:
```text
$ npm --prefix frontend run check
Generated API contract is current: .../frontend/src/shared/api/generated/api.ts
Generated API contract is current: .../frontend/src/shared/api/generated/constraints.ts
```

#### FE-009 — [MEDIUM] The registration domain rule is case-sensitive and restates a server-configurable list

**Anchor:** `frontend/src/shared/types/formSchemas.ts::registerSchema`
**Anchor:** `frontend/src/shared/types/formSchemas.ts::BLOCKED_DOMAINS`
**Anchor:** `src/mkobi/config.py::EmailSettings`
**Anchor:** `src/mkobi/services/auth_service.py::AuthService.register_request`
**Disambiguator:** `BLOCKED_DOMAINS`
**Checked:** ran
**Why this band:** MEDIUM — a field the client accepts is refused by the server today (case-only difference), and the client copy silently diverges when the operator changes the server-owned list; there is no data loss, and the server remains authoritative, so not HIGH.
**Problem:** the client's `registerSchema` compares the raw domain segment against a hardcoded two-entry list with `Array.includes`, which is case-sensitive. The backend lowercases the domain before consulting `EmailSettings.blocked_domains`, which is configuration (default `["tempmail.com", "throwaway.email"]`), not a fixed constant. `user@TempMail.com` therefore passes client validation and is refused by the server; conversely, changing `blocked_domains` in deployment changes the server's rule but not the client's, so the form accepts a domain the server will reject (or refuses one it would accept).
**Repro:** 1. Evaluate the client predicate with `user@TempMail.com`: `BLOCKED_DOMAINS.includes('TempMail.com')` is `false`, so the schema accepts. 2. The server computes `'TempMail.com'.lower()` → `tempmail.com` and refuses with the generic 422. 3. Set `EMAIL__BLOCKED_DOMAINS` to another domain; the client still allows it and the server refuses.
**Impact:** a user with a mixed-case blocked domain gets past the form, then receives an opaque rejection after submission; an operator who tunes the blocklist finds the client's promise (a friendly inline error) no longer matches the server's decision.
**Root cause:** a server-owned, deployment-configurable value is copied into the client as a literal and compared with different case semantics.
**Fix:** compare `domain.toLowerCase()` on the client and source the list from a published contract value (or drop the client-side duplicate and let the server's 422 carry the decision); at minimum make the predicate case-insensitive. The one-home question for the list itself is phase 08's.
**Verify:** new test needed: test_registration_domain_rule_matches_server_case_semantics
**Related:** FE-007

**Evidence — case divergence reproduced** *(supports: "the client accepts what the server refuses")*:
```text
$ node -e "const BLOCKED=['tempmail.com','throwaway.email']; const email='user@TempMail.com'; const domain=email.split('@')[1]; console.log('client accepts:', !BLOCKED.includes(domain), '(domain='+domain+')'); console.log('server lowercases to:', domain.toLowerCase(), '-> blocked:', BLOCKED.includes(domain.toLowerCase()));"
client accepts: true (domain=TempMail.com)
server lowercases to: tempmail.com -> blocked: true
```

**Evidence — the two rule sets** *(supports: "literal on the client, configuration on the server")*:
```text
frontend/src/shared/types/formSchemas.ts:8:const BLOCKED_DOMAINS = ['tempmail.com', 'throwaway.email']
frontend/src/shared/types/formSchemas.ts:123:    return domain && !BLOCKED_DOMAINS.includes(domain)

src/mkobi/config.py:1454:    blocked_domains: list[str] = Field(
src/mkobi/config.py:1455:        default=["tempmail.com", "throwaway.email"],
src/mkobi/services/auth_service.py:331:        email_domain = email.split('@')[1].lower()
```

#### FE-010 — [MEDIUM] A failed background refresh is presented three different ways; one surface hides good data, one mixes it with an error

**Anchor:** `frontend/src/features/dashboards/ui/DashboardList.tsx::DashboardList`
**Anchor:** `frontend/src/features/admin/ui/LogViewer.tsx::LogViewer`
**Anchor:** `frontend/src/features/users/ui/UserProfile.tsx::UserProfile`
**Anchor:** `frontend/src/features/dashboards/ui/UnmanagedDashboardView.tsx::UnmanagedDashboardView`
**Disambiguator:** `if (error)`
**Checked:** static
**Why this band:** MEDIUM — a failure class is rendered inconsistently without a data-correctness effect; the dashboard view already defines the correct pattern (keep data, mark it stale), while the list and profile discard it and the log viewer shows an unmarked stale frame beside a fresh error. This is the taxonomy's "a stale frame left beside a fresh error" and its converse; not HIGH because it changes no value and loses no server state.
**Problem:** React Query retains the last good `data` when a background refetch fails. `UnmanagedDashboardView` handles that deliberately: it marks the retained data stale (`STALE_DATA_MESSAGE`, suppression of the failure Alert). The other list surfaces do not share one rule: `DashboardList` and `UserProfile` check `if (error)` first and replace the whole view with a bare `Alert`, hiding data the user was legitimately looking at; `LogViewer` renders `isError && <Alert>Failed to load logs: {error.message}</Alert>` above a grid still populated from the retained `logs`, so a failure notice appears beside data that looks current, with no staleness marker.
**Repro:** 1. Load `/dashboards` (or `/profile`, or `/admin` logs) so the query succeeds. 2. Wait past `staleTime` and refocus the window (or trigger a refetch) with the request failing once. 3. `DashboardList`/`UserProfile` show only the error, losing the last list/profile; `LogViewer` shows the error above the retained rows. 4. `UnmanagedDashboardView`, by contrast, shows the retained charts with a stale warning.
**Impact:** on a transient backend error the user loses a screen they were reading, and on the logs screen sees an error and apparently current rows at the same time, which makes it impossible to know whether the rows describe the request that failed.
**Root cause:** each surface implements its own error/stale rendering instead of one shared policy; the dashboard view's correct pattern was not extracted.
**Fix:** extract the dashboard view's retained-data rule into a shared query-state component (or hook) and use it in `DashboardList`, `UserProfile` and `LogViewer`: when `data` exists and a refetch fails, keep the data and show a staleness marker; show the bare failure only when no data exists.
**Verify:** new test needed: test_failed_refetch_keeps_last_good_data_with_stale_marker_on_all_lists
**Related:** FE-004

**Evidence — three different error branches** *(supports: "no shared rule")*:
```text
frontend/src/features/dashboards/ui/DashboardList.tsx:22:  if (error) {
frontend/src/features/dashboards/ui/DashboardList.tsx:24:      <Alert severity="error" sx={{ m: 2 }}>
frontend/src/features/dashboards/ui/DashboardList.tsx:25:        Failed to load dashboards. Please try again.

frontend/src/features/users/ui/UserProfile.tsx:65:  if (error) {
frontend/src/features/users/ui/UserProfile.tsx:68:        <Alert severity="error">Failed to load profile</Alert>

frontend/src/features/admin/ui/LogViewer.tsx:127:      {isError && (
frontend/src/features/admin/ui/LogViewer.tsx:129:          Failed to load logs: {error instanceof Error ? error.message : 'Unknown error'}

frontend/src/features/dashboards/ui/UnmanagedDashboardView.tsx:206:  // P13: a failed *background* refetch of a query that already succeeded keeps
frontend/src/features/dashboards/ui/UnmanagedDashboardView.tsx:208:  // this). That retained data is shown, marked out of date, instead of being
frontend/src/features/dashboards/ui/UnmanagedDashboardView.tsx:275:          {isStale && (
frontend/src/features/dashboards/ui/UnmanagedDashboardView.tsx:277:              {STALE_DATA_MESSAGE.replace('{time}', formatDateTime(new Date(dataUpdatedAt)))}
```

#### FE-008 — [LOW] The only path into a dashboard is a mouse row click; no keyboard-activatable control opens it

**Anchor:** `frontend/src/features/dashboards/ui/DashboardList.tsx::DashboardList`
**Anchor:** `frontend/src/app/routes.tsx::AppRoutes`
**Disambiguator:** `onRowClick`
**Checked:** static
**Why this band:** LOW — an interactive surface exposes a weaker path than the platform beneath it (DataGrid rows are focusable but `onRowClick` is not triggered by Enter), and the primary content is otherwise reachable by typing a URL; no data is wrong. Not MEDIUM: nothing is exposed or lost, and no other control depends on this pointer path.
**Problem:** `/dashboards` renders a `DataGrid` whose only navigation affordance is `onRowClick`. The dashboard name is plain text, not a `Link` or `Button`. A keyboard-only user can focus a row but cannot activate it, so the dashboard detail is unreachable without a pointer or a typed address.
**Repro:** 1. Load `/dashboards` with at least one row. 2. Tab to the grid and to a row. 3. Press Enter/Space. 4. No navigation occurs; `onRowClick` fires only for a pointer click.
**Impact:** keyboard and switch-device users cannot open any dashboard from the list, which is the product's main entry surface.
**Root cause:** navigation was attached to a row event instead of to a focusable control inside the row.
**Fix:** render the name cell as a router `Link` (or an MUI `ButtonBase`) with the same destination, keeping `onRowClick` as an optional convenience; add the destination to the row's accessible name.
**Verify:** new test needed: test_dashboard_list_row_is_reachable_by_keyboard
**Related:** —

**Evidence — the sole `onRowClick` in the list** *(supports: "no link/button opens a dashboard")*:
```text
frontend/src/features/dashboards/ui/DashboardList.tsx:94:        onRowClick={(params: { row: DashboardSummary }) =>
frontend/src/features/dashboards/ui/DashboardList.tsx:95:          void navigate(`/dashboard/${params.row.id}`)
```

#### FE-011 — [LOW] The authentication flow document states login and force-redirect behaviour the code does not implement

**Anchor:** `docs/07-frontend/auth-flow.md::"password min 6 characters"`
**Anchor:** `docs/07-frontend/auth-flow.md::"window.location.href"`
**Anchor:** `docs/07-frontend/auth-flow.md::"interceptor shows a toast"`
**Anchor:** `docs/07-frontend/frontend-security.md::"window.location.href"`
**Disambiguator:** `loginSchema`
**Checked:** static
**Why this band:** LOW — three false statements in one document; the code choices are defensible (a shorter login minimum and a client-side navigate that preserves the in-memory credential), so the maintainable direction is to correct the document, not the code. No runtime behaviour is wrong because of the text; verification instructions and future agents are.
**Problem:** `auth-flow.md` says the login form validates "password min 6 characters" while `loginSchema` requires only `min(1)` (the backend enforces the real policy on account creation/change); it says the force-password-change redirect uses `window.location.href`, with `frontend-security.md` explaining why, while `useAuth` calls React Router's `navigate`; and it says a login `503` produces an interceptor toast, while the interceptor excludes every `/auth/login` request from toasting, so the login form's own branch is the only surface (and it shows the transport text — FE-002).
**Repro:** 1. `git grep -n "password min 6 characters\|window.location.href\|interceptor shows a toast" -- docs/07-frontend`. 2. Compare with `loginSchema` (`password: z.string().min(1, …)`), `useAuth` (`void navigate('/profile/change-password?force=true')`), and `axiosInstance` (`!isExactPost(config, '/auth/login')` in the toast condition). 3. All three disagree with the document.
**Impact:** a QA/agent following the document tests a login minimum the form does not enforce, expects a full reload that does not happen (and would discard the token if it did), and looks for a toast that cannot appear on the login route.
**Root cause:** the document describes an earlier implementation and was not updated when the behaviour changed.
**Fix:** update `auth-flow.md` and `frontend-security.md` to state the actual rules: login validates non-empty; the force redirect is a client-side navigation; login failures are surfaced by `LoginForm`, not the interceptor.
**Verify:** new test needed: none (documentation); a docs-consistency check could assert these three quotes against `loginSchema`/`useAuth`/`axiosInstance`.
**Related:** FE-002

**Evidence — document vs code** *(supports: "all three statements are false in this tree")*:
```text
docs/07-frontend/auth-flow.md:94:2. Form is validated via Zod (`loginSchema`): email format, password min 6 characters.
docs/07-frontend/auth-flow.md:98:6. On failure (`503`): ... The interceptor shows a toast ...
docs/07-frontend/auth-flow.md:267:3. If `true`: redirects via `window.location.href` to `/profile/change-password?force=true`.
docs/07-frontend/frontend-security.md:192:... redirects via `window.location.href` ...

frontend/src/shared/types/formSchemas.ts:114:  password: z.string().min(1, { error: 'Password is required' }),
frontend/src/features/auth/model/useAuth.ts:84:      void navigate('/profile/change-password?force=true')
frontend/src/shared/api/axiosInstance.ts:128:    if (status && status !== 429 && !config?.skipErrorToast && !isExactPost(config, '/auth/login')) {
```

## Distribution

| Severity | Count | IDs |
|---|---|---|
| CRITICAL | 0 | — |
| HIGH | 0 | — |
| MEDIUM | 9 | FE-001, FE-002, FE-003, FE-004, FE-005, FE-006, FE-007, FE-009, FE-010 |
| LOW | 2 | FE-008, FE-011 |

**By audit block:** Block 1 (slice boundaries) → FE-003; the one enforced direction (shared must not import features/app) passes, and the sibling direction it does not cover is the finding. Block 2 (server-derived values) → FE-005; the upload/managed invalidation seams are otherwise present and use shared key factories, and the dashboard view's retained-data rule is the correct pattern FE-010 asks to generalise. Block 3 (request path) → no finding: every call leaves through the single `axiosInstance`, the base location is declared once in `shared/config/env.ts` and its default is cross-checked against `src/mkobi/app.py::API_PREFIX`, and the only side channel (`/client-errors`) uses the same client with the interceptor's own opt-outs. Block 4 (session continuity) → FE-006; the production/dev credential-storage split matches both its own comment and `docs/07-frontend/frontend-security.md`, and the client parses only `exp` (used to omit, never to authorize), so no privilege claim is trusted client-side. Block 5 (declared build-time contract) → FE-001's registration half; `VITE_API_URL` has a production consumer and a parity test, and the dev/prod storage split is documented and intentional. Block 6 (failure surfacing) → FE-001, FE-002, FE-004, FE-010; every error class reaches some surface (none is wholly silent), but ownership and multiplicity are wrong. Block 7 (absent/partial/malformed data) → FE-010; empty and absent responses are otherwise distinguished (`NO_CHARTS_MESSAGE`, the registration "no rows" overlay, the dashboard list's info alert). Block 8 (form rules) → FE-009; the dashboard name regex, the 200-code-point description bound, the generated password policy and the `view|edit|admin` permission enum each match the backend. Block 9 (interactive semantics) → FE-008; both dropzones carry a role, a name and a keyboard handler, the header menu and icon buttons carry `aria-label`s, and the composed dialogs inherit MUI's focus restore. Block 10 (type width) → FE-007; the boundary inventory is hand-declared for most endpoints, with only the ingestion/managed contracts derived from the generated projection. Block 11 (reachability) → FE-003's barrel and FE-011's documentation; every route in `app/routes.tsx` has a reaching control except the pointer-only dashboard row, which is FE-008, and the inspection modules are reached by the documented `frontend/scripts/*.mjs` tooling.

## Cross-Finding Analysis

- **One owner too few in the error vocabulary.** FE-001, FE-002 and FE-004 are three faces of one gap: the interceptor declares itself the single owner of failure wording, yet three feature vocabularies are never loaded, the login surface reads the transport `Error.message` instead, and callers toast again on top of the interceptor. Fix FE-001 first: loading the maps is a prerequisite for the login fix and for a single-owner policy.
- **Declarations not connected to the running graph.** FE-003 (a public surface nobody imports), FE-007 (a generated contract nobody compares against), FE-008 (a row that is not a control) and FE-011 (documents describing an implementation that moved) share a shape: an artefact declares a property and no executable edge or test connects it to the shipped behaviour. The same test style that closed the shared→features boundary could close all four.
- **Server authority the client does not retire.** FE-005 (a mutation leaves a second cache serving the old value) and FE-006 (a transient fault discards a server-valid session) are the two directions of the same question: what event retires the client's belief. In FE-005 the event happened and the cache was not told; in FE-006 no authoritative event happened and the client cleared anyway.
- **Two rule sets with different comparison semantics.** FE-009 is the input-rule twin of FE-007: the server owns a value, the client restates it, and the two compare it differently (case-sensitive vs case-insensitive), so the edges disagree even where the literals match.

## Fix Order

- **Dependencies:** FE-001 before FE-002 (the login surface cannot use an auth vocabulary that is not in the bundle) and before FE-004's optional single-owner cleanup. FE-007 before FE-009 if the blocklist is moved into a generated published value. FE-005 and FE-006 are independent of everything else and can land first.
- **Merge candidates:** FE-001 + FE-002 + FE-004 share the error-surface-ownership root; one change can make each feature map reachable, make the login form consult it, and establish one notice per occurrence. FE-003 + FE-007 share "declaration without an executable edge" and could ship one boundary/parity test file. FE-005 + FE-010 both concern query-state ownership and can reuse one invalidation/state helper.
- **Conflicting evidence:** None. FE-004's "callers re-toast" and `authApi.ts`'s deliberate `skipErrorToast: true` for the login/refresh writers are compatible: the writers already opt out, the admin/query surfaces do not, which is exactly the inconsistency filed.
- **Cross-phase conflicts:** the memory-held access token and its XSS trade-off are phase 15's (`docs/07-frontend/frontend-security.md` already states the split); the server gate behind `/admin` is phase 12's; the RFC 9457 status/retry contract FE-002 consumes is phase 07's; the single-home status of `BLOCKED_DOMAINS` and the unused `API_URL_ENV_VAR` export is phase 08's. None is re-filed here; only the client-visible consequence is recorded.
- **Rollout risk:** FE-001/FE-002 — the three currently-unloaded feature vocabularies will start resolving their sentences where the shared fallback was used, and the login error text changes from an HTTP status to a reason; the shipped `authFlow.test.tsx` asserts only client-side validation text and does not pin the transport string, so it must stay green. FE-003 — migrating imports to the barrel must keep `ManagedBatchUploadModal` and the controller identity intact; `features/dashboards/__tests__/managedDashboardActions.test.tsx` and `useManagedBatchLane.test.tsx` import internals directly and will need updating with the migration. FE-004 — removing a caller toast changes call counts that `DashboardManagement.test.tsx` asserts only by `toHaveBeenCalledWith`, not by count; verify the intended owner before deleting either call. FE-005 — adding invalidations can make an existing `invalidated` assertion see an extra key; the assertions are `toContainEqual`, so extra keys are tolerated. FE-006 — keeping the session on a transient failure means a truly invalid credential must still be cleared by the 401 path; `ChangePasswordPage.test.tsx`'s "does not clear the token when the change fails" and `authApi.test.ts` 401 cases pin that. FE-007 — deriving types may surface real drift at compile time (for example `is_active`/`updated_at`), so land it with the UI change that consumes or ignores those fields. FE-008 — the row becomes a link inside a grid; `DashboardView.test.tsx`/`DashboardList` interaction tests that click the row must remain green. FE-009 — making the comparison case-insensitive changes which mixed-case addresses the form refuses; the blocked-domain test at `authFlow.test.tsx` uses lowercase and must stay green. FE-010 — keeping data on a failed refetch changes the rendered DOM for error cases; `aggregated-stale-data.test.tsx` is the pattern to copy. FE-011 — documentation only.

## Appendices

### Appendix A — the gates that were run

```text
$ npm --prefix frontend run lint
> eslint .
(no output; exit 0)

$ npm --prefix frontend run check
> node scripts/generate-api-types.mjs --check
Generated API contract is current: .../frontend/src/shared/api/generated/api.ts
Generated API contract is current: .../frontend/src/shared/api/generated/constraints.ts

$ npm --prefix frontend run build
> tsc -b && vite build
transforming...✓ 2190 modules transformed.
...
✓ built in 3.84s
(!) Some chunks are larger than 500 kB after minification. ...
```
*(supports: "the tree builds, lints and holds a current generated contract; the findings are not caught by these gates")*

### Appendix B — shipped-bundle probe behind FE-001

```text
$ node --input-type=module -e "import {readdirSync,readFileSync} from 'node:fs'; ...scan frontend/dist/assets/*.js..."
auth       (absent)
dashboards (absent)
users      (absent)
admin      AdminPanel-D1aL8V-2.js
upload     UploadModal-Blxg0dua.js
```
*(supports: "three feature maps are not in the production module graph; two are")*

### Appendix C — the axios probe behind FE-002

```text
$ node --input-type=module -e "import axios from 'axios'; ...adapter rejects 401 with RFC 9457 body..."
isError: true
message shown by LoginForm: Request failed with status code 401
server detail available at response.data.detail: Invalid credentials
server code available at response.data.code: AUTHENTICATION_FAILED
```
*(supports: "the form's only branch renders the transport sentence, not the served reason")*

### Appendix D — limits of this report, and deferrals with owners

- **No browser, devtools or assistive-technology run.** FE-008 is reasoned from the composed `DataGrid` (`onRowClick` only, the name cell is plain text); no focus trace was recorded. MUI's own focus-return and `aria-label` behaviour is taken as the platform baseline the code inherits, not re-verified.
- **No Docker stack was started**, so no live server response, login, cache state or route transition was exercised. Every `static` finding rests on the cited code; the three `ran` findings (FE-001, FE-002, FE-009) rest on the production bundle and two direct reproductions, and FE-002's reproduction uses the installed axios adapter, not the live server.
- **Recorded, not filed:** `shared/config/env.ts::API_URL_ENV_VAR` is exported with no consumer anywhere (`git grep` returns only its declaration); this is a dead declaration whose single-home status is phase 08's, and it changes no behaviour. `features/admin/ui/LogViewer.tsx` carries `{/* TODO: Load dashboards for filter */}`, so the dashboard filter offers only "All" — a recorded, known product gap rather than a new finding, and it is phase 08/11 debt that predates this pass. The production bundle's oversized plotly/pdfmake chunks (9.3 MB and 0.77 MB pre-gzip) are a latency concern owned by phase 11, not a client-tier correctness finding.
- **Deferred to their owners:** credential-storage acceptability (phase 15, block 4's caveat); the server-side access decision reflected by `/admin` (phase 12); the inbound status/refusal/retry contract FE-002 and FE-010 render (phase 07); fixed-value homes for the blocklist and the unused environment-name export (phase 08); test-suite adequacy for these surfaces (phase 09).
