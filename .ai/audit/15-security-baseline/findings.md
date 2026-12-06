---
phase: "15"
phase_name: "security-baseline"
id_prefix: "SEC"
mode: "problems-only"
report_status: "draft"
severity_taxonomy: ".codex/audit-phases.md15-audit-security-baseline.md#severity-taxonomy"
code_ref: "d7ff8516"
---

# Audit Findings — Security Baseline

## Summary

Three findings: two high and one low, none critical. The most serious is that a temporary password an
administrator is handed for a user is kept, for up to a day, in the shared cache in readable form, so
anyone who can read that cache can read the user's working password and take the account. The second is
that the one operation that checks a submitted password for an already signed-in caller has no attempt
limit at all, so any ordinary signed-in user can keep guessing a password indefinitely and can consume
the server's whole processing budget while doing it. The third is that a development build keeps the
signed-in token where any script on the page can read it, although the project's own decision record
said that behaviour should require an explicit opt-in.

## Scope

**Examined:** the password record and its policy (`core/security.py`, `utils/validators.py`,
`models/user.py`, `models/auth.py`, `services/auth_service.py`); the browser-resident credential store
(`frontend/src/shared/auth/tokenStore.ts`, `frontend/src/shared/auth/sessionStorage.ts`,
`frontend/src/features/auth/`); the temporary-credential store and both issuance paths
(`core/temp_password_store.py`, `services/auth_service.py`, `api/routes/admin.py`); every server-side
sink (`core/logging_config.py`, `utils/exceptions.py`, `workers/data_worker.py` and the routes that log
a caller-supplied value); the attempt-bound inventory across all thirteen registered route modules; every surface the running application exposes without a session, enumerated from the live
`/openapi.json` and from `app.py`; the payloads whose content selects a stored key or column
(`models/graph.py`, `models/types.py`, `models/filters.py`, `models/data.py`,
`db/repositories/aggregated_data_repo.py`, `services/data_service.py`, `services/filter_values_service.py`,
`data/processing/`); the failure paths (`utils/exceptions.py`, `api/schemas/responses.py`); and the
response-header emission (`core/security_headers.py`, `app.py`, `docker/nginx/nginx.conf.template`,
`docker/docker-compose*.yml`, `docker/Dockerfile`). The documentation read for the stated posture:
`docs/08-security/security-overview.md`, `docs/07-frontend/frontend-security.md`,
`docs/05-health/health-api.md`.

**Tools:** `rg`, `git grep`, `uv run alembic`, a live `uvicorn` instance of this tree in the test
compose network (`docker run` of the worktree's `test-app` image, `ENV=test`, PostgreSQL 19 and Redis
8.2 test services), `Invoke-WebRequest` against it, `redis-cli`, `psql`, and one Vitest file. No pytest
run was performed by this pass.

**Not verified:** a real browser reading `sessionStorage` in the development build — SEC-203 rests on a
static proof and the shipped test's own premise. A production-mode instance was not started, so the
higher `Content-Security-Policy` / `Strict-Transport-Security` branch is read statically, not observed;
the production edge itself (nginx, TLS, the trusted-proxy setting) is phase 10's. The outbound
integration telemetry path does not exist in this tree (phase 07 measured the same), so block 3 has no
outbound leg to trace. Request-body ceilings for anonymous surfaces are phase 07's (`EXT-013`) and are
recorded here only as the amplifier they are for SEC-202.

**Identifier collision check:** `SEC-004` exists as a reference in
`.ai/plans/decisions/ADJUDICATED-2026-10-03-product-owner-rulings.md` and the `SECB-N` series survives in
code comments and tests (`SECB-1` … `SECB-13`); both are prior baseline generations whose reports are not
in `.ai/audit`. This pass therefore mints from `SEC-20x`, a block no prior generation used, rather than
re-opening `SEC-001`. No `SEC-20x` identifier exists anywhere in the tree.

## Findings

| ID | Severity | Anchor | Title |
|---|---|---|---|
| SEC-201 | HIGH | `src/mkobi/core/temp_password_store.py::TempPasswordStore.store` | The temporary password is stored and readable in the clear in the shared cache for its whole lifetime |
| SEC-202 | HIGH | `src/mkobi/api/routes/auth.py::change_password` | The password-change check runs with no attempt bound, alone among the credential-checking surfaces |
| SEC-203 | LOW | `frontend/src/shared/auth/tokenStore.ts::storeToken` | A development build keeps the access token in Web Storage, selected by build mode rather than an explicit opt-in |

#### SEC-201 — [HIGH] The temporary password is stored and readable in the clear in the shared cache for its whole lifetime

**Anchor:** `src/mkobi/core/temp_password_store.py::TempPasswordStore.store`
**Anchor:** `src/mkobi/core/temp_password_store.py::TempPasswordStore.retrieve`
**Anchor:** `src/mkobi/services/auth_service.py::AuthService.reset_password_admin`
**Anchor:** `src/mkobi/services/auth_service.py::AuthService.approve_registration_request`
**Disambiguator:** `"ex=self._ttl"`
**Checked:** ran
**Why this band:** HIGH — a real credential reaches a sink that persists it outside the request, the
band's second trigger. Not CRITICAL: the value is handed out at most once (the first successful
`GET`+`DELETE` consumes it, so no second identity can read it again) and the key expires, so it is not
"readable more than once"; the store is also not caller-reachable. Not MEDIUM: MEDIUM's delegated-credential
trigger presupposes a retrieval path wider than the issuance, whereas here the credential *is* the stored
form.
**Problem:** `TempPasswordStore.store` writes the plaintext temporary password as the Redis value
(`await self._redis.set(key, password, ex=self._ttl)`) and `retrieve` returns it verbatim. That value is
the account's live password — the same string hashed into `users.password_hash` by
`AuthService.reset_password_admin` — so any principal that can read the shared cache reads a working
credential: a co-resident container, an operator with `redis-cli`, a copy or snapshot of the `redis_data`
volume, or a filesystem-level backup of it. Neither shipped Compose definition configures Redis
authentication, so "can read the cache" means "is on the compose network", not "is privileged". The
account is flagged `force_password_change`, so the reader signs in and chooses a new password.
**Repro:** 1. `POST /api/v1/auth/login` as the seeded administrator. 2. `POST /api/v1/users/` creating
`sec15-target@example.com`. 3. `POST /api/v1/admin/users/{id}/reset-password` → `200`,
`credential_stored: true`, `retrieval_token: 7d15a1d0-…`. 4. `redis-cli GET temp_pwd:7d15a1d0-…` → the
plaintext password (`szWb8jpX5sa1MMXx`), `TTL` 86396. 5. `POST /api/v1/admin/temp-passwords` with that
handle → the same plaintext in `temp_password`. 6. The same call a second time → `404`, and the key is
gone. The database row holds `$2b$12$…`, so the stored record and the stored credential disagree in
kind: one is a hash, the other is the secret.
**Impact:** the account behind the reset is takeable by anyone who can read the cache, for up to
`TEMP_PASSWORD_TTL_SECONDS` (86400 s by default), without touching the database or the API. The
administrator's own retrieval of the same handle then answers `404`, so the theft is invisible to the
person who caused the credential to exist.
**Root cause:** the store was built as a delivery vehicle for the plaintext credential rather than as a
lookup handle. `D-15-C`/`D-15-D` = B decided the store holds only a random per-token key with retrieval
routed to the issuing process, explicitly because recovery from the store's operators' reach was the
motivating threat; that shape is not implemented in this tree.
**Fix:** make `TempPasswordStore` hold a token-to-handle entry only and keep the credential in the
issuing process, per `D-15-C`/`D-15-D` = B; `AuthService.reset_password_admin` and
`AuthService.approve_registration_request` must stop passing the password into
`TempPasswordStore.store`.
**Verify:** `tests/core/test_temp_password_store.py::TestTempPasswordStore.test_store_and_retrieve_password`
asserts the plaintext round-trip today and is the remediation blocker, not a gate. New test needed:
`test_store_holds_no_credential_material`.
**Related:** SEC-202, AUTH-012 (phase 04 owns issuance and delivery), AUTH-011 (phase 04 owns the handle's
appearance in the proxy log)

**Evidence — `rg -n "await self._redis.set" src/mkobi/core/temp_password_store.py`** *(supports: "the stored value is the credential itself")*:
```text
src/mkobi/core/temp_password_store.py:114:            await self._redis.set(key, password, ex=self._ttl)
```

**Evidence — live stack, `redis-cli` against the store the application wrote to** *(supports: "recovered in the clear, with a TTL")*:
```text
$ docker exec …-test-redis-1 redis-cli GET "temp_pwd:7d15a1d0-a8e5-45f6-931c-1cc4216668fc"
szWb8jpX5sa1MMXx
$ docker exec …-test-redis-1 redis-cli TTL "temp_pwd:7d15a1d0-a8e5-45f6-931c-1cc4216668fc"
86396
```

**Evidence — live stack, the same credential through the API, twice** *(supports: "readable once; the stored form is the secret")*:
```text
first  retrieve status=200 body={"temp_password":"szWb8jpX5sa1MMXx"}
second retrieve status=404 body={"type":"https://api.mkobi.com/errors/not_found","title":"Resource not found","status":404,"detail":"Temporary password not found or already retrieved","code":"NOT_FOUND","details":null}
key after retrieval: EXISTS temp_pwd:7d15a1d0-a8e5-45f6-931c-1cc4216668fc -> 0
```

#### SEC-202 — [HIGH] The password-change check runs with no attempt bound, alone among the credential-checking surfaces

**Anchor:** `src/mkobi/api/routes/auth.py::change_password`
**Anchor:** `src/mkobi/api/routes/auth.py::_enforce_dual_rate_limit`
**Anchor:** `src/mkobi/models/auth.py::ChangePasswordRequest`
**Anchor:** `src/mkobi/services/auth_service.py::AuthService.change_password`
**Disambiguator:** `"await auth_service.change_password("`
**Checked:** ran
**Why this band:** HIGH — a control that is installed on every sibling credential surface is silently
absent from this one, and the measured effect is service-wide: twelve consecutive wrong-current-password
attempts all reached the cost-12 hash comparison with no refusal (~185 ms each), and one 50 MiB request
body (`52,428,893` bytes) was accepted and processed in 659 ms, so the least-privileged account can hold
the API's single CPU at capacity. Not CRITICAL: the caller must already hold a valid access token, so
this is not an authentication entry point and nothing here is reachable without a session. Not MEDIUM:
the taxonomy's MEDIUM triggers all presuppose a bound that exists; here there is none, and the effect is
not a shared counter but an unbounded one.
**Problem:** `change_password` calls `AuthService.change_password`, which runs
`verify_password(current_password, …)` (bcrypt cost 12) on every request and applies no rate limit.
`_handle_login` (`login` and `login/form`), `refresh` and `register_request` all call
`_enforce_dual_rate_limit`; `change_password` calls neither that helper nor `AsyncRateLimiter`.
`ChangePasswordRequest.current_password` is a bare `str`, and because FastAPI parses the body before the
handler runs, the pre-hash request is unbounded too — only the edge's `client_max_body_size` (512 MB in
the shipped production Compose) caps it.
**Repro:** 1. Log in as the target account to obtain an access token. 2. Send
`POST /api/v1/auth/change-password` with a wrong `current_password` twelve times in a row; every attempt
answers `422` and takes ~185 ms (hash comparison reached). 3. Send the same call once with a 50 MiB
`current_password` (`52,428,893` body bytes); it answers `422` after 659 ms with no size refusal. (For
contrast, `_handle_login` refuses the sixth login attempt for one identifier and the 51st for one peer
quota; that is read from the code and pinned by `tests/test_rate_limiting.py`, not re-run here.)
**Impact:** any account, including the lowest `viewer` role, can saturate the application's CPU with two
concurrent requests and can test current-password guesses without limit, turning a stolen 15-minute
access token into the account's durable password. No refusal is ever produced, so nothing in the logs or
on a dashboard distinguishes this from ordinary password changes.
**Root cause:** the dual-bound helper was introduced for credential-issuing surfaces and this
credential-verifying surface was never enrolled; the current-password field received no bound because
only the *new* password carries the policy validator.
**Fix:** call `_enforce_dual_rate_limit` from `change_password` with a site name (for example
`"change-password"`), keyed on the authenticated user id and the peer, before `AuthService.change_password`;
bound `ChangePasswordRequest.current_password` by UTF-8 bytes at `MAX_PASSWORD_LENGTH` and refuse rather
than truncate, so the pre-hash body cannot exceed the size the hasher can represent.
**Verify:** new test needed: test_change_password_refuses_after_n_failed_current_values
**Related:** EXT-011 and EXT-013 (phase 07 own the counter's atomicity and anonymous body ceilings),
OPS-020 (phase 10 owns the trusted-proxy value that decides what "peer" means)

**Evidence — `rg -n "check_rate_limit|_enforce_dual_rate_limit" src/mkobi/api/routes/auth.py`** *(supports: "four of the five auth sites are bounded; change_password is not")*:
```text
168:        allowed, retry_after = await rate_limiter.check_rate_limit(
205:    await _enforce_dual_rate_limit(
439:    await _enforce_dual_rate_limit(
792:    await _enforce_dual_rate_limit(
```

**Evidence — live stack, twelve consecutive wrong-current-password attempts** *(supports: "no refusal arrives")*:
```text
attempt 1 : status=422 elapsed_ms=189
attempt 2 : status=422 elapsed_ms=185
attempt 3 : status=422 elapsed_ms=185
attempt 4 : status=422 elapsed_ms=186
attempt 5 : status=422 elapsed_ms=185
attempt 6 : status=422 elapsed_ms=186
attempt 7 : status=422 elapsed_ms=186
attempt 8 : status=422 elapsed_ms=184
attempt 9 : status=422 elapsed_ms=185
attempt 10 : status=422 elapsed_ms=186
attempt 11 : status=422 elapsed_ms=183
attempt 12 : status=422 elapsed_ms=188
```

**Evidence — live stack, one 50 MiB current_password** *(supports: "the pre-hash body is unbounded")*:
```text
body bytes: 52428893
status=422 elapsed_ms=659
```

#### SEC-203 — [LOW] A development build keeps the access token in Web Storage, selected by build mode rather than an explicit opt-in

**Anchor:** `frontend/src/shared/auth/tokenStore.ts::storeToken`
**Anchor:** `frontend/src/shared/auth/tokenStore.ts::"USE_MEMORY_STORAGE"`
**Anchor:** `docker/Dockerfile.frontend.dev::"npm run dev"`
**Disambiguator:** `"sessionStorage.setItem(TOKEN_KEY, token)"`
**Checked:** static
**Why this band:** LOW — a client-side store any script in the page can read is a finding in block 1,
but production builds are memory-only, so the exposure is confined to the development tier the project
offers. Not MEDIUM: no production artefact writes the token to Web Storage, so the property is
unprotected only where the data and the credential are a developer's.
**Problem:** `useDevelopmentStorage` is `!import.meta.env.PROD`, so every build that is not Vite's
production mode writes the access token to `sessionStorage` — the compose development tier
(`Dockerfile.frontend.dev` runs `npm run dev`), a host `npm run dev`, and any future `vite build --mode
staging`. `sessionStorage` is readable by any script in the page (an XSS, a compromised transitive
dependency, a browser extension) and survives a reload for the life of the tab, which is exactly the
browser-resident-tier test block 1 names. `D-15-N` says the development branch is retained "behind an
explicit, named opt-in flag, not deleted"; there is no flag, so the branch is on by default for every
non-production build and flips with the bundler's mode rather than with a security decision.
**Impact:** a script in the development page can read a live 15-minute access token and replay it
against the API for the data that developer can see. The httpOnly refresh cookie cannot be read, so the
window is one access-token lifetime plus each silent refresh the page performs while the script runs. No
production user is affected.
**Root cause:** the storage decision is derived from the bundler's `PROD` constant instead of an
explicit security setting, so it changes with build mode and cannot be audited as a deliberate choice.
**Fix:** gate `useDevelopmentStorage` behind a named `VITE_*` constant that defaults to off, so
memory-only storage is the default in every build and the development branch is opt-in as `D-15-N`
requires; name that flag in the `docs/07-frontend/frontend-security.md` storage table, which already
describes the dev behaviour and rates it Medium.
**Verify:** new test needed: test_memory_only_storage_is_the_default_without_the_dev_flag
**Related:** none.

**Evidence — `rg -n "USE_MEMORY_STORAGE|useDevelopmentStorage|sessionStorage.setItem" frontend/src/shared/auth/tokenStore.ts`** *(supports: "the dev branch is a mode-derived default")*:
```text
127:const USE_MEMORY_STORAGE = import.meta.env.PROD
128:let useDevelopmentStorage = !USE_MEMORY_STORAGE && isBrowser
195:  if (useDevelopmentStorage) {
196:    try {
197:      sessionStorage.setItem(TOKEN_KEY, token)
```

**Evidence — `docs/07-frontend/frontend-security.md`** *(supports: "the exposure is documented and accepted, not accidental")*:
```text
37:| **Production** | Module-level JS variable (`memoryToken`) | Lost on page reload/navigation | **Low** — not accessible via browser storage APIs |
38:| **Development** | `sessionStorage` (key: `access_token`) | Survives page refresh; cleared on tab close | **Medium** — accessible to any JS on the page |
```

## Distribution

| Severity | Count | IDs |
|---|---|---|
| CRITICAL | 0 | — |
| HIGH | 2 | SEC-201, SEC-202 |
| MEDIUM | 0 | — |
| LOW | 1 | SEC-203 |

**By audit block.** Block 1 (the password record and the browser-resident tier) → SEC-203; the stored
record itself is `$2b$12$` bcrypt, `bcrypt.checkpw` compares it, minting refuses more than 72 UTF-8 bytes
(`validate_password_or_raise`) while verification still truncates so stored credentials keep verifying,
and a change without a current value is refused (`422`, `loc: ["body","current_password"]`,
`type: "missing"`). Block 2 (short-lived credentials handed to another person) → SEC-201. Block 3
(credential material in every other sink) → no finding: the runtime log of the live instance contained
zero occurrences of the temporary password, of a submitted `current_password`, and of the administrator
password (three `grep -c` counts of 0); the retrieval handle is logged only as an eight-character prefix;
the durable processing-log message is a fixed class sentence, not exception text; `UserRead` carries no
hash and no response model serves `UserDB`. Block 4 (attempt bounds) → SEC-202; the inventory is the
matrix in Appendix B. Block 5 (unauthenticated inbound writes) → no finding: the seven operations the
live document exposes without a session are `GET /`, `GET /health`, `POST /auth/login`,
`POST /auth/login/form`, `POST /auth/refresh`, `POST /auth/register-request` and
`POST /client-errors`; the two that write anything beyond a counter are the registration request (an `EmailStr`
column, dual-bound at 3/hour per address and 30/hour per peer) and the client-error report (three named
fields, each truncated to 32 KiB, body declared-length refusal at 256 KiB, 100/hour per peer), and the
only read of component state, `/health/detailed`, resolves `require_admin_role`. Block 6 (untrusted
structure selecting what is read) → no finding: graph `config` is refused against
`GraphConfigDict.__annotations__`, filter keys are matched against the dashboard's declared filter
elements before any predicate is built, the managed package key is a registry lookup, and
`filter_name` on the filter-values read is a JSONB key scoped to a dashboard the caller already holds a
grant on. Block 7 (undecided failures) → no finding: the unhandled-exception handler returns a fixed
body and logs the trace server-side, the validation handler rebuilds each error from an allow-list so
`input` is never echoed (`SECB-1`), and no reachable failure shape varies with `ENV` (the `debug` flag
cannot reach the body because the `Exception` handler is installed on `ServerErrorMiddleware`). Block 8
(response headers per class) → no finding: every class observed on the live instance — `200` on `/health`
and `/`, `404`, `401`, `405`, a `400` CORS preflight rejection, and `/docs` — carried
`X-Content-Type-Options`, `X-XSS-Protection` and `Referrer-Policy`, the `500` handler stamps the same
three, and `Strict-Transport-Security` / `Content-Security-Policy` are added only at the production tier
(read statically); the framing control is assigned to nginx, which the production profile runs and the
development tier replaces with Vite, and no published path serves the SPA from this process without that
tier (the development app image carries no bundle; the production app image carries one but nginx is the
only published entry point). The unbounded `GET /health` and `GET /` are deliberate liveness and
identification contracts, not graded here.

## Cross-Finding Analysis

- **The hardened path is one path, and its neighbours did not inherit.** Login has an equal-cost dummy
  verification, a dual attempt bound and a cost-12 hash; the credential issued from the same service,
  and the credential checked two routes away, have neither the bound nor the care. SEC-201 keeps a
  second copy of the password that the hashed record deliberately does not, and SEC-202 re-opens the
  guessing channel the login bound closes — both are the login path's properties applied everywhere
  except next door.
- **A decision recorded as a shape is implemented as a default.** `D-15-C`/`D-15-D` = B names the store
  shape that SEC-201 reports as absent, and `D-15-N` names the opt-in flag that SEC-203 reports as
  absent. Both rulings are newer than the code they describe, so the findings are not drift between docs
  and code; they are rulings that have not landed.
- **Documentation is accurate and therefore not the lever.** `security-overview.md` says passwords are
  "never plaintext" of the *record*, which is true, and is silent on the credential at rest in the cache;
  the rate-limit table enumerates the credential sites plus two upload rows (one of which,
  `/upload/:dashboard_id/process`, no longer exists) and omits `change-password`; `frontend-security.md`
  rates the development store Medium. Updating prose would document all three exposures without changing
  any of them, so the fixes are code-side and the documents follow.
- **The amplifiers are already filed elsewhere.** SEC-202's worst case needs EXT-013 (no anonymous body
  ceiling before parsing) and OPS-020 (a trusted-proxy value that collapses per-peer keys into one
  bucket); neither is re-graded here, and neither is required for the finding to stand — the measured
  185 ms per bounded-size attempt is enough on its own.

## Fix Order

- **Dependencies:** SEC-201 before any change to the retrieval API, because the store's write and read
  contracts change together; SEC-202 and SEC-203 are independent of it and of each other.
- **Merge candidates:** None. SEC-201 and SEC-202 touch the same service but different credentials and
  different failure modes.
- **Conflicting evidence:** None. SEC-201's single-use property (observed: second retrieval `404`) and
  SEC-202's unbounded attempts are both true of the same build and do not condition each other.
- **Cross-phase conflicts:** the anonymous body ceiling is phase 07's (`EXT-013`), the counter's
  atomicity is phase 07's (`EXT-011`), and the peer identity behind every limiter is phase 10's
  (`OPS-020`); the issuance, delivery and lifetime of the temporary credential, and the revocation marker
  semantics, are phase 04's (`AUTH-011`, `AUTH-012`); the production edge and transport are phase 10's.
  None of these is re-filed here; each is named where it amplifies a finding above.
- **Rollout risk:** SEC-201 changes the store contract, so a token issued before the deploy is not
  readable after it — the ruling accepts a bounded loss window and requires the number to be stated in
  the release note, and `tests/api/test_temp_password_retrieval.py` (single-use, non-admin, store-fault
  `503`) must stay green. SEC-202 turns the Nth failure from `422` into `429`; the SPA's interceptor
  already treats `429` as a retryable rate limit rather than a session failure, and
  `tests/test_auth_api.py::TestRegistrationApprovalForcePasswordChange::test_password_change_wrong_current_password_returns_422`
  must stay green for the first failure. SEC-203 changes nothing on the wire; with the flag off in a
  development build a reload loses the in-memory token, which the silent-refresh-on-mount path restores.
  Adding a byte bound to `current_password` can refuse a client that pads the field, which no shipped
  caller does.

## Appendices

### Appendix A — the live instance used as evidence

```text
$ docker run -d --name sec15-app --network mkobi-test-playful-mountain-12c65f0a_test_network \
    -p 8011:8000 -v "<worktree>/src:/app/src:ro" \
    -e ENV=test -e DATABASE__HOST=test-db -e DATABASE__USER=postgres -e DATABASE__PASSWORD=test_password \
    -e DATABASE__DBNAME=bidb_test -e REDIS__HOST=test-redis -e REDIS__PORT=6379 \
    -e JWT__SECRET_KEY=test_jwt_secret_key_for_integration_tests_32_chars \
    -e LOGGING__JSON_LOGGING=true -e LOGGING__LOG_FILE=/tmp/app-runtime.log \
    mkobi-test-playful-mountain-12c65f0a-test-app:latest uvicorn mkobi.main:app --host 0.0.0.0 --port 8000
df6ccb2012f5618c932345724c6f843fa02460d7665a108301f624280393298b
… "Database schema initialized at revision: 000000000006"
… "Admin user created: test-admin@example.com"
… "Application initialized successfully"
```
*(supports: the runtime observations in SEC-201, SEC-202 and the block 3/5/7/8 verdicts; the container was removed after the probes)*

### Appendix B — surface × bound matrix, derived from the live document

```text
GET  /                              no session, no bound   read-only identification
GET  /health                        no session, no bound   one SELECT 1 per call
GET  /health/detailed               require_admin_role     admin only
POST /auth/login                    dual 5/5min per email, 50/5min per peer
POST /auth/login/form               dual (same handler)
POST /auth/refresh                  dual 10/5min per cookie digest, 100/5min per peer (only when a cookie is presented)
POST /auth/register-request         dual 3/hour per email, 30/hour per peer
POST /client-errors                 single 100/hour per peer
POST /auth/change-password          NONE                   SEC-202
POST /upload/{dashboard_id}         single 100/hour per user
POST /dashboards/{id}/ingestion-batches/{id}/…  per-actor bound in IngestionBatchService
everything else                     session required; bounded only by the session
```
*(supports: "the surfaces that admit a caller without a session, and the one credential-checking surface with no bound")*

### Appendix C — limits of this report, and deferrals with owners

- **Not observed:** a production-mode instance. The `Content-Security-Policy` and
  `Strict-Transport-Security` branch in `SecurityHeadersMiddleware` is read, not run; the production edge,
  its rendered policy and TLS are phase 10's.
- **Not observed:** a browser reading `sessionStorage` in a development build. SEC-203 is a static proof
  (`USE_MEMORY_STORAGE = import.meta.env.PROD`, the `storeToken` write, the dev Dockerfile's `npm run
  dev`), corroborated by the shipped Vitest file, which passes against the same premise (`22 passed`).
- **Not observed:** the sixth login attempt's `429`. The bound is read from `_handle_login` and pinned by
  `tests/test_rate_limiting.py`; re-running it would have consumed the peer quota the SEC-202 probes also
  use.
- **Deferred to phase 07:** the anonymous body ceiling and the fact that FastAPI parses a body before any
  handler runs (`EXT-013`), and the read/compare/increment race inside `AsyncRateLimiter.check_rate_limit`
  (`EXT-011`). Both amplify SEC-202; neither is re-graded here.
- **Deferred to phase 10:** the trusted-proxy value that decides whether `request.client.host` is the real
  peer (`OPS-020`); where it is wrong, every per-peer key in Appendix B collapses into one bucket.
- **Deferred to phase 04:** the issuance, delivery and lifetime of the temporary credential and the
  revocation-marker semantics (`AUTH-011`, `AUTH-012`); SEC-201 reports the at-rest form only.
- **Recorded, not filed:** the `StarletteHTTPException` handler maps an unlisted status to
  `INTERNAL_ERROR`, so `405` answers `{"status":405,"code":"INTERNAL_ERROR"}`. It discloses nothing
  internal and belongs to the error-contract phase, so it is noted here rather than graded against this
  baseline.
- **Recorded, not filed:** `GET /health` runs one `SELECT 1` and is unauthenticated and unbounded by
  design; it is the liveness contract the container healthcheck and the edge gate on, so it is not
  treated as a block 4 gap.

