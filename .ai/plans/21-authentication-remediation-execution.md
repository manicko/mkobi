---
audit_phase: 04-authentication
source_plan: .ai/audit/99-validation/04-authentication-validated-findings.md
code_context: .ai/plans/_code-context/21-authentication-code-context.md
code_context_authority: verified at HEAD 0a08b7e; overrides every stale line anchor in the source plan
source_head: eba2348
findings_discharged: AUTH-101 … AUTH-108 (8 surviving) + VAL-04-001, VAL-04-003
blocks: 4
status: complete
outcome: PASS (final validator, 2026-10-24)
---

# Phase 04 — Authentication: Remediation Execution Plan

- **Status:** **COMPLETE — PASS.** All four blocks landed and validated; doc pass committed.
- **Commits:** T4-1 `7d96b0b` (+doc `2765ee6`) · T4-2 `f6535c2` · T4-3 `bb04a7f` · T4-4 `c44a631` (+doc `5c115be`) · docs `dbc136e`.
- **Final gates:** `test` 1705 passed · `lint` clean · `typecheck` clean · `fe-test` 245 passed · `fe-lint` clean.
- **Behaviour changes shipped:** change-password wrong current password 401→422 (AUTH-101); access gate deleted user 404→401 (AUTH-103); password-change revocation fault 500→503 (AUTH-102); login failure-path cost raised to match a real verification (VAL-04-001).
- **Source of truth:** `.ai/audit/99-validation/04-authentication-validated-findings.md`.
- **Code context:** `.ai/plans/_code-context/21-authentication-code-context.md`.
- **Read-only inputs:** everything under `.ai/audit/**`. **No audit file is edited.**
- **Scope rule:** every target is a symbol/module/class/function/component — never a line number.
- **Not carried:** AUTH-109 (moot/re-typed to phase 12), VAL-04-002 (report-only), VAL-04-004 (re-typed).

---

## (a) Owner decisions (pre-selected, recommended options)

| # | Finding | Selected option |
|---|---|---|
| 1 | VAL-04-001 | Fix the login timing oracle: replace the invalid-salt placeholder with a valid precomputed cost-12 bcrypt hash so both paths cost the same. |
| 2 | AUTH-105 | Retire `TOKEN_EXPIRED`: delete the dead `ExpiredSignatureError` arm + the orphaned surface across backend, frontend, tests, docs. |
| 3 | AUTH-106 | Retire the 5 truly-dead `AuthService` methods (`authenticate_user`, `refresh_token`, `verify_token`, `validate_refresh_token`, `get_user_by_email`); keep live `get_user_by_id`. |
| 4 | AUTH-104 | Implement the `P6` messaging: call `logoutClient()` on success and show an explicit "sign in again" message instead of the session-expired toast. |
| 5 | AUTH-102 | Extend `tests/test_revocation_store_outage.py` with a faulting-write case before the fix. |

---

## (b) Execution DAG

```
T4-1  Step 1 — error contract:  AUTH-101 + AUTH-103 + AUTH-104 + VAL-04-001   (auth.py, deps.py, auth_service.py, frontend client)
T4-2  Step 2 — revocation seam: AUTH-102                                       (auth.py, tests/test_revocation_store_outage.py)
T4-3  Step 3 — dead/divergent:   AUTH-106 + AUTH-107                           (auth_service.py, service_interfaces.py, auth.py, tests)
T4-4  Step 4 — docs/dead code:   AUTH-105 + AUTH-108 + VAL-04-003              (deps.py, security.py, enums/exceptions, frontend, docs)
```

**Edges:**

1. **T4-1 before the rest** — step 1 is justified by **file collision** (all three findings change status codes or client handling across `auth.py` + the client); a partial application leaves gate and client disagreeing.
2. **T4-2 independent and parallelisable** — touches `auth.py`'s revocation call only; but the one-implementor rule serialises it after T4-1.
3. **T4-3 independent** — `auth_service.py` service methods + `register_request` DI.
4. **T4-4 last** — low-severity docs/dead code, easiest to review once the surface stabilised.
5. Linear order: `T4-1 → T4-2 → T4-3 → T4-4`.

---

## (c) Block definitions

### T4-1 — Error-contract cause (AUTH-101, AUTH-103, AUTH-104, VAL-04-001)

- **Semantic scope:** `api/routes/auth.py::change_password` (401→422/403 for wrong current password); `api/deps.py::get_current_user_dependency` (404→401 for deleted user); `frontend/src/features/users/ui/ChangePasswordPage.tsx` + `authApi.logoutClient` (logout+message); `services/auth_service.py::login_user` bcrypt placeholder (VAL-04-001); `docs/01-auth/auth-api.md` (401 row + doc).
- **Changes:** (1) map the wrong-current-password cause to `422 VALIDATION_ERROR` (matching the confirmation-mismatch precedent and the interceptor's `!=401/429` arm); (2) map the access gate's deleted-user refusal to `AUTHENTICATION_FAILED` (401) to match the refresh gate; (3) on successful password change, call `logoutClient()` then navigate to `/login` with an explicit "sign in again" message; (4) replace the login dummy-bcrypt placeholder with a valid precomputed cost-12 hash.
- **Tests:** wrong-current-password → 422 (not 401); access-gate deleted user → 401; a frontend test for the success-path logout+message; a timing-oracle regression guard (placeholder path costs ~ same as a real verification).
- **Roles:** Implementor + Researcher? No — the fix directions are decided. Validator mandatory (behaviour change on a live route + the client).
- **Rollout:** wire change on `POST /auth/change-password` (401→422) and on the access gate (404→401); visible in access logs; re-run the login → force-change → change-password flow. VAL-04-001 raises the login failure-path CPU cost to match a real verification (intended).

### T4-2 — Revocation seam (AUTH-102)

- **Semantic scope:** `api/routes/auth.py::change_password` (wrap `revoke_all_user_tokens` in a guarded arm); `tests/test_revocation_store_outage.py` (faulting-write case).
- **Change:** mirror the admin siblings — catch the revocation fault, map to `503 SERVICE_UNAVAILABLE`/`RevocationStoreUnavailableError` (already mapped), with a message stating the password commit landed but revocation failed. Add the faulting-write test **before** the change.
- **Tests:** extend `_fault_store` to fault `setex`; assert 503 and that the password was committed.
- **Roles:** Implementor + Validator.
- **Rollout:** 500→503 under a Redis fault; verify the healthy path still returns 200 with the marker written.

### T4-3 — Dead/divergent surface (AUTH-106, AUTH-107)

- **Semantic scope:** delete the 5 dead `AuthService` methods; `interfaces/service_interfaces.py::IAuthService` (remove their declarations); delete their tests; `api/routes/auth.py::register_request` (add `redis_client: Any = Depends(get_redis_client_dependency)`).
- **Change:** retire the 5 dead methods + interface declarations + their tests; fix the DI seam.
- **Tests:** remove the 11 tests for the dead methods; assert the register-request limiter obtains its client via the DI path.
- **Roles:** Implementor + Validator.
- **Rollout:** removal of dead surface; no runtime effect on live routes.

### T4-4 — Docs and dead code (AUTH-105, AUTH-108, VAL-04-003)

- **Semantic scope:** `api/deps.py` (delete the dead `ExpiredSignatureError` arm; resolve the dead non-bearer arm); `core/security.py` / enums / exceptions / frontend enums/errorMessages/errorHandler (retire `TOKEN_EXPIRED`); `docs/01-auth/auth-api.md` (correct the `admin`/`admin` claim); the `TOKEN_EXPIRED` doc surfaces in `docs/08-security/**`.
- **Change:** retire `TOKEN_EXPIRED` (delete the orphaned surface); for VAL-04-003 delete the dead non-bearer arm (or `auto_error=False`); correct the doc default-credentials claim to name `is_weak_admin_username`/`is_weak_admin_password`.
- **Tests:** none required for the retirements beyond keeping the suite green; frontend enum tests must be updated with the enum removal.
- **Roles:** Implementor + docs-specialist (doc edits) + Validator.

---

## (d) Agent-role summary

| Block | Validator | Implementor |
|---|---|---|
| T4-1 (AUTH-101/103/104 + VAL-04-001) | yes (mandatory) | 1 |
| T4-2 (AUTH-102 HIGH) | yes | 1 |
| T4-3 (AUTH-106/107) | yes | 1 |
| T4-4 (AUTH-105/108 + VAL-04-003) | yes | 1 |

Auditor already used for Step 0. No Researcher needed (all directions decided).

---

## (e) Rollout safety

- **T4-1** is a wire change on two surfaces (change-password 401→422; access gate 404→401) plus the client; behaviour-visible, not observable from a backend-only test. VAL-04-001's fix is behaviour-preserving from the client's perspective but raises the login failure-path CPU cost (intended).
- **T4-2** turns a 500 into a 503 on one route under a Redis fault.
- No schema change, no migration anywhere in this phase; every step is a plain revert.

---

## (f) Per-finding disposition ledger

| Finding | Band | Block | Disposition |
|---|---|---|---|
| AUTH-101 | MEDIUM | T4-1 | wrong-current-password → 422 (not 401); doc row corrected |
| AUTH-103 | MEDIUM | T4-1 | access gate deleted user → 401 (not 404) |
| AUTH-104 | MEDIUM | T4-1 | success path: `logoutClient()` + explicit message (P6) |
| VAL-04-001 | CRITICAL/MEDIUM | T4-1 | valid cost-12 placeholder hash; timing guard |
| AUTH-102 | HIGH | T4-2 | guard the revocation write → 503; add write-fault test |
| AUTH-106 | LOW | T4-3 | retire 5 dead methods + interface + tests |
| AUTH-107 | LOW | T4-3 | register_request uses the DI redis dependency |
| AUTH-105 | LOW | T4-4 | retire `TOKEN_EXPIRED` surface |
| AUTH-108 | LOW | T4-4 | doc: name the single source of truth |
| VAL-04-003 | LOW | T4-4 | resolve the dead non-bearer arm |
| AUTH-109 | — | not carried | moot / re-typed to phase 12 |
| VAL-04-002 / VAL-04-004 | — | not carried | report-only / re-typed |

---

## (g) Definition of done

1. All eight `AUTH-*` findings discharged; VAL-04-001 fixed; VAL-04-003 resolved; AUTH-109 explicitly not carried.
2. Each block implemented, locally validated, committed **separately**.
3. Documentation updated per `docs/00-overview/doc-maintenance-rules.md`, committed separately.
4. Final independent validation passed.
