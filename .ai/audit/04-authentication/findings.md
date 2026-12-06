---
phase: "04"
phase_name: "authentication"
id_prefix: "AUTH"
mode: "problems-only"
report_status: "draft"
severity_taxonomy: ".codex/audit-phases.md04-audit-authentication.md#severity-taxonomy"
code_ref: "d7ff8516"
---

# Audit Findings — Authentication

## Summary

Seven findings: one high, five medium, one low. The most serious is that reactivating an account
brings back every session that was withdrawn when the account was deactivated, so a credential
captured while the account was suspended works again afterwards — while four separate documents
state that this never happens. The others concern an administrator account that cannot sign in
through the product's own login page, a session that never actually expires, a one-time password
retrieval handle written into the web server's log, a documented recovery step that the code
refuses to perform, two account records that can differ only by letter case, and a logout that can
report a server error while leaving the session alive.

## Scope

**Examined:** credential issuance and storage across `api/routes/auth.py`, `api/routes/admin.py`,
`services/auth_service.py`, `core/security.py`, `core/temp_password_store.py`; the per-request
identity resolution and forced-change gate in `api/deps.py`; the identity bootstrap in
`db/starter.py` and `Makefile.ps1`; the identity repository and its uniqueness contract in
`db/repositories/user_repo.py` and `db/models/user.py`; the request bodies in `models/auth.py`; the
edge log contract in `docker/nginx/nginx.conf.template`; and the documentation that states these
guarantees (`01-auth`, `04-admin`, `06-backend`, `08-security`, `SPEC.md`, `90-adr`).

**Tools:** `rg`, `uv run python` probes against the shipped request models and token factory,
`.\Makefile.ps1 test-select` (containerised pytest), `git ls-files` for the path gate.

**Not verified:** no live exercise of the nginx access log or of a real Redis outage was performed —
the test tier substitutes an in-process Redis fake for the revocation and rate-limit stores, so
store-fault behaviour is established statically. The production `FORWARDED_ALLOW_IPS` default was
not verified against a deployed host's assigned subnet. No third-party transport was exercised.

**Identifier collision check:** `AUTH-001` … `AUTH-006` are already occupied by the previous
phase-04 round, recorded in `docs/SPEC.md` (row 3.18) and `.ai/plans/decisions/`; this pass therefore
starts at `AUTH-007` rather than re-minting those numbers.

## Findings

| ID | Severity | Anchor | Title |
|---|---|---|---|
| AUTH-007 | HIGH | `src/mkobi/api/routes/admin.py::update_user_active_admin_endpoint` | Reactivation deletes the user revocation marker and re-admits every withdrawn credential |
| AUTH-008 | MEDIUM | `src/mkobi/api/routes/auth.py::login` | The provisioned admin identity is not an address, and the two login surfaces disagree about it |
| AUTH-009 | MEDIUM | `src/mkobi/db/repositories/user_repo.py::UserRepository.get_by_email` | The identity namespace is case-sensitive: silent collisions and undiagnosable sign-in refusals |
| AUTH-010 | MEDIUM | `src/mkobi/api/routes/auth.py::refresh` | Refresh rotation restarts a full lifetime and never withdraws the presented token |
| AUTH-011 | MEDIUM | `src/mkobi/api/routes/admin.py::retrieve_temp_password_admin_endpoint` | The deprecated retrieval operation writes the one-time handle into the proxy access log |
| AUTH-012 | MEDIUM | `docs/01-auth/auth-api.md::"the approval must be repeated"` | A failed credential store leaves the approval unrecoverable by the documented route |
| AUTH-013 | LOW | `src/mkobi/api/routes/auth.py::logout` | A store fault during logout leaves the refresh cookie in place and the session live |

#### AUTH-007 — [HIGH] Reactivation deletes the user revocation marker and re-admits every withdrawn credential

**Anchor:** `src/mkobi/api/routes/admin.py::update_user_active_admin_endpoint`
**Anchor:** `src/mkobi/core/security.py::clear_user_tokens_revocation`
**Anchor:** `docs/08-security/security-overview.md::"never clears the marker"`
**Anchor:** `docs/06-backend/architecture.md::"never clears the Redis"`
**Anchor:** `tests/test_admin_user_management.py::TestReactivateUser.test_reactivation_restores_authentication`
**Disambiguator:** `clear_user_tokens_revocation`
**Checked:** ran
**Why this band:** HIGH — a revocation marker that stops withdrawing what it claims to withdraw: the deactivation withdrawal is real, then deleted, so a refresh token captured before suspension authenticates again for up to its full seven days. Not graded CRITICAL because no session is created for an identity other than the one the credential was verified against and no cleartext leaves its delivery boundary; the account is legitimately active again, so what fails is the scope of the withdrawal, not the binding of the session.
**Problem:** Deactivation writes a timestamped `user_tokens_revoked:{user_id}` marker; the reactivation branch of the same endpoint calls `clear_user_tokens_revocation`, deleting it. Every credential dated at or before the deactivation instant therefore becomes admissible again on both gates — the protected dependency and `POST /auth/refresh`. Nothing in the code needs the deletion: a re-login after reactivation carries an `iat` newer than the marker and is admitted without it, which is exactly what the marker's docstring says. Two documents state that the reactivation branch never clears the marker (`security-overview.md`, `06-backend/architecture.md`) and two more state that no clearing is ever required (`auth-api.md`, `SPEC.md`); all four are contradicted by the shipped behaviour.
**Repro:**
1. Run `.\Makefile.ps1 test-select tests/test_admin_user_management.py::TestReactivateUser -q` → `2 passed`.
2. Read `test_reactivation_restores_authentication`: it logs in, deactivates, reactivates, then asserts `GET /auth/me` with the **pre-deactivation** bearer token answers `200`; the docstring states "the *same* pre-deactivation token must work again".
3. The behaviour is therefore the pinned one: the session withdrawn at step 1 is live again at step 3.
**Impact:** The containment action the operator believes they performed does not hold. An administrator who suspends a compromised account, resolves it and reactivates restores the attacker's stolen refresh cookie for the remainder of its lifetime, and every decision the operator took from the four documents that describe a surviving marker is taken on a false premise.
**Root cause:** Withdrawal is modelled as three writers over three key shapes plus one deleter, with no single enumerator; the reactivation branch was added to fix a symptom (a surviving marker refusing the user's own pre-marker token) that the timestamped comparison had already fixed, and the documentation was never re-derived from the code.
**Fix:** Remove the `clear_user_tokens_revocation` call from `update_user_active_admin_endpoint` and delete the helper; a reactivated account obtains a fresh credential by signing in, whose `iat` is newer than the marker. If re-admission is genuinely wanted, write a *new* marker dated at the reactivation instant instead of deleting the old one, so the window is explicit. Correct the four documents in the same change.
**Verify:** `tests/test_admin_user_management.py::TestReactivateUser.test_reactivation_does_not_readmit_pre_deactivation_token` (the two shipped tests assert the behaviour being removed and are the remediation blocker).
**Related:** AUTH-010, AUTH-013

**Evidence — `rg -n "clear_user_tokens_revocation|revoke_all_user_tokens" src/mkobi/api/routes/admin.py src/mkobi/core/security.py`** *(supports: "the deactivation writer and the reactivation deleter are the same endpoint")*:
```text
src/mkobi/core/security.py:656:async def revoke_all_user_tokens(
src/mkobi/core/security.py:708:async def clear_user_tokens_revocation(
src/mkobi/api/routes/admin.py:34:from mkobi.core.security import clear_user_tokens_revocation, revoke_all_user_tokens
src/mkobi/api/routes/admin.py:194:                await revoke_all_user_tokens(
src/mkobi/api/routes/admin.py:222:                await clear_user_tokens_revocation(
```

**Evidence — `rg -o --with-filename "never clears the marker" docs/08-security/security-overview.md`, and the same form for `"never clears the Redis"`, `"No marker clearing is ever required"`, `"no marker clearing is ever required"`, `"no marker clearing is needed"`** *(supports: "four documents state the opposite of the code")*:
```text
docs/08-security/security-overview.md:never clears the marker
docs/06-backend/architecture.md:never clears the Redis
docs/01-auth/auth-api.md:No marker clearing is ever required
docs/SPEC.md:no marker clearing is ever required
docs/SPEC.md:no marker clearing is needed
```

#### AUTH-008 — [MEDIUM] The provisioned admin identity is not an address, and the two login surfaces disagree about it

**Anchor:** `src/mkobi/api/routes/auth.py::login`
**Anchor:** `src/mkobi/db/starter.py::DatabaseStarter.ensure_admin_user`
**Anchor:** `Makefile.ps1::"admin@mkobi.local"`
**Anchor:** `docs/99-reference/run-guide.md::"admin@example.com"`
**Disambiguator:** `LoginRequest`
**Checked:** ran
**Why this band:** MEDIUM — the primary login surface refuses the identity the project itself provisions, while a second login surface accepts it; the effect is an operator lockout with a recovery (change the variable, restart) and no privilege is escalated. Not HIGH because no gate admits an account state another refuses and no session is bound to an unverified identity; not LOW because it defeats the documented first-run path and the documents contradict each other about which address is provisioned.
**Problem:** `LoginRequest.email` is an `EmailStr`, and the validator rejects special-use and reserved domains, so `admin@mkobi.local` — the value `Get-EnvProvisioningDefaults` writes into a fresh `.env` and `worktree-development.md` documents — fails request validation with HTTP 422 before any credential is examined. `POST /auth/login/form` takes `OAuth2PasswordRequestForm.username` as a plain string and authenticates the same row. The provisioned, privileged entry therefore occupies an identity namespace that one of the two login operations cannot express; `run-guide.md` tells the reader to use a third value, `admin@example.com`, which nothing provisions.
**Repro:**
1. `LoginRequest(email="admin@mkobi.local", password="x")` — the body model the `POST /api/v1/auth/login` operation validates.
2. Observed: `ValidationError: value is not a valid email address: The part after the @-sign is a special-use or reserved name that cannot be used with email.`
3. `LoginRequest(email="admin@example.com", ...)` is accepted, and `DatabaseStarter.ensure_admin_user` inserts whatever string `ADMIN_USERNAME` holds, unvalidated.
**Impact:** A developer following `.\Makefile.ps1 up` and a production operator who sets a username rather than an address (the configuration guard only rejects weak or placeholder values, never a non-address) both reach a login page that answers `422 Request validation failed` for the only privileged account, with nothing in the message naming the cause. The SPA calls `/auth/login`, not `/auth/login/form`.
**Root cause:** The admin identity is a free-form string on the issuance side and an RFC-constrained address on one consumption side; no single predicate defines what an `ADMIN_USERNAME` may be, so the two cannot be checked against each other.
**Fix:** Define the identity format once and apply it in `Settings` for `admin_username` — either the same address predicate `LoginRequest` uses, or replace `LoginRequest.email` with a plain string so both login operations accept the same identity. In the same change, make `Get-EnvProvisioningDefaults` provision a value that predicate accepts and remove the divergent value from `run-guide.md`.
**Verify:** new test needed: test_admin_username_is_accepted_by_every_login_operation
**Related:** AUTH-009

**Evidence — `uv run python` probe against the shipped request model and the two login paths** *(supports: "the provisioned default is rejected by one surface and accepted by the other")*:
```text
REJECT admin@mkobi.local [('value_error', 'value is not a valid email address: The part after the @-sign is a special-use or reserved name that cannot be used with email.')]
ACCEPT admin@example.com
REJECT admin@localhost [('value_error', 'value is not a valid email address: The part after the @-sign is not valid. It should have a period.')]
ACCEPT user@x.io
```

**Evidence — `rg -o --with-filename "admin@mkobi.local" Makefile.ps1 docs/11-guides/worktree-development.md ; … "admin@example.com" docs/99-reference/run-guide.md ; … "must be a valid email" docs/11-guides/docker.md`** *(supports: "the provisioned value and the documented value disagree")*:
```text
docs/11-guides/worktree-development.md:admin@mkobi.local
Makefile.ps1:admin@mkobi.local
docs/99-reference/run-guide.md:admin@example.com
docs/99-reference/run-guide.md:admin@example.com
docs/11-guides/docker.md:must be a valid email
```

#### AUTH-009 — [MEDIUM] The identity namespace is case-sensitive: silent collisions and undiagnosable sign-in refusals

**Anchor:** `src/mkobi/db/repositories/user_repo.py::UserRepository.get_by_email`
**Anchor:** `src/mkobi/db/repositories/user_repo.py::UserRepository.get_by_email_with_hash`
**Anchor:** `src/mkobi/db/models/user.py::User`
**Disambiguator:** `get_by_email`
**Checked:** ran
**Why this band:** MEDIUM — an unauthenticated caller can create a second identity that differs from an operator-provisioned one only in the case of the local part, and a legitimate holder of the correct password is refused when the address is typed with different case. Not HIGH because no privilege, data or session crosses between the two records; not LOW because the collision is reachable from the public registration operation and the refusal is indistinguishable from a wrong password.
**Problem:** The request models keep the local part's case (`EmailStr` lower-cases only the domain), the `users` uniqueness index is on the raw `email` column, and both the uniqueness pre-check and the login lookup compare that column exactly. `Ops@example.com` and `ops@example.com` are therefore two identities: the second registration is accepted, approved and provisioned alongside the first, and each authenticates only with its own casing.
**Repro:**
1. `RegistrationRequestCreate(email="OPS@example.com").email` → `'OPS@example.com'`; `LoginRequest(email="OPS@example.com", ...).email` → `'OPS@example.com'`; both differ from `'ops@example.com'`.
2. `UserRepository.get_by_email` filters `.where(user_model.User.email == email)`, so the pre-check finds nothing and the request is created; the approval then inserts the second row.
3. `AuthService.login_user` reaches the same exact-match lookup, returns `None`, and the route answers `401 Invalid credentials` — the same answer a wrong password produces.
**Impact:** The on-call developer and the support function see two accounts in the admin list whose addresses differ only in case, which defeats the uniqueness premise the namespace is built on and gives an unauthenticated caller a low-cost way to create a look-alike of any provisioned identity. A user who signed up with a capitalised local part and later types their address in lower case is told their password is wrong.
**Root cause:** Identity normalization lives in the validator's domain-only rule and nowhere else; no single canonical form is written by the registration path, indexed by the database, or looked up by the gate.
**Fix:** Canonicalize the whole address (case-fold) in the request models that accept an identity, persist the canonical form in `User.email`, and replace the unique index in `User.__table_args__` with a functional unique index on the folded value via a migration; look up through the same canonicalization in `UserRepository.get_by_email` / `get_by_email_with_hash`.
**Verify:** new test needed: test_registration_request_rejects_case_variant_of_existing_identity
**Related:** AUTH-008

**Evidence — `uv run python` probe over the two request models** *(supports: "the local part's case survives; the two strings are distinct identities")*:
```text
'User@Example.com' -> 'User@example.com' | register: 'User@example.com'
'user@example.com' -> 'user@example.com' | register: 'user@example.com'
'OPS@example.com' -> 'OPS@example.com' | register: 'OPS@example.com'
```

**Evidence — `rg -n "idx_users_email" src/mkobi/db/models/user.py` and `rg -n "User.email ==" src/mkobi/db/repositories/user_repo.py`** *(supports: "uniqueness and lookup are both exact-case")*:
```text
30:        Index("idx_users_email", "email", unique=True),

86:                _identity_select().where(user_model.User.email == email)
109:                _identity_select().where(user_model.User.email == email)
```

#### AUTH-010 — [MEDIUM] Refresh rotation restarts a full lifetime and never withdraws the presented token

**Anchor:** `src/mkobi/api/routes/auth.py::refresh`
**Anchor:** `src/mkobi/core/security.py::create_refresh_token`
**Disambiguator:** `rotated_refresh_token`
**Checked:** ran
**Why this band:** MEDIUM — a long-lived bearer credential with no binding to the client that obtained it and no absolute lifetime: each rotation mints a token whose expiry is a full configured lifetime from *now*, and the presented token stays admissible, so a captured credential renews for ever with one use per window. Not HIGH because no identity is bound without verification and no cleartext leaves a delivery boundary; not LOW because the documented "7-day expiration" is the only bound a reader is given, and it does not bound the session.
**Problem:** `create_refresh_token` always sets `exp = now + refresh_token_expire_minutes`, and the rotated cookie is built by calling it again, so the expiry is never carried forward from the presented token; the presented `jti` is deliberately not revoked. A party holding one refresh token can exchange it for a new token with a new full window, indefinitely, and the old token keeps working too. Nothing in the credential — no `session_started_at`, no absolute cap — records when the session began.
**Repro:**
1. Mint two refresh tokens 1.2 s apart with the shipped factory and decode them.
2. Observed: `exp` of the second is 1 s later than the first, and `iat` advances by the elapsed time — the window restarts rather than shortening.
3. Because `refresh` never blacklists the presented `jti`, the first token remains usable for its own full window as well.
**Impact:** An observer who captures the cookie once (a proxy that terminates TLS, a shared device, an exported container log) holds a session that survives for ever as long as it is exercised once per window; only a password change, a deactivation or an administrator reset ends it. A reader of the authentication documentation is told the refresh token expires after seven days, which is true of each token and false of the session.
**Root cause:** Rotation is implemented as re-issuance; the session's start instant is not part of the credential, so no server-side check can bound the total lifetime.
**Fix:** Carry the session's origin across rotation — add a `session_started_at` claim that `create_refresh_token` preserves from the presented token (defaulting to now on a fresh login) — and refuse a rotation whose age exceeds an absolute cap in `refresh`. Alternatively revoke the presented `jti` on rotation and add reuse detection. Whatever is chosen, state the sliding window in `auth-api.md` and `adr-004` instead of the flat "7-day expiration".
**Verify:** new test needed: test_rotated_refresh_token_preserves_absolute_session_expiry
**Related:** AUTH-007, AUTH-013

**Evidence — `uv run python` probe over `create_refresh_token` / `decode_token`** *(supports: "each rotation restarts a full lifetime")*:
```text
refresh exp #1 1797117072 iat 1796512272198
refresh exp #2 1797117073 iat 1796512273399
second exp later by seconds: 1
```

**Evidence — `rg -n "refresh_token_expire_minutes" src/mkobi/core/security.py src/mkobi/api/routes/auth.py`** *(supports: "both the login and the rotated cookie take a full lifetime from now")*:
```text
src/mkobi/api/routes/auth.py:239:        max_age=get_config().jwt.refresh_token_expire_minutes * 60,
src/mkobi/api/routes/auth.py:553:        max_age=get_config().jwt.refresh_token_expire_minutes * 60,
src/mkobi/core/security.py:328:    Uses refresh_token_expire_minutes from config (default 7 days = 10080 minutes).
src/mkobi/core/security.py:349:        minutes=config.jwt.refresh_token_expire_minutes
```

#### AUTH-011 — [MEDIUM] The deprecated retrieval operation writes the one-time handle into the proxy access log

**Anchor:** `src/mkobi/api/routes/admin.py::retrieve_temp_password_admin_endpoint`
**Anchor:** `docker/nginx/nginx.conf.template::"mkobi_redacted"`
**Anchor:** `tests/api/test_temp_password_retrieval.py::TestTempPasswordRetrievalEndpoint.test_legacy_get_route_still_serves_during_window`
**Disambiguator:** `_retrieve_temp_password`
**Checked:** static
**Why this band:** MEDIUM — the handle is a bearer value that authorises reading a cleartext credential for its whole retention window, and it is written to a surface outside the delivery boundary; but the cleartext password itself never reaches the log and the read still requires an administrator's bearer token, so the handle alone grants nothing. Not CRITICAL because no credential's cleartext escapes; not LOW because the handle is not revocable, so a log record is a live authorisation for the full TTL.
**Problem:** The retrieval handle travels in the path of the deprecated `GET /api/v1/admin/temp-passwords/{retrieval_token}` operation. The edge declares `log_format mkobi_redacted` logging `$request_method $uri` and writes it to stdout, so the full handle lands in the nginx access log; `log_format` excludes only the query string, not the path. The application's own access logger records the same request line. The code comments track this as `C04-5`, and the documentation's description of the mechanism is stale: it states that nginx declares no `log_format` and writes the full request line in the default combined format, which no longer describes the template.
**Repro:**
1. `docker/nginx/nginx.conf.template::mkobi_redacted` → `'"$request_method $uri $server_protocol"'`, `access_log /dev/stdout mkobi_redacted`.
2. `retrieve_temp_password_admin_endpoint` is registered on `"/temp-passwords/{retrieval_token}"`, so `$uri` is `/api/v1/admin/temp-passwords/<handle>`.
3. Not exercised against a live edge: the record follows from the format string and the route declaration, and the shipped test keeps the opportunity callable.
**Impact:** Anyone who can read the edge's log stream (log shipping, a support bundle, a shared log aggregator) holds a live handle for up to `TEMP_PASSWORD_TTL_SECONDS`; combined with any administrator's bearer token — the same person's own, a cached one, or a compromised one — it yields the cleartext temporary password and therefore the account. The handle cannot be withdrawn once captured.
**Root cause:** A deprecated credential-carrying operation was retained for one release while its replacement shipped, and the exposure was recorded as a hand-over rather than closed; the edge hardening that stopped logging the query string did not reach the path segment.
**Fix:** Remove `retrieve_temp_password_admin_endpoint` (and its `test_legacy_get_route_still_serves_during_window`) rather than waiting for 1.0.9, or give `location /api` a format that redacts `/admin/temp-passwords/` before `$uri` is written. Correct `security-overview.md` so it describes the template's actual `log_format` and stops asserting that the exposure is confined to a combined-format file that no longer exists.
**Verify:** tests/api/test_temp_password_retrieval.py::TestTempPasswordRetrievalEndpoint.test_legacy_get_route_still_serves_during_window (asserts the behaviour being removed — the remediation blocker); new test needed: test_retrieval_handle_never_appears_in_access_log_format
**Related:** AUTH-012

**Evidence — `rg -n "log_format|access_log|request_method" docker/nginx/nginx.conf.template`** *(supports: "the path, including the handle, is logged")*:
```text
21:    log_format mkobi_redacted '$remote_addr - $remote_user [$time_local] '
22:                              '"$request_method $uri $server_protocol" '
25:    access_log /dev/stdout mkobi_redacted;
```

**Evidence — `rg -n "temp-passwords|retrieval_token" src/mkobi/api/routes/admin.py`** *(supports: "the deprecated operation carries the handle in the path")*:
```text
544:    "/temp-passwords/{retrieval_token}",
557:    retrieval_token: str,
566:    return await _retrieve_temp_password(retrieval_token, temp_password_store)
570:    "/temp-passwords",
587:    return await _retrieve_temp_password(body.retrieval_token, temp_password_store)
```

#### AUTH-012 — [MEDIUM] A failed credential store leaves the approval unrecoverable by the documented route

**Anchor:** `docs/01-auth/auth-api.md::"the approval must be repeated"`
**Anchor:** `src/mkobi/services/auth_service.py::AuthService.approve_registration_request`
**Anchor:** `src/mkobi/api/routes/admin.py::approve_registration_request_admin_endpoint`
**Disambiguator:** `approve_registration_request`
**Checked:** static
**Why this band:** MEDIUM — the operator is instructed to repeat an operation the code refuses, and the affected account exists with a password nobody can read; the recovery exists but is not the one documented, so the failure is recoverable with knowledge and unrecoverable with the document. Not HIGH because no guard is skipped, no privilege is granted and the account is an inert viewer; not LOW because an operator following the guide concludes the account is unrecoverable and may delete and re-provision it.
**Problem:** When the store write fails after the approval commits, `credential_stored` is `false` and the returned handle does not resolve. `auth-api.md` states that "the approval must be repeated". A second approval cannot happen: the endpoint requires the request to still be `PENDING`, and the first approval set it to `APPROVED` in the same transaction that created the user, so a retry answers `409 DUPLICATE_RESOURCE`. The account is left with `force_password_change` set and a password that exists only as a bcrypt hash. The parallel statement for the reset operation in `04-admin/admin-api.md` is correct ("a second reset is required"); only the approval sentence is wrong.
**Repro:**
1. `approve_registration_request` sets the request status to `APPROVED` and commits before calling `temp_password_store.store`.
2. `approve_registration_request_admin_endpoint` refuses any non-`PENDING` request with `Duplicate resource`.
3. So `credential_stored: false` on an approval is terminal for that request record, not repeatable.
**Impact:** The on-call developer, following the documented step, retries the approval, receives `409`, and has no stated next step; the new user cannot sign in, and the only path forward — an administrator password reset on a user id the approval response did provide — is not written down.
**Root cause:** The store's fail-open verdict is surfaced in the response but the documented recovery was written for the reset operation and copied to the approval operation, where the state machine differs.
**Fix:** Rewrite the recovery sentence in `docs/01-auth/auth-api.md::"the approval must be repeated"` to name `POST /api/v1/admin/users/{user_id}/reset-password` with the `user_id` from the same response, matching `04-admin/admin-api.md`. Optionally have `approve_registration_request` return a recovery hint alongside `credential_stored: false`.
**Verify:** new test needed: test_approval_credential_store_failure_recovery_is_reachable
**Related:** AUTH-011

**Evidence — `rg -o --with-filename "the approval must be repeated" docs/01-auth/auth-api.md`** *(supports: "the documented recovery is the impossible one")*:
```text
docs/01-auth/auth-api.md:the approval must be repeated
```

**Evidence — `rg -n "PENDING|APPROVED" src/mkobi/services/auth_service.py src/mkobi/api/routes/admin.py`** *(supports: "the status needed to repeat the approval no longer exists")*:
```text
src/mkobi/services/auth_service.py:590:        if req.status != RegistrationStatus.PENDING:
src/mkobi/services/auth_service.py:610:            status=RegistrationStatus.APPROVED,
src/mkobi/api/routes/admin.py:408:        if req.status != RegistrationStatus.PENDING:
```

#### AUTH-013 — [LOW] A store fault during logout leaves the refresh cookie in place and the session live

**Anchor:** `src/mkobi/api/routes/auth.py::logout`
**Disambiguator:** `delete_secure_cookie`
**Checked:** static
**Why this band:** LOW — the session survives an operation that reported failure, but the failure is loud, no privilege is gained and a retry succeeds; the diagnostic a caller needs is absent. Not MEDIUM because the marker's unavailability does not silently disable a bound, and the store-fault mapping itself is a store-availability question that phase 07 owns.
**Problem:** `logout` writes two per-`jti` blacklist entries and then deletes the cookie. Neither write is wrapped in the `except RevocationStoreUnavailableError` → `503` mapping that `change_password` and the two admin writers use, so a Redis fault propagates to the blanket handler as `500 INTERNAL_ERROR`, and the cookie deletion that follows the writes is never reached. The caller is told the server failed without being told the session is still live, and a reload of the SPA silently refreshes it.
**Repro:**
1. Read `logout`: `revoke_refresh_token(...)` and `revoke_token(...)` are awaited bare; `delete_secure_cookie(response, COOKIE_NAME)` is the last statement.
2. A `setex` fault raises out of the handler; the global handler answers `500` with detail `Internal server error`.
3. The refresh cookie is untouched and its `jti` was never blacklisted, so the next `POST /auth/refresh` succeeds.
**Impact:** A Redis blip during sign-out teaches users that logout is broken while leaving them signed in on a shared device; the on-call developer sees an unrelated-looking internal error rather than a dependency-outage message naming what did and did not happen.
**Root cause:** The two oldest revocation writers predate the typed `RevocationStoreUnavailableError` contract that the three newer call sites honour, and nothing enumerates the writers to keep them in step.
**Fix:** Wrap both writes in `logout` in the same `except RevocationStoreUnavailableError` → `SERVICE_UNAVAILABLE` pattern used by `change_password`, and clear the cookie before the writes (or in a `finally`) so a store fault cannot leave the browser holding a live session.
**Verify:** new test needed: test_logout_clears_cookie_when_revocation_store_is_unavailable
**Related:** AUTH-007, AUTH-010

**Evidence — `rg -n "revoke_refresh_token|revoke_token|delete_secure_cookie|decode_token" src/mkobi/api/routes/auth.py`** *(supports: "the revocation writes are bare and the cookie deletion is the last step")*:
```text
618:        refresh_payload = decode_token(refresh_token_value)
623:                await revoke_refresh_token(redis_client, refresh_jti, refresh_ttl)
629:        access_payload = decode_token(access_token)
634:                await revoke_token(redis_client, access_jti, access_ttl)
636:    delete_secure_cookie(response, COOKIE_NAME)
```

## Distribution

| Severity | Count | IDs |
|---|---|---|
| CRITICAL | 0 | — |
| HIGH | 1 | AUTH-007 |
| MEDIUM | 5 | AUTH-008, AUTH-009, AUTH-010, AUTH-011, AUTH-012 |
| LOW | 1 | AUTH-013 |

**By audit block:** block 1 (the one-time handshake, cleartext and handle surfaces) → AUTH-011,
AUTH-012. Block 2 (the two credentials of one session) → AUTH-010. Block 3 (secret acceptability
and equal-cost verification) → no finding; the placeholder digest and the enumeration cost of every
issuance path were verified as stated. Block 4 (single-use and retention in both directions) → no
finding; the retrieval is one indivisible `MULTI`/`EXEC`, the read fails loud while the write fails
open, and every retention bound is a store TTL. Block 5 (the identity namespace and its privileged
occupants) → AUTH-008, AUTH-009. Block 6 (the completion path and the change-required flag) → no
finding; every refusal precedes the irreversible write on each path examined, and the
force-change flag is consulted by the gate. Block 7 (a condition carried in the credential against
the stored record) → AUTH-010 records the one condition the credential cannot carry (the session's
origin); the `role` claim is never read by any gate, so no drift is possible. Block 8 (continuity and
withdrawal) → AUTH-007, AUTH-010, AUTH-013. Block 9 (the identity an abuse bound is keyed on) → no
finding: the peer is derived from the observed connection through uvicorn's trusted-hop walk (the
deployment-subnet caveat is in Appendix C), the fallback sentinel cannot collide with an identifier
bucket, and both key namespaces are disjoint.

## Cross-Finding Analysis

- **One withdrawal model, no owner.** AUTH-007, AUTH-010 and AUTH-013 are three views of the same
  structural gap: three writers over three key shapes, one deleter, and no enumeration of either.
  The writer that deletes (AUTH-007) and the writer that can fail without reporting what it did
  (AUTH-013) are both unreachable from any single place that states what a withdrawal means.
- **One identity boundary, two rules.** AUTH-008 and AUTH-009 both arise because the identity is
  a free-form string at issuance and a normalized value at lookup; the format is checked on one
  consumption path only and the canonical form is written by nobody. A fix that addresses one
  without the other will leave the same class open.
- **Compounding pair.** AUTH-007 and AUTH-010 together make reactivation worse than readmission:
  the restored refresh cookie also renews itself indefinitely, so the session that survives a
  suspension has no natural end.
- **Documentation as the load-bearing artefact.** Five of the seven findings (AUTH-007, AUTH-008,
  AUTH-010, AUTH-011, AUTH-012) were made visible by a document asserting a property the code does
  not hold. The documentation is not merely stale; it is the reason the gaps survived review.

## Fix Order

- **Dependencies:** AUTH-009 before AUTH-008 — canonicalizing stored identities first means the address predicate enforced at startup in AUTH-008 judges one form per address rather than two; landing AUTH-008 first would refuse to start a host whose provisioned value is an address that differs in case from an existing row. AUTH-007 before AUTH-010 — both decide when a withdrawal ends, and AUTH-010's absolute-lifetime claim needs the marker to mean what the documents say. AUTH-012 is independent (documentation only).
- **Merge candidates:** AUTH-008 + AUTH-009 (one identity-normalization and validation boundary). AUTH-007 + AUTH-013 (one owner of the withdrawal model: a single enumerator of writers and the one deleter, with one failure contract).
- **Conflicting evidence:** None. The reactivation readmission and the refresh sliding window are independent mechanisms that happen to compound.
- **Cross-phase conflicts:** AUTH-011's fix touches the edge configuration, which phase 10 owns for transport and certificate lifecycle; it is filed here because the question is whether a credential handle is confidential, and the hand-over in `security-overview.md` is the artefact that kept it open. AUTH-013's store-fault mapping borders phase 07's dependency-outage contract; only the question "was the marker written at all" is filed here.
- **Rollout risk:** AUTH-007 — `TestReactivateUser::test_reactivation_restores_authentication` and `::test_reactivation_removes_the_marker_key` currently assert the behaviour being removed and must be replaced in the same change; a reactivated user must be told to sign in again, so the admin UI's reactivation toast needs to say so. AUTH-008 — a production host whose `ADMIN_USERNAME` is not an address will refuse to start once the predicate is enforced, which is intended and needs a release note. AUTH-009 — the migration rewrites `users.email` values and replaces a unique index; it must run before the uniqueness check is tightened, and the frontend login form must send the canonical form the user typed, not a transformed one. AUTH-010 — adding a claim to the refresh token invalidates tokens already in browsers only if the claim is required; carry it optionally for one release. AUTH-011 — removing the deprecated operation breaks any external caller still using it, and `test_legacy_get_route_still_serves_during_window` must go with it. AUTH-013 — no contract change; the response for a store fault becomes `503` instead of `500`.

## Appendices

### Appendix A — containerised test run used as evidence for AUTH-007

```text
$ .\Makefile.ps1 test-select tests/test_admin_user_management.py::TestReactivateUser tests/api/test_temp_password_retrieval.py -q
============================= test session starts ==============================
platform linux -- Python 3.12.15, pytest-9.1.0, pluggy-1.6.0
cachedir: /tmp/pytest_cache
rootdir: /app
configfile: pyproject.toml
collected 11 items

tests/test_admin_user_management.py ..
tests/api/test_temp_password_retrieval.py .........

============================== 11 passed in 6.12s ==============================
```
*(excerpt: the image build lines that preceded the run are omitted)*
*(supports: "the shipped tests assert the pre-deactivation token works again after reactivation, and the retrieval contract is as documented")*

### Appendix B — methodology: the equal-cost verification step holds

Not a finding: recorded because the phase asks for the uniformity of the non-matching identity
path to be demonstrated rather than assumed, and because the constant is exactly the kind of thing
that stops being correct silently.

Probe: `verify_password('wrong-password-123', _DUMMY_PASSWORD_HASH)` and the same call against a
freshly generated hash, three repetitions each, timed with `time.perf_counter`.

```text
len dummy hash 60 rounds 12
dummy prefix $2b$12$
real prefix $2b$12$ 60
dummy result False seconds [0.1731, 0.173, 0.1729]
real result False seconds [0.173, 0.1732, 0.173]
```
*(supports: "the placeholder digest is a valid cost-12 bcrypt hash, so a non-existent identity costs the same key derivation as a real one")*

### Appendix C — limits of this report

- The revocation and rate-limit stores are in-process fakes in the test tier. AUTH-013's fault
  behaviour and the `503` mapping of the other writers are therefore static conclusions; no real
  Redis outage was induced.
- The nginx access-log exposure in AUTH-011 was not observed on a live edge. It follows from the
  format string and the route declaration; the record itself is a static proof.
- The production `FORWARDED_ALLOW_IPS` default is a documented, overridable value tied to an
  auto-assigned compose subnet. A mismatch degrades every caller to one peer bucket, is recorded
  as accepted, and was not exercised because it depends on a host's assigned subnet.
- `POST /auth/login/form` was not exercised over HTTP; its acceptance of a non-address identity
  follows from `OAuth2PasswordRequestForm.username` being a plain string reaching the same
  `_handle_login` body.

