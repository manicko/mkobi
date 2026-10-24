---
phase: 04-authentication
source_plan: .ai/audit/99-validation/04-authentication-validated-findings.md
source_head: eba2348
verified_head: 0a08b7e
verified_at: 2026-10-24
author: auditor
authority: overrides every stale line anchor in the source plan
---

# `{code_context}` — Phase 04: Authentication (Step 0)

> Authoritative code context for phase-04 remediation. Where the source plan disagrees, **this report wins**.

## HEAD Identity

| Field | Value |
|---|---|
| **Commit SHA** | `0a08b7e` (branch `feat/react`) |
| **Date verified** | 2026-10-24 |
| **Source plan** | `.ai/audit/99-validation/04-authentication-validated-findings.md` |
| **Diff since validation baseline (`eba2348`)** | Only docs (`123d434`, `17dc584`) and `core/redis_client.py` + its test (`0a08b7e`). **No auth-surface production code changed.** |

## Per-Finding Table

| ID | Band | Still present? | Definition (one line) | Current anchor (symbols) |
|---|---|---|---|---|
| **AUTH-101** | MEDIUM | **present** | Wrong current password → `401 AUTHENTICATION_FAILED`; the SPA interceptor turns 401 into a refresh-and-replay loop ending in sign-out. | `api/routes/auth.py::change_password` (ValueError→AUTHENTICATION_FAILED); `frontend/src/shared/api/axiosInstance.ts` interceptor; `ChangePasswordPage.tsx` |
| **AUTH-102** | HIGH | **present** | Committed password change whose revocation write faults → 500, and every other session of that user survives; `revoke_all_user_tokens` is outside the handler's `try`. | `api/routes/auth.py::change_password`; `core/security.py::revoke_all_user_tokens`; admin siblings in `api/routes/admin.py` (`deactivate`, `reset_password_admin`) |
| **AUTH-103** | MEDIUM | **present** | Access gate answers 404 (`USER_NOT_FOUND`) for a deleted user; refresh gate answers 401 for the same condition. | `api/deps.py::get_current_user_dependency`; `api/routes/auth.py` refresh route |
| **AUTH-104** | MEDIUM | **present** | Successful password change leaves pre-change token; next request signs the user out with "session expired" (the outcome `P6` explicitly rejected). | `ChangePasswordPage.tsx` success path; `useAuth`; `authApi.logoutClient`; `.ai/plans/decisions/ADJUDICATED-...-rulings.md` `P6` |
| **AUTH-105** | LOW | **present** | No production path emits `TOKEN_EXPIRED`; the gate's `ExpiredSignatureError` arm is unreachable. | `core/security.py::decode_token`; `api/deps.py` gate arm; `TOKEN_EXPIRED` orphan surface (backend enums/exceptions, frontend enums/errorMessages/errorHandler, docs) |
| **AUTH-106** | LOW | **present (5 dead, not 6)** | `AuthService` methods with no production caller. **CORRECTED: exactly 5 dead** — `authenticate_user`, `refresh_token`, `verify_token`, `validate_refresh_token`, `get_user_by_email`. `get_user_by_id` IS live (`deps.py`). | `services/auth_service.py`; `interfaces/service_interfaces.py::IAuthService`; `tests/test_auth_service.py` |
| **AUTH-107** | LOW | **present** | `register_request` takes its rate-limit Redis client from a module call, bypassing the DI dependency the other two auth sites use. | `api/routes/auth.py::register_request`; `api/deps.py::get_redis_client_dependency`; `tests/conftest.py` module patch |
| **AUTH-108** | LOW | **present** | Doc says the production default credentials are `admin`/`admin`; the shipped default password is `CHANGE_ME_ADMIN_PASSWORD`. | `docs/01-auth/auth-api.md`; `config.py::Settings.admin_username/admin_password` |
| **AUTH-109** | — | **MOOT** | Rejected as filed; its `require_role_dependency` no longer exists (refactored to `require_admin_role`/`require_editor_role`, correctly annotated). Re-typed to phase 12 (VAL-04-004). | n/a — do not remediate here |
| **VAL-04-001** | CRITICAL (report) / MEDIUM (system) | **present** | Login timing oracle: the "dummy" bcrypt placeholder is an invalid salt, so the non-existent-email path returns in ~1.8 ms vs ~196 ms for a real verification (~109×). | `services/auth_service.py::login_user` (dummy bcrypt); `core/security.py::verify_password` |
| **VAL-04-003** | LOW (report) | **present** | `deps.py`'s non-bearer scheme arm is unreachable (`HTTPBearer()` rejects upstream); also falsifies an "no HTTPException" Appendix C claim. | `api/deps.py` `security = HTTPBearer()` + `get_token_from_header` |
| **VAL-04-002 / VAL-04-004** | LOW (report) | report-only | No system defect / re-typed to phase 12. | n/a |

## Per-Roadmap-Step Verification

| Step | Items | Accurate? | Executable? |
|---|---|---|---|
| **1** | AUTH-101, AUTH-103, AUTH-104 (+ VAL-04-001 fix-or-residual) | Yes | Yes. `D9` blocker is not real (`test_password_change_mismatch_returns_422` pins the confirmation mismatch). |
| **2** | AUTH-102 | Yes | Yes, once the faulting-**write** test case is added to `tests/test_revocation_store_outage.py`. |
| **3** | AUTH-106 (5 not 6), AUTH-107 | Yes (with the count correction) | Yes. AUTH-109 leaves this step. |
| **4** | AUTH-105, AUTH-108 | Yes | Yes. Retiring `TOKEN_EXPIRED` touches the frontend enum + tests + docs. |

## Discrepancies & Risks

1. **AUTH-109 is moot** — `require_role_dependency` was refactored into `require_admin_role`/`require_editor_role` with correct annotations. Do not remediate AUTH-109 in phase 04.
2. **AUTH-106 count corrected** — 5 dead methods, not 6; `get_user_by_id` is live at `deps.py`. Retirement must not delete it.
3. **VAL-04-001 placeholder line drifted** (~9 lines); the code is the same. The timing oracle is real and reproduced (~109×).
4. **No frontend test exists for the password-change flow** — the AUTH-104 fix has no test guard; add one during remediation.
5. **VAL-04-003 HTTPBearer** raises `HTTPException(401)`, not 400 (report error); the non-bearer arm is dead either way.

## Blocking Owner Questions (resolved to recommended option)

| # | Finding | Question | **Selected (recommended)** |
|---|---|---|---|
| 1 | VAL-04-001 | Fix the timing oracle or accept residual | **Fix** — replace the placeholder with a valid precomputed cost-12 bcrypt hash so both paths cost the same. |
| 2 | AUTH-105 | Retire `TOKEN_EXPIRED` or make the arm reachable | **Retire** — delete the dead arm + the orphaned `TOKEN_EXPIRED` surface; no behaviour change. |
| 3 | AUTH-106 | Retire the dead service methods or wire them | **Retire the 5 truly-dead methods** (keep live `get_user_by_id`); update the interface + tests. |
| 4 | AUTH-104 | Implement `P6` messaging or accept residual | **Implement** — call `logoutClient()` on success and show an explicit "sign in again" message instead of the session-expired toast. |
| 5 | AUTH-102 | Extend the outage test with a write fault | **Yes** — add the faulting-write case before the fix. |

## Test-Coverage Notes

| ID | Test file | Current coverage | Required change |
|---|---|---|---|
| AUTH-101 | `tests/test_auth_api.py` | confirmation mismatch → 422 only | add wrong-current-password → 422/403 (not 401) |
| AUTH-102 | `tests/test_revocation_store_outage.py` | read faults only | add faulting-write case; assert 503 |
| AUTH-103 | `tests/test_auth.py` | refresh 401 only | add access-gate 401 for deleted user |
| AUTH-104 | — | none | add a frontend test for the success-path logout+message |
| AUTH-105 | `tests/test_auth_service.py` | `verify_token` expired | remove with the retirement |
| AUTH-106 | `tests/test_auth_service.py` | 11 tests on the dead methods | delete with the methods |
| AUTH-107 | `tests/test_rate_limiting.py` | passes via module patch | assert the DI path works after the change |
| AUTH-108 | — | none | doc-only |
| VAL-04-001 | — | none | add a timing-oracle regression guard |

## Semantic Anchors

- **AUTH-101**: `api/routes/auth.py::change_password`; `frontend/.../axiosInstance.ts`; `ChangePasswordPage.tsx`; `docs/01-auth/auth-api.md` 401 row.
- **AUTH-102**: `api/routes/auth.py::change_password`; `core/security.py::revoke_all_user_tokens`; `api/routes/admin.py` siblings; `tests/test_revocation_store_outage.py`.
- **AUTH-103**: `api/deps.py::get_current_user_dependency`; `api/routes/auth.py` refresh route; `tests/test_auth.py`.
- **AUTH-104**: `ChangePasswordPage.tsx`; `authApi.ts::logoutClient`; `useAuth.ts`; `P6` ruling.
- **AUTH-105**: `core/security.py::decode_token`; `api/deps.py` gate arm; `TOKEN_EXPIRED` surfaces.
- **AUTH-106**: `AuthService` (5 methods); `IAuthService`; `tests/test_auth_service.py`.
- **AUTH-107**: `api/routes/auth.py::register_request`; `api/deps.py::get_redis_client_dependency`.
- **AUTH-108**: `docs/01-auth/auth-api.md`; `config.py` admin defaults.
- **VAL-04-001**: `AuthService.login_user` (dummy bcrypt); `core/security.py::verify_password`.
- **VAL-04-003**: `api/deps.py` `HTTPBearer` + `get_token_from_header`.
