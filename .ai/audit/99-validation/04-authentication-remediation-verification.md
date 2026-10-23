---
phase: 04-authentication
kind: remediation-verification
executed: 2026-10-23
verifier: auditor
validated-findings: .ai/audit/99-validation/04-authentication-validated-findings.md
original-findings: .ai/audit/04-authentication/findings.md
basis: 2026-10-23 working-tree state, HEAD b660baf
---

# Phase 04 — Remediation Verification

> Read-only verification that the remediation recommendations in the 99-validation
> report have been applied to the executing working tree. Each item is checked at its
> quoted location against the actual source on disk. `git` history since the
> validation date (2026-10-05) is surveyed as corroborating evidence.

## Process note

The 99-validation report records that, on its execution date, every cited anchor was
byte-exact (no line drift). To verify remediation I re-open each cited location on the
current tree (HEAD `b660baf`) and compare against the recommended end state. I also
surveyed `git log --since=2026-10-05` for the audited files to detect any post-validation
remediation commit.

## Git history since validation

Since the validation date (2026-10-05) only two commits exist on the working tree, and
neither touches any audited source file:

| Commit | Message | Touches audited files? |
|---|---|---|
| `db1dac6` | `chore(preaudit)` | No — only `.ai/audit/**` findng/report artifacts |
| `b660baf` | `fix(docker): profile tools service …` | No — only docker-compose |

The last commit that actually touched `auth.py` source is `d9bc50b` dated 2026-10-05
(the validation date itself). The current working-tree source is therefore identical in
scope to the post-validation state the report described as "byte-exact, no drift" —
which is itself the opposite of drift. No remediation commit has landed.

## Findings

### AUTH-102 — [HIGH] Wrap revoke_all_user_tokens in try/except in the change-password handler

**Verdict: NOT REMEDIATED**

**Evidence:**
- `src/mkobi/api/routes/auth.py:704-709` — `revoke_all_user_tokens(…)` is the call **outside
  every `try`** in the handler, exactly as filed. The enclosing `try`/`except` for
  `auth_service.change_password` closes at `auth.py:695`, and the revocation write at
  `:704` sits in the bare code path that falls through to the global handler on a fault.
- The referenced remediation shape (`admin.py:310-329`) is still present and intact
  (verified `admin.py:310-329`: `try` / `except Exception as revoke_error` raising
  `AppException(INTERNAL_ERROR, …)`), but it has **not** been copied onto the
  `change_password` route.
- `src/mkobi/core/security.py:684` (`revoke_all_user_tokens`) is still a bare
  `await redis_client.setex(key, ttl, revoked_at)` with no handler, in contrast to the
  three revocation **read** helpers which raise `RevocationStoreUnavailableError`.

No `SERVICE_UNAVAILABLE`/503 wrapping and no `logger.error(…, user_id=…)` for the committed-but-
unrevoked case exists in this handler.

### AUTH-101 — [MEDIUM] Change wrong-current-password refusal from 401 to a non-401 status

**Verdict: NOT REMEDIATED**

**Evidence:**
- `src/mkobi/api/routes/auth.py:683-686` still raises
  `AppException(code=ErrorCode.AUTHENTICATION_FAILED, detail="Password change failed")`
  for the `ValueError` from a wrong current password.
- `src/mkobi/utils/exceptions.py:39` still maps
  `ErrorCode.AUTHENTICATION_FAILED: HTTP_401_UNAUTHORIZED`, so the endpoint still
  answers **401**.
- The route docstring at `auth.py:669` still reads
  `AppException 401: If current password is incorrect.`
- `docs/01-auth/auth-api.md:366` still publishes the `401` row as intended behaviour.

The interceptor (`frontend/src/shared/api/axiosInstance.ts:112-126`) still replays
non-429/401 refusals, so a wrong current password still drives the refresh-and-replay →
sign-out loop. No `PERMISSION_DENIED`/`VALIDATION_ERROR` substitution is present.

### AUTH-103 — [MEDIUM] Change deleted-user 404 to 401 AUTHENTICATION_FAILED in the access gate

**Verdict: NOT REMEDIATED**

**Evidence:**
- `src/mkobi/api/deps.py:602-610` still raises
  `AppException(code=ErrorCode.USER_NOT_FOUND, detail="User not found", …)` for a
  well-formed, correctly signed token naming a deleted row.
- `src/mkobi/utils/exceptions.py:50` still maps
  `ErrorCode.USER_NOT_FOUND: HTTP_404_NOT_FOUND`, so the gate still answers **404**.
- The contrasting refresh gate `src/mkobi/api/routes/auth.py:487-494` still raises
  `AUTHENTICATION_FAILED` (401) for the identical condition — the asymmetry the finding
  names is therefore still live.

### AUTH-104 — [MEDIUM] ChangePasswordPage should sign out to /login after a successful change, not ride the interceptor's "session expired" toast

**Verdict: NOT REMEDIATED**

**Evidence:**
- `frontend/src/features/users/ui/ChangePasswordPage.tsx:25-39` (`onFormSubmit`): on
  success it still runs `toast.success('Password changed successfully')` then
  `void navigate('/profile')` (lines 30-31). There is no call to `logoutClient()` /
  `removeToken()`, no navigation to `/login`, and no in-code navigation note directing a
  reviewer to the intended logout-after-success flow.
- Grep of the file for `logoutClient|removeToken|session expired|navigate('/login')|login`
  returns **no matches** — the deliberate-sign-out path the recommendation names has not
  been added.

Because the success path still lands on `/profile` while holding the now-revoked token,
the next guarded request still raises `TOKEN_REVOKED`, the silent refresh is refused
(`auth.py:499-517`), and the interceptor still answers `axiosInstance.ts:117-123`
(`removeToken()` + `SESSION_EXPIRED_MESSAGE` + `window.location.href = '/login'`).

### AUTH-105 — [LOW] Retire TOKEN_EXPIRED or make the expired-token arm reachable

**Verdict: NOT REMEDIATED (neither direction taken)**

**Evidence:**
- `src/mkobi/core/security.py:403-405` still does `except JWTError as e: …; return None`,
  and because `ExpiredSignatureError` is a subclass of `JWTError`, that arm still
  intercepts expiry first — `decode_token` still returns `None`.
- `src/mkobi/api/deps.py:644-650` still contains the unreachable
  `except ExpiredSignatureError as e: raise AppException(code=ErrorCode.TOKEN_EXPIRED, …)`
  arm, which can never execute now that `decode_token` swallows the exception.
- `src/mkobi/models/enums.py:249` still declares `TOKEN_EXPIRED`;
  `src/mkobi/utils/exceptions.py:40` still maps it to `HTTP_401_UNAUTHORIZED`;
  `src/mkobi/utils/exceptions.py:191` still maps it to the title `"Token expired"`.
- Grep of `src/mkobi/` for `TOKEN_EXPIRED` returns exactly the enum, the status map, the
  title map, and the dead arm at `deps.py:647` — i.e. full retention, no retirement, no
  reachability fix.

### AUTH-106 — [LOW] Delete or document the six unreachable AuthService methods

**Verdict: NOT REMEDIATED**

**Evidence:**
- `src/mkobi/services/auth_service.py:232-365` still defines all six methods exactly as
  filed: `authenticate_user` (232-248), `refresh_token` (262-287), `verify_token`
  (289-304), `validate_refresh_token` (306-323), `get_user_by_id` (325-344),
  `get_user_by_email` (346-365).
- `src/mkobi/interfaces/service_interfaces.py` still declares all six as
  `@abc.abstractmethod` members of `IAuthService` (38-43, 52-57, 74-77, 79-82, 91-96,
  98-103) — including `get_user_by_id`/`get_user_by_email`, the two the validation report
  corrected the original `|` table to show as declared.
- No documentation note exists for the surface: a grep of `docs/01-auth/` for the method
  names returns only mentions of the `mkobi_refresh_token` *cookie* and the
  `create_refresh_token` *function*, never the `AuthService` methods themselves. The
  interface continues to promise a refresh/revoke surface no route consumes.

### AUTH-107 — [LOW] Add redis_client dependency to register_request instead of the module-level call

**Verdict: NOT REMEDIATED**

**Evidence:**
- `src/mkobi/api/routes/auth.py:723-728` — `register_request`'s signature still has no
  `redis_client: Any = Depends(get_redis_client_dependency)` parameter. The five sites
  that *do* take the dependency are `auth.py:263, 291, 396, 595, 651` (`_handle_login`,
  `login`, `refresh`, `logout`, `change_password`); `register_request` is absent from
  that list.
- `src/mkobi/api/routes/auth.py:758-761` still constructs the limiter from the
  module-level call:
  ```python
  rate_limiter = AsyncRateLimiter(
      redis_client.get_async_redis_client(),
      fail_closed=get_config().rate_limiter_fail_closed,
  )
  ```
  `redis_client` here still resolves to the `from mkobi.core import redis_client` bound
  at `auth.py:38`, not to a per-request dependency. The import `get_redis_client_dependency`
  remains at `auth.py:25` unused by this handler.

### AUTH-108 — [LOW] Correct docs/01-auth/auth-api.md:566 to point at is_weak_admin_username / is_weak_admin_password

**Verdict: NOT REMEDIATED**

**Evidence:**
- `docs/01-auth/auth-api.md:566` still reads verbatim:
  `- **Production credentials:** Default credentials (`admin`/`admin`) are rejected in production`
- The line still quotes the literal pair `admin`/`admin` and does **not** reference
  `is_weak_admin_username` or `is_weak_admin_password` (grep of the file for those two
  symbols returns no matches on or near line 566).
- The underlying machinery is unchanged and correct
  (`src/mkobi/config.py:728-729` ship `admin`/`CHANGE_ME_ADMIN_PASSWORD`;
  `config.py:775-784` / `config.py:786-803` reject via the `is_weak_admin_username` /
  `is_weak_admin_password` helpers; `config.py:52-65` define `WEAK_USERNAMES` /
  `WEAK_PASSWORDS`), so the doc still mis-transcribes the shipped defaults.

### VAL-04-001 — [CRITICAL] Replace the placeholder bcrypt literal so the timing defence actually runs

**Verdict: NOT REMEDIATED**

**Evidence:**
- `src/mkobi/services/auth_service.py:200-203` still calls
  `verify_password(password, "$2b$12$dummy.hash.to.prevent.timing.side.channel.attack.dummy.hash")`
  — the byte-exact placeholder literal the validation report identified. A grep of `src/`
  confirms this is the only occurrence of that string.
- `src/mkobi/core/security.py:258-259` (`except (ValueError, TypeError) as e: logger.error(...); return False`)
  confirms `verify_password` catches the `ValueError: Invalid salt` that `bcrypt.checkpw`
  raises on the placeholder, so the non-existent-user branch still returns in ~0.1 ms while
  a real cost-12 verification takes ~266-273 ms — the ~2,600x user-enumeration oracle on
  the unauthenticated `POST /auth/login` described as CRITICAL in the report is still
  live.
- The audit artifact `docs/01-auth/auth-api.md` Appendix C (the "established absence"
  measurement the report flags as a false assurance) is unchanged too, so the false
  assurance in the audit itself remains.

## Summary table

| ID | Severity | Verdict | Key evidence |
|---|---|---|---|
| AUTH-102 | HIGH | NOT REMEDIATED | `auth.py:704` revoke still outside any `try`; `admin.py:310-329` shape not copied |
| AUTH-101 | MEDIUM | NOT REMEDIATED | `auth.py:683-685` still `AUTHENTICATION_FAILED`; `exceptions.py:39` → 401 |
| AUTH-103 | MEDIUM | NOT REMEDIATED | `deps.py:606-610` still `USER_NOT_FOUND`; `exceptions.py:50` → 404 |
| AUTH-104 | MEDIUM | NOT REMEDIATED | `ChangePasswordPage.tsx:30-31` still `navigate('/profile')`; no logoutClient/redirect |
| AUTH-105 | LOW | NOT REMEDIATED | `security.py:403-405` still swallows `ExpiredSignatureError`; enum still in `enums.py:249` |
| AUTH-106 | LOW | NOT REMEDIATED | six methods still at `auth_service.py:232-365`; still in `service_interfaces.py` |
| AUTH-107 | LOW | NOT REMEDIATED | `auth.py:758-761` still module-level `redis_client.get_async_redis_client()`; no DI param |
| AUTH-108 | LOW | NOT REMEDIATED | `auth-api.md:566` still `admin`/`admin`; no pointer to `is_weak_admin_*` helpers |
| VAL-04-001 | CRITICAL | NOT REMEDIATED | `auth_service.py:200-203` placeholder literal intact; `security.py:258-259` swallows the `ValueError` |

## Final verdict

**0 of 9 findings remediated.**

The current working tree (`b660baf`) is, in the audited surface, identical to the
post-validation state the 99-validation report described as "byte-exact, no drift."
The only commits since the validation date (2026-10-05) are `db1dac6`
(`chore(preaudit)` — audit artifacts only) and `b660baf` (`fix(docker)` — compose only);
neither touches any file cited by the findings. Every cited anchor was re-opened on the
current tree and matches the validation report's quotes, and every recommendation's
target end state is absent:

- The two HIGH/CRITICAL items (`AUTH-102`, `VAL-04-001`) retain the exact defect: the
  revocation write is unguarded, and the bcrypt timing defence still runs a
  non-functional placeholder that raises `ValueError: Invalid salt` and short-circuits
  in ~0.1 ms.
- All six remaining findings (`AUTH-101/103/104/105/106/107/108`) retain the original
  defect verbatim: the 401 on wrong current password, the 404 on a deleted user, the
  `/profile` navigation without logout, the unreachable `TOKEN_EXPIRED` arm and its
  live enum/status/title mappings, the six still-defined-and-still-declared service
  methods, the module-level Redis client in `register_request`, and the `admin`/`admin`
  mis-transcription in the docs.

No remediation (partial or otherwise) has landed on any recommended target. The roadmap
remains blocked at step 1: the error-contract cause (AUTH-101/103/104) and the
revocation-seam cause (AUTH-102) are unchanged, and the CRITICAL audit-meta defect
VAL-04-001 (the false assurance that the timing defence holds) is also unchanged.
