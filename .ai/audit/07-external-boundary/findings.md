---
phase: "07"
phase_name: "external-boundary"
id_prefix: "EXT"
mode: "problems-only"
report_status: "draft"
severity_taxonomy: ".kilo/commands/audit/phases/07-audit-external-boundary.md#severity-taxonomy"
code_ref: "d7ff8516"
---

# Audit Findings — EXTERNAL-BOUNDARY

## Summary

Five problems were found. One is severe: the protection that is supposed to cap repeated
sign-in and registration attempts at a fixed number can be exceeded by sending those
attempts at the same moment, so the only barrier to password guessing is weaker than the
product documents. Two further problems make shared-office sign-ins fail earlier than
advertised and let an unauthenticated caller force the server to hold very large request
bodies; the last two are low-impact dependency and request-hygiene drift. Nothing exposes
credential material or destroys stored data.

## Scope

**Examined:** the outbound boundary (whether any component initiates a connection to a host it does not control, and every declared mechanism that could carry one), the derived request-path dependency set and each dependency's blast radius, the rate-limit guard's failure direction and its use across all six call sites, the aggregate ingress budget and the deployed process/replica arithmetic, degraded results and their readers, batch-failure isolation and record/effect ordering on the managed publication path, the anonymous ingress surface and its published description, the request-boundary validation convention across every write model, and what an untrusted body is written to the log as.

**Tools:** `git`, PowerShell `Select-String` (the `rg`-equivalent available in this session), `python -c` (module import, OpenAPI/identifier scans), direct reads of the pinned FastAPI source in `.venv`, and static inspection of `docker/Dockerfile`, `docker/docker-compose.yml`, `docker/nginx/nginx.conf.template` and `uv.lock`. No project gate was re-run; this phase changes no code.

**Not verified:** no Redis, PostgreSQL or full stack was started, so no outage, concurrency or large-body reproduction was executed; the actual subnet Docker assigns to `mkobi_default` was not observed (no `mkobi` network exists on this host), so the shipped `FORWARDED_ALLOW_IPS` default could not be matched to it; the four-worker deployment was derived from `docker/Dockerfile` and the base Compose file, not from a running container; the PostgreSQL connection ceiling, the per-process pool multiplication and the edge's own rate-limiting posture are owned by other phases and are recorded as out of scope, not re-graded.

<!-- FORBIDDEN
     - line numbers as locators; Effort / Owner / Target Date / Likelihood / CVSS / R# numbering
     - a field restating what the #### heading or index row carries: ID, Title, Severity, Status
     - a passing check dressed as a finding; "Fixed" or "Verified" as a report_status
     - renaming a shipped test so a finding goes away
     - a Fix that names no target symbol — "be more careful" is not a fix
-->

## Findings

| ID | Severity | Anchor | Title |
|---|---|---|---|
| EXT-011 | HIGH | `core/security.py::AsyncRateLimiter.check_rate_limit` | The abuse counter is read, compared and incremented in separate round trips, so simultaneous auth attempts are admitted past the configured bound |
| EXT-012 | MEDIUM | `core/security.py::AsyncRateLimiter.check_rate_limit` | The counter's TTL is refreshed on every allowed request, so the documented "N per window" becomes a cumulative cap under steady traffic |
| EXT-013 | MEDIUM | `api/routes/client_errors.py::enforce_declared_content_length` | The anonymous body ceiling and the request rate limit run after FastAPI has buffered and decoded the body, so neither bounds the read; login has no guard at all |
| EXT-014 | LOW | `pyproject.toml::"tenacity>=9.1.4"` | Six direct runtime dependencies have no `src/` consumer; the outbound capability they imply does not exist |
| EXT-015 | LOW | `models/dashboard.py::DashboardCreate` | The write-boundary models disagree on undeclared fields: create silently drops a caller's typo while its update sibling refuses it |

#### EXT-011 — [HIGH] The abuse counter is read, compared and incremented in separate round trips, so simultaneous auth attempts are admitted past the configured bound

**Anchor:** `core/security.py::AsyncRateLimiter.check_rate_limit`
**Anchor:** `api/routes/auth.py::_enforce_dual_rate_limit`
**Anchor:** `api/routes/client_errors.py::report_client_error`
**Anchor:** `services/ingestion_batch_service.py::IngestionBatchService.upload_member`
**Disambiguator:** `"attempts = await self._redis.get(key)"`
**Checked:** static
**Why this band:** a guard that exists to bound credential guessing admits requests past its bound and the guesses cannot be withdrawn afterwards — the HIGH band's "a guard that permits where it was meant to bound", with no self-healing path once the burst has been served. Not CRITICAL: nothing is exposed or destroyed, and the over-admission is bounded by the width of one burst, not permanent. Not MEDIUM: this is a bypass of the control, not a degraded availability outcome.
**Problem:** `check_rate_limit` performs a `GET`, compares the value in Python, and only then issues `INCR`+`EXPIRE` in a pipeline. The two operations are separated by an `await`, so two requests on the same event loop (or on different uvicorn workers against the shared Redis) can both read the pre-burst value and both be admitted before either increment lands. On a fresh key every interleaved request reads `None`, passes the comparison at the guard, and increments. The pipeline makes the *write* batch atomic; it does not make the *check-and-write* atomic. No `WATCH`, `SET NX`, Lua `EVAL` or `INCR`-first comparison exists in the module.
**Repro:** static. (1) Read `AsyncRateLimiter.check_rate_limit`: the value is fetched on one line, compared on the next, and incremented only after `await pipeline.execute()`. (2) Because the fetch is awaited, another task scheduled on the same loop runs its own fetch before the first task resumes. (3) A fresh key therefore has all `N` simultaneous logins read the same absent value and return `(True, None)`; the counter becomes `N` only afterwards. (4) The same pattern is reached by the peer check and the identifier check of every auth site, by `POST /client-errors`, by the legacy upload route and by the managed member upload.
**Impact:** an unauthenticated attacker who can send parallel requests gets an unbounded-per-burst number of password guesses instead of the documented five per account per 300 s (and instead of the peer ceiling of fifty). The same bypass weakens registration-request flooding, client-error reporting and upload attempt limits. The on-call developer sees a green rate-limit test suite because the shipped rate-limit tests drive the limiter one call at a time.
**Root cause:** check-then-act across an `await`, implemented with two independent Redis commands rather than one server-side atomic operation.
**Fix:** make the check-and-increment one operation in `AsyncRateLimiter.check_rate_limit` (and its unused synchronous twin `RateLimiter.check_rate_limit`): either a Lua script that reads, compares and increments with the TTL set only on creation, or an `INCR`-first implementation that refuses when the returned value exceeds `max_attempts` and reads `TTL` for `Retry-After`; route both the peer and identifier checks of `_enforce_dual_rate_limit` through it.
**Verify:** new test needed: `test_concurrent_login_attempts_do_not_exceed_identifier_bound`
**Related:** EXT-012, EXT-013
**Blocking tests:** `tests/test_rate_limiting.py::TestAsyncRateLimiterUnit` and `tests/test_auth.py` drive the limiter one call at a time and assert only the sequential 5-then-block shape; they stay green under the fix, but the `MockRedis`/`MockPipeline` doubles in `tests/conftest.py` do not model an atomic command and must be extended, not reinterpreted.

**Evidence — the read, the comparison and the write are separate awaits** *(supports: "the counter is not atomic")*:
```text
src/mkobi/core/security.py:138:            attempts = await self._redis.get(key)
src/mkobi/core/security.py:139:            if attempts is not None and int(str(attempts)) >= max_attempts:
src/mkobi/core/security.py:140:                ttl_remaining = await self._redis.ttl(key)
src/mkobi/core/security.py:141:                logger.warning("Rate limit exceeded for key: %s", key)
src/mkobi/core/security.py:142:                return False, ttl_remaining if ttl_remaining > 0 else ttl
src/mkobi/core/security.py:144:            async with self._redis.pipeline() as pipeline:
src/mkobi/core/security.py:145:                await pipeline.incr(key)
src/mkobi/core/security.py:146:                await pipeline.expire(key, ttl)
src/mkobi/core/security.py:147:                await pipeline.execute()
src/mkobi/core/security.py:148:            return True, None
```

**Evidence — no atomic compare-and-increment primitive exists in the module** *(supports: "no WATCH/SET NX/EVAL")*:
```text
$ Select-String -Path src/mkobi/core/security.py -Pattern '\b(eval|evalsha|watch|unwatch|setnx)\b'
---no atomic primitive above---
```

#### EXT-012 — [MEDIUM] The counter's TTL is refreshed on every allowed request, so the documented "N per window" becomes a cumulative cap under steady traffic

**Anchor:** `core/security.py::AsyncRateLimiter.check_rate_limit`
**Anchor:** `core/security.py::RateLimiter.check_rate_limit`
**Disambiguator:** `"pipeline.expire(key, ttl)"`
**Checked:** static
**Why this band:** the guard now refuses legitimate callers well inside the rate the product advertises — a bounded availability defect (MEDIUM). Not HIGH: it refuses rather than permits, and it self-clears after a quiet window. Not LOW: a shared egress is locked out periodically at ordinary traffic, not only at the advertised ceiling.
**Problem:** the allowed path unconditionally calls `EXPIRE` on every increment. If a key is used at a rate below `max_attempts` per window, every allowed request moves the expiry forward, so the counter never decays while traffic continues. The documented "5/300 s per identifier, 50/300 s per peer" (`docs/01-auth/auth-api.md`, *Rate limiting*) is therefore a fixed-window contract that the code does not implement; the same is true for `upload:{user_id}` and `client-errors:{client_ip}` at 100/3600 s.
**Repro:** static trace. (1) A shared egress sends one login per minute, each for a different account; each is allowed, so each performs `INCR` and resets the *peer* key's TTL to 300 s. (2) At minute 50 the peer counter reaches 50; minute 51 is refused even though the peer's rate is one tenth of the advertised 50-per-300 s. (3) The lockout ends 300 s after the *last allowed* request (around minute 54), then the cycle repeats. (4) For a user uploading one file every five minutes, the 100/3600 upload counter reaches 100 after about 8 h 20 min and refuses an upload the documented rate would admit, then refuses for an hour.
**Impact:** an office behind one NAT gets periodic five-minute sign-in lockouts at rates well under the advertised ceiling; a regular uploader is locked out of the upload path for an hour after a normal day of intermittent work. Support sees a 429 that is correct per the code but not per the published contract.
**Root cause:** a fixed window implemented with a TTL refresh on every increment instead of a TTL set once when the counter is created.
**Fix:** in `AsyncRateLimiter.check_rate_limit` (and `RateLimiter.check_rate_limit`), set the expiry only when the increment creates the key, and leave an existing key's TTL untouched; alternatively use a true sliding-window or token-bucket structure and publish its semantics. Keep `Retry-After` as the remaining `TTL`.
**Verify:** new test needed: `test_rate_limit_window_expires_while_traffic_continues`
**Related:** EXT-011
**Blocking tests:** the existing tests never advance the TTL — `tests/conftest.py::MockRedis` stores `_ttls[key] = ttl` and `get` ignores it, so no shipped test can observe the reset. A TTL-aware double is a remediation blocker for the test, not for the finding.

**Evidence — the guard resets the window on every allowed request** *(supports: "the TTL is refreshed, not fixed")*:
```text
src/mkobi/core/security.py:144:            async with self._redis.pipeline() as pipeline:
src/mkobi/core/security.py:145:                await pipeline.incr(key)
src/mkobi/core/security.py:146:                await pipeline.expire(key, ttl)
src/mkobi/core/security.py:147:                await pipeline.execute()
```

**Evidence — the test double cannot expire a key, and the tests only count sequentially** *(supports: "no shipped test observes the window")*:
```text
tests/conftest.py:413:    async def get(self, key):
tests/conftest.py:414:        return self._data.get(key)
tests/conftest.py:450:    async def expire(self, key, ttl):
tests/conftest.py:451:        self._ttls[key] = ttl

tests/test_rate_limiting.py:593:        for i in range(5):
tests/test_rate_limiting.py:597:        # 6th request should be blocked
tests/test_rate_limiting.py:599:        assert allowed is False, "6th attempt should be blocked"
```

#### EXT-013 — [MEDIUM] The anonymous body ceiling and the request rate limit run after FastAPI has buffered and decoded the body, so neither bounds the read; login has no guard at all

**Anchor:** `api/routes/client_errors.py::enforce_declared_content_length`
**Anchor:** `api/routes/client_errors.py::report_client_error`
**Anchor:** `models/auth.py::LoginRequest`
**Anchor:** `api/routes/auth.py::login`
**Disambiguator:** `"content-length"`
**Checked:** static
**Why this band:** the in-application ceiling on an anonymous body does not bound the resource it was written to bound; an unauthenticated caller can make one process hold up to the edge's per-request cap, and malformed bodies are never counted by the rate limit (MEDIUM, bounded resource/operability gap). Not HIGH: the edge still caps a single request at 512 MiB and the outcome is memory/CPU pressure rather than a silent correctness or credential failure. Not LOW: an anonymous caller can exhaust the single app container.
**Problem:** FastAPI reads and JSON-decodes the whole request body before it solves any dependency. `enforce_declared_content_length` is attached as `dependencies=[Depends(...)]`, so it runs after that read; it can change the response to 413, but it cannot prevent the buffering or the JSON decode. The project's own `AdmissionJsonGuardRoute` states this ordering and uses a route class for the batch admission path precisely because a `Depends` is too late. `POST /api/v1/auth/login`, `/auth/login/form` and `/auth/register-request` have no equivalent guard at all, and `LoginRequest.password` has no length or byte bound; the edge's `client_max_body_size` (512 MiB by default) is their only ceiling. The client-error documentation (`docs/08-security/client-error-reporting.md`, §1) claims that a declared oversized body is refused "before its values are parsed" — true only of Pydantic model validation; the JSON document has already been parsed.
**Repro:** static. (1) The installed FastAPI `routing.py` calls `body_bytes = await request.body()` and then `await request.json()` before `solve_dependencies`; dependencies are solved afterwards. (2) `client_errors.py` declares `enforce_declared_content_length` only as a dependency of `report_client_error`, so a `POST /api/v1/client-errors` with a chunked 300 MiB body and no `Content-Length` is fully buffered and decoded before the guard returns (it has no declared length to check). (3) A declared `Content-Length` above 262 144 is answered 413, but only after the same buffering. (4) `POST /api/v1/auth/login` with a 300 MiB `password` is buffered, accepted by `EmailStr` (the email is the only validated field), and only then reaches `verify_password`, which truncates it to 72 bytes. (5) `nginx` allows 512 MiB on `/api`, sized above the authenticated upload ceiling, so it does not substitute for a per-path bound. (6) A body that fails validation never reaches the handler and therefore never increments the rate-limit counter.
**Impact:** an unauthenticated caller can drive the single app container (1 GiB memory limit, four workers) toward memory exhaustion, forced garbage collection or an OOM kill, and can consume bandwidth, without ever holding a credential. If the container is killed, every surface is down until the restart; the liveness probe only checks the database, so a memory-pressure death is not distinguishable from a normal restart by the probe alone.
**Root cause:** the byte-bound decision was placed in a dependency, which FastAPI solves after the body read, while the edge cap was sized for authenticated uploads rather than anonymous JSON; the auth request model has no field cap either.
**Fix:** enforce the ceiling before the parser, either with a new `RequestBodyLimitMiddleware` (an ASGI middleware in `core/` that counts `receive` events against a configured limit and returns the existing RFC 9457 413, registered in `create_app`) or by applying a route class like `AdmissionJsonGuardRoute` to every anonymous JSON route; additionally give `LoginRequest.password` and `ChangePasswordRequest.current_password` a `max_length`/byte validator as defense in depth. Keep the upload and managed-member paths exempt because they stream their own bounded artefacts.
**Verify:** new test needed: `test_anonymous_json_body_is_refused_before_it_is_buffered`
**Related:** EXT-011, EXT-012
**Blocking tests:** `tests/test_client_errors.py` asserts the 413 for a declared oversized body and the per-field truncation, both of which must stay true; `tests/test_streaming_size_limit.py` proves a header-only check does not bind a streamed body, so the fix must act on the delivered bytes, not the header.

**Evidence — the guard is a dependency, and the rate limit is inside the handler** *(supports: "both run after the body is parsed")*:
```text
src/mkobi/api/routes/client_errors.py:30:async def enforce_declared_content_length(request: Request) -> None:
src/mkobi/api/routes/client_errors.py:87:    dependencies=[Depends(enforce_declared_content_length)],
src/mkobi/api/routes/client_errors.py:89:async def report_client_error(payload: ClientErrorPayload, request: Request) -> None:
src/mkobi/api/routes/client_errors.py:108:    allowed, retry_after = await rate_limiter.check_rate_limit(rate_limit_key, max_attempts=100, ttl=3600)
```

**Evidence — FastAPI 0.136.3 (installed dependency, not a repository file) reads and decodes the body before solving dependencies, and this project already knows it** *(supports: "a Depends cannot enforce a byte budget ahead of the parser")*:
```text
site-packages/fastapi/routing.py:409:                body_bytes = await request.body()
site-packages/fastapi/routing.py:422:                                    json_body = await request.json()
site-packages/fastapi/routing.py:457:        solved_result = await solve_dependencies(

src/mkobi/api/routes/ingestion_batches.py:82:    FastAPI decodes a JSON body *before* it solves any dependency, so a
src/mkobi/api/routes/ingestion_batches.py:96:            await _receive_within_budget(request, budget)
src/mkobi/api/routes/ingestion_batches.py:126:    route_class_override=AdmissionJsonGuardRoute,
```

**Evidence — the anonymous login body has no field cap and the edge cap is sized for uploads** *(supports: "login's only ceiling is the edge")*:
```text
src/mkobi/models/auth.py:13:    email: EmailStr
src/mkobi/models/auth.py:14:    password: str

docker/nginx/nginx.conf.template:47:        client_max_body_size ${NGINX_CLIENT_MAX_BODY_SIZE};
docker/nginx/nginx.conf.template:70:        location /api {
```

#### EXT-014 — [LOW] Six direct runtime dependencies have no `src/` consumer; the outbound capability they imply does not exist

**Anchor:** `pyproject.toml::"tenacity>=9.1.4"`
**Anchor:** `pyproject.toml::"httpx>=0.28.1"`
**Anchor:** `pyproject.toml::"requests>=2.33.1"`
**Anchor:** `pyproject.toml::"asgiref>=3.11.1"`
**Anchor:** `pyproject.toml::"pyjwt>=2.12.1"`
**Anchor:** `pyproject.toml::"plotly>=5.20.0"`
**Disambiguator:** `"tenacity>=9.1.4"`
**Checked:** ran
**Why this band:** a declared dependency the code does not implement, with no runtime consequence today beyond image size, scan surface and a misleading capability inventory (LOW). Not MEDIUM: nothing behaves differently at runtime.
**Problem:** the production dependency set declares six direct distributions that no module under `src/` imports. `httpx` is used only by the test tier, `requests` only arrives transitively through the dev `testcontainers`/`docker` chain, `tenacity` is a retry helper with no retry call site, `pyjwt` sits beside the actually used `python-jose`, `asgiref` is a Django async helper in a non-Django stack, and `plotly` appears in `src/` only as the layout-template literal `"plotly_white"`. The outbound-boundary inventory is empty (Appendix B), so none of these is a deliberately loaded outbound capability.
**Repro:** (1) `Select-String` over every `src/**/*.py` file for `^\s*(import|from)\s+(httpx|tenacity|jwt|asgiref|plotly|requests)\b` returns no matches; the only `plotly` hit is `config.py`'s `template: str = "plotly_white"`. (2) `uv.lock` shows `requests` under the dev `docker` package, and `uv.lock`'s `[package.metadata] requires-dist` shows all six declared directly.
**Impact:** the release engineer ships a larger image and a wider vulnerability-scan surface than the code needs, and the dependency list reads as if the service had outbound HTTP, retry and JWT capability it does not exercise. The next maintainer cannot tell capability from residue.
**Root cause:** manifest residue left when the startup gate was split; the SPEC records it as hand-over `HO-7`, owned by phase 01, and deliberately did not edit `pyproject.toml` in the external-boundary remediation.
**Fix:** remove the unused entries from `[project].dependencies` and keep `httpx` in `[dependency-groups].dev` where the test client needs it; keep `python-jose` while it is the used JWT library. Regenerate `uv.lock` and re-run the dependency scan.
**Verify:** new test needed: `test_runtime_manifest_has_no_unreferenced_distribution`
**Related:** HO-7; historical `EXT-009` (startup-gate certification)
**Blocking tests:** `tests/test_startup_dependency_gate.py` asserts these names are **not** in `APP_REQUIRED_MODULES`/`WORKER_REQUIRED_MODULES`; it does not read `pyproject.toml`, so it does not block the manifest cleanup. `tests/test_task_queue.py::TestServicesDoNotImportRq` likewise stays green.

**Evidence — the declarations and the empty import set** *(supports: "six declared, none imported")*:
```text
pyproject.toml:22:"plotly>=5.20.0",
pyproject.toml:25:"httpx>=0.28.1",
pyproject.toml:29:"requests>=2.33.1",
pyproject.toml:32:"asgiref>=3.11.1",
pyproject.toml:33:"pyjwt>=2.12.1",
pyproject.toml:35:"tenacity>=9.1.4",

$ Get-ChildItem src -Recurse -Filter *.py |
    Select-String -Pattern '^\s*(import|from)\s+(httpx|tenacity|jwt|asgiref|plotly|requests)\b'
matches-above
```

**Evidence — `requests` is only a transitive of the dev tooling, `plotly` only a template name** *(supports: "residue, not capability")*:
```text
uv.lock:451:name = "docker"
uv.lock:456:    { name = "requests" },
uv.lock:798:    { name = "testcontainers", extra = ["redis"] },

src/mkobi/config.py:1541:        template: str = "plotly_white"
```

#### EXT-015 — [LOW] The write-boundary models disagree on undeclared fields: create silently drops a caller's typo while its update sibling refuses it

**Anchor:** `models/dashboard.py::DashboardCreate`
**Anchor:** `models/layout.py::LayoutCreate`
**Anchor:** `models/layout.py::LayoutUpdate`
**Anchor:** `models/user.py::UserUpdateRequest`
**Disambiguator:** `"Model for creating new dashboard"`
**Checked:** static
**Why this band:** the exception is undocumented and produces a success response for a request that did not apply a field (LOW). Not MEDIUM: the server state is not corrupted and the silent drop is a client error, not a server-side correctness failure.
**Problem:** the project's documented write-boundary rule is `extra="forbid"` on route-facing request models (`GraphCreate`, `GraphUpdate`, `DashboardUpdate`, `ProcessingConfigUpdate`). The create siblings and several other write models declare no `extra` policy, so Pydantic's default `ignore` drops an undeclared key. A `POST /api/v1/dashboards/` with `{"name": "Sales", "config": {"graph_types": ["bar"]}, "descrption": "typo"}` answers 201 with a dashboard whose description is null; the same typo on `PUT /api/v1/dashboards/{id}` answers 422. `LayoutCreate`/`LayoutUpdate` and `UserUpdateRequest` share the create-side gap. The exception is not recorded per model.
**Repro:** static. (1) `DashboardCreate.model_config` supplies `from_attributes` and an example but no `extra`; `DashboardUpdate.model_config` supplies `extra="forbid"`. (2) `LayoutCreate`/`LayoutUpdate` supply no `extra`; `UserUpdateRequest` supplies none. (3) The OpenAPI document therefore publishes `additionalProperties` absent/false inconsistently across sibling operations.
**Impact:** an external consumer (or a hand-written request) gets a success response that did not apply the field it sent, and only discovers it when the created resource reads back with defaults; support cannot tell a dropped field from an omitted one. The generated frontend client masks the problem for first-party use, which is why it has survived.
**Root cause:** the `DP-5` remediation was scoped to four named models and declared the policy per model rather than at a shared base (a shared base was unsafe because a parent's `extra` policy propagates into nested `TypedDict` fields, as the SPEC records); the remaining models were never dispositioned.
**Fix:** declare `extra="forbid"` on `DashboardCreate`, `LayoutCreate`, `LayoutUpdate`, `UserUpdateRequest` and `UserUpdateActiveRequest` (and the remaining write models) individually, or record each exception in the API documentation and in the published schema. Do not move the policy to a shared base.
**Verify:** new test needed: `test_create_and_update_reject_the_same_undeclared_field`
**Related:** SPEC row 3.40 (`DP-5`), boundary-model strictness (phase 08)
**Blocking tests:** `tests/test_dashboards_api.py::test_undeclared_filter_keys_survive_a_save_round_trip` asserts that undeclared keys on a **nested filter element** survive create → read; that is `DashboardFilterConfig`'s deliberate `extra="allow"` and must stay green, so the fix may forbid only the top-level `DashboardCreate` fields and must not override the nested filter model. `tests/test_layouts.py` and `tests/test_admin_user_management.py` exercise the other bodies and assert no unknown-key tolerance at the top level.

**Evidence — the same request shape forbids on update and ignores on create** *(supports: "the policy disagrees between siblings")*:
```text
src/mkobi/models/dashboard.py:133:class DashboardCreate(BaseModel):
src/mkobi/models/dashboard.py:152:    model_config = ConfigDict(
src/mkobi/models/dashboard.py:153:        from_attributes=True,
src/mkobi/models/dashboard.py:219:class DashboardUpdate(BaseModel):
src/mkobi/models/dashboard.py:227:    model_config = ConfigDict(
src/mkobi/models/dashboard.py:228:        extra="forbid",
```

**Evidence — the other write models carry no `extra` policy** *(supports: "create/update siblings are undocumented exceptions")*:
```text
src/mkobi/models/layout.py:48:class LayoutCreate(LayoutBase):
src/mkobi/models/layout.py:66:class LayoutUpdate(BaseModel):
src/mkobi/models/layout.py:72:    model_config = ConfigDict(
src/mkobi/models/user.py:158:class UserUpdateRequest(BaseModel):
src/mkobi/models/user.py:163:    model_config = ConfigDict(
```

## Distribution

| Severity | Count | Findings |
|---|---|---|
| CRITICAL | 0 | — |
| HIGH | 1 | EXT-011 |
| MEDIUM | 2 | EXT-012, EXT-013 |
| LOW | 2 | EXT-014, EXT-015 |

| Audit block | Result |
|---|---|
| 1. Whether an outbound boundary exists | No outbound call exists; EXT-014 records the unused mechanism declarations |
| 2. Derived dependency set and blast radius | No finding (inventory and blast radius in Appendix C) |
| 3. Guard failure direction | No finding (declared value, documented and uniform across all six sites) |
| 4. Aggregate ingress budget | EXT-011, EXT-012 (the mechanism, not the topology); peer identity and edge ownership are 04/10 |
| 5. Degraded result a consumer cannot tell apart | No finding (fallback inventory in Appendix A, block 5) |
| 6. Batch isolation and record/effect ordering | No finding (publication is one transaction; per-member failure is recorded; re-runs are generation/token-scoped) |
| 7. Anonymous ingress surface and published description | No finding beyond EXT-013 (surface in Appendix D) |
| 8. Which boundaries validate and which defer | EXT-015 |
| 9. The untrusted body as logged | EXT-013 (the volume bound); the log content is bounded and JSON-escaped (Appendix A, block 9) |

## Fix Order

- **Dependencies:** EXT-011 and EXT-012 are one rewrite of `AsyncRateLimiter.check_rate_limit`; land them together so the counter is both atomic and fixed-window. EXT-013's pre-parse middleware is independent of that rewrite but should land after it, because a rejected oversized body then never reaches the rate-limit counter at all. EXT-014 and EXT-015 are independent.
- **Merge candidates:** EXT-011 and EXT-012 share the root cause "the window is implemented as a read and two writes"; EXT-013 and EXT-012 both concern what the counter actually bounds. EXT-015 shares its root cause with the `DP-5` decision (per-model policy) but is a separate change.
- **Conflicting evidence:** None. The `FORWARDED_ALLOW_IPS` documentation and the shipped default agree; the PostgreSQL pool figure that exceeds `max_connections` is already recorded by phase 03 and is not re-graded here.
- **Cross-phase conflicts:** EXT-014 is hand-over `HO-7`, owned by phase 01. The edge's `client_max_body_size` and any `limit_req` policy are phase 10's; this report files only the missing application-side pre-parse bound. The identity a bound is keyed on (the peer, the digest, whether the caller can choose it) is phase 04's. Whether a surface is rate-bounded at all is phase 15's.
- **Rollout risk:** EXT-011 — the atomic form must preserve the `(allowed, retry_after)` contract and both failure arms; the `MockRedis`/`MockPipeline` doubles need the new primitive while the sequential assertions must stay green. EXT-012 — changing when the TTL is set changes the window for keys already in Redis; do not flush them, and keep `Retry-After` as the remaining `TTL`. EXT-013 — a global middleware would also cap the authenticated 100 MiB upload and managed member upload; scope it to the anonymous JSON routes or set the ceiling above the upload caps, and keep the 413 body RFC 9457. EXT-014 — `prod` builds with `uv sync --frozen --no-dev`, so moving `httpx` to the dev group is safe; removing `requests` must not break the dev `testcontainers` chain, and the lock and scan must be regenerated. EXT-015 — adding `forbid` to create/update models can reject a client that sends a tolerated extra today; declare it per model, never on a shared base, and keep the seeded-config read path green.

## Appendices

### Appendix A — Coverage record per audit block

**Block 1 — outbound boundary: no call exists; residue is EXT-014.** The inventory (Appendix B) searches every `src/**/*.py` for the standard client libraries, `socket.`, `urlopen` and `fetch(` call sites. The only network clients are the PostgreSQL driver, `redis`/`rq` (internal hosts) and `magic`'s local library; the only `urllib` import is `urllib.parse` for URL construction. No declared client library or retry helper is reached: `tenacity` has no call site, `httpx` is test-only and `requests` is a dev-transitive. The startup gate (`startup.py::APP_REQUIRED_MODULES`) is consistent with that (it certifies only libraries the entrypoints import). No library is load-bearing and unreached, so the block's "decision or residue" verdict is residue, filed as EXT-014.

**Block 2 — derived dependency set and blast radius: no finding.** Derived from the call sites, not the docs: PostgreSQL (every authenticated read/write and `/health`), Redis (revocation reads, every rate-limit site, the temporary-password store, the reconciler lease and the RQ producer), the filesystem (the managed staging root under `app_data`, the legacy upload staging tree and the image's SPA bundle) and the RQ worker process (all background processing). PostgreSQL is a hard dependency of every data surface and `/health`; Redis is a hard dependency of every authenticated request because the revocation read fails closed, and of the three rate-limited auth sites because the limiter fails closed — both are documented and accepted (`DP-1`, `SECB-4`). The worker's outage leaves jobs queued, not failed, and the worker healthcheck observes the registry rather than the broker. The dependencies are genuinely independent processes but share one Docker host and one `app_data` volume; the storage-residence consequence is phase 06's. The per-process database pool arithmetic (4 workers × 30 + the worker) is phase 03's; its documented ceiling is not re-graded here.

**Block 3 — the guard's failure direction: no finding.** `AsyncRateLimiter` takes `fail_closed` as a constructor argument defaulting to `True`; every one of the six production call sites passes `config.rate_limiter_fail_closed`, whose default is `True` and which both Compose tiers forward. A Redis fault returns `(False, ttl)` on the fail-closed arm and `(True, None)` on the fail-open arm; the direction is a declared value, documented in `docs/SPEC.md`, `docs/08-security/security-overview.md`, `docs/10-deployment/security-checklist.md` and the auth API. No surface reaching the guard uses a different setting. The "raises instead of bounds" failure mode does not occur.

**Block 4 — aggregate ingress budget: EXT-011 and EXT-012, not a topology multiplication.** The bounds that exist are the dual auth bounds, the `client-errors` peer bound, the legacy `upload:{user}` bound and the managed `managed-upload:{user}` bound, all in the same Redis database. The counters are shared across processes; the deployed topology is one `app` container running four uvicorn workers (the `prod` stage's `CMD`) plus one `rq-worker` and one `nginx`, so a correct counter aggregates correctly. The defect is in the counter's mechanism (read/compute/write and a refreshed TTL), not in a per-process budget. The peer identity and the edge's own rate policy are phase 04/10; the actual Docker subnet could not be observed here (no `mkobi` network exists on this host), so the `FORWARDED_ALLOW_IPS` default is recorded as unverified rather than graded.

**Block 5 — degraded results: no finding.** The fallback set is small and each is distinguishable by its consumer: the temporary-password `store` returns a `bool` that becomes the response's `credential_stored`; `retrieve` raises a typed store fault that the route maps to 503, distinct from a spent/missing token's 404; the reconciler's `lease_state`/`last_success_at`/`unprotected_ticks` separate "dead loop" from "idle loop" and "redis unreachable" from "another replica holds the lease"; `/health` is deliberately database-only and `/health/detailed` publishes Redis and static-file state without moving liveness, and the docs state that choice. The only "same words for different states" is `/health`'s single 503 verdict for any database failure, which is documented and intentional (the operator detail is in the log and in `/health/detailed`'s component). The `filter-values` endpoint returns an empty list for an unknown filter name and declares a 404 it never produces; that is a contract-shape nit (phase 08/12 own the refusal class) and no consumer currently distinguishes the two states, so it is recorded here rather than promoted to a finding.

**Block 6 — batch isolation and ordering: no finding.** The managed publication is one transaction in `publish_prepared`: target lock, state transition, staged writes, filter values, revision and terminal `COMPLETED` all commit together or roll back together; `store_prepared` executes its chunked upserts inside the caller's transaction and rolls back on the first failure. A member's preparation failure is recorded per member (`record_member_failure`) and the batch settles `FAILED`; a sibling already `PREPARED` keeps its status, so a reader can tell how far preparation got. A redelivery gets a new generation and token, and every staged artifact is namespaced by `generations/<generation>/<token>/`, so a later run cannot collide with the residue of an earlier one. The legacy path writes the `COMPLETED` row in the same transaction as the aggregates, and its failure compensation writes `FAILED` on a fresh session after the rollback. The interleaving of the stored file, the status row and queued work is phase 05's.

**Block 7 — anonymous ingress surface: no finding beyond EXT-013.** The committed OpenAPI document, generated from the running app and checked for drift, lists seven anonymous operations: `GET /`, `GET /health`, `POST /auth/login`, `POST /auth/login/form`, `POST /auth/refresh`, `POST /auth/register-request` and `POST /client-errors`; every other operation carries a security requirement (Appendix D). The anonymous refusals are generic: login returns the same `Invalid credentials` for a missing user and a wrong password (with a dummy bcrypt verify to equalise time), `register-request` collapses every duplicate/existing-account case into one 422 text, and the missing-bearer refusal is the shared 401. `/health/detailed` is admin-gated and is not anonymous. The machine-readable description is produced from the app, not maintained beside it, and its `info.version` comes from the installed distribution (`distribution_version()`), so a version change is visible. The root `/` JSON is shadowed by nginx's SPA `location /` in the production topology; that is an edge decision owned by phase 10 and is recorded, not graded.

**Block 8 — validation convention: EXT-015.** The write-boundary inventory has no strict-by-default base: `GraphCreate`, `GraphUpdate`, `DashboardUpdate` and `ProcessingConfigUpdate` declare `extra="forbid"`; `DashboardCreate`, `LayoutCreate`, `LayoutUpdate`, `UserCreateRequest`, `UserUpdateRequest`, `UserUpdateActiveRequest`, `LoginRequest`, `RegisterRequest`, `RegistrationRequestCreate`, `ChangePasswordRequest`, `TempPasswordRetrievalRequest`, `ClientErrorPayload` and the dashboard-package request models do not (some carry nested `extra="allow"` deliberately for stored filter keys). None of the create-side omissions is documented as an exception. The inbound integration boundaries that carry a free-form document do have a later or immediate check: the batch admission body is bounded before parsing by `AdmissionJsonGuardRoute` and validated by `BatchContract`; the `filters` query parameter is parsed with `json.loads` and immediately re-validated by `AggregatedFiltersRequest`, which is `extra="forbid"` and bounds keys, key names, values and payload bytes. No boundary defers a free-form document to a different process.

**Block 9 — the untrusted body as logged: EXT-013 is the volume finding; the content is bounded.** `POST /client-errors` is the anonymous sink. It logs `error` (only `name`, `message`, `stack` when they are strings), `url`, `userAgent` and `componentStack` at ERROR, each truncated to 32 768 characters, with the untruncated length of every capped value recorded in the same record. It masks nothing, but the shipped default logger is `JSONFormatter`, whose `json.dumps` escapes CR/LF/control characters, so the accepted body cannot forge a log line under the shipped `LOGGING__JSON_LOGGING=true`. The non-JSON formatter is an operator-selectable alternative; under it the same values would be interpolated into a single-line format without sanitisation. Because the shipped configuration is JSON and the SPEC records the log-injection property as re-proven through that formatter, that alternative is recorded as a residual, not promoted to a finding. The anonymous auth paths log the submitted `email` (an `EmailStr`, so a constrained value) at INFO/WARNING; the legacy upload path logs the caller's `file_name`, but that path is authenticated. Dependency failure states are logged (database at ERROR, Redis at WARNING/ERROR, the rate limiter's fail-closed arm at CRITICAL per rejection, the lease at CRITICAL at boot); there is no metric counter for any of them, so a quiet dependency is distinguishable from a working one only by reading logs and `/health/detailed`.

### Appendix B — Outbound-call inventory (empty)

```text
$ Get-ChildItem src -Recurse -Filter *.py |
    Select-String -Pattern 'socket\.|urlopen|httpx|aiohttp|urllib3|http\.client|requests\.(get|post|put|delete)|fetch\('
src\mkobi\core\task_queue.py:143:job = Job.fetch(job_id, connection=queue.connection)
src\mkobi\db\session.py:136:# termination, or PostgreSQL can keep executing on the closed socket.
src\mkobi\db\repositories\dashboard_query_repo.py:510:async def _count_and_fetch(
... (remaining hits are the identifier `_count_and_fetch`, not a network call)

$ Get-ChildItem src -Recurse -Filter *.py |
    Select-String -Pattern '^\s*(import|from)\s+(httpx|requests|aiohttp|urllib3|urllib|http\.client)'
src\mkobi\config.py:10:from urllib.parse import urlparse
src\mkobi\rq_worker_wrapper.py:13:from urllib.parse import quote
src\mkobi\db\starter.py:22:from urllib.parse import urlparse, urlunparse
```
*(supports: "no component initiates a connection to a host it does not control"; `urllib.parse` constructs URLs, it does not open them, and `Job.fetch` reads the RQ job from the internal Redis broker.)*

### Appendix C — Derived dependency set and blast radius

| Dependency | Used by | If unavailable | Independence |
|---|---|---|---|
| PostgreSQL | every authenticated read/write; `/health`; migrations | Every page and every write fails; `/health` answers 503 and the container probe fails; no request path survives | Separate process, same host; the pool arithmetic is phase 03's |
| Redis | revocation reads on every authenticated request; all six rate-limit sites; temp-password store; reconciler lease; RQ producer | Every authenticated request 503s; the three auth sites 429 (fail-closed); the temp-password read 503s and its write fails open; the lease sweeps unprotected; uploads cannot be enqueued | Separate process, same host; the producer and consumer share `DEFAULT_QUEUE_NAME` and `RedisSettings` |
| `app_data` volume (`UPLOAD__TEMP_DIR`) | managed batch staging and generation artifacts; the shared file the worker consumes | Managed preparation cannot write; an upload staged by the app cannot be read by the worker | Shared by `app` and `rq-worker`; aggregate capacity is phase 06/10's |
| Image filesystem / legacy staging tree | the SPA bundle (`FRONTEND__DIST_DIR`) and the legacy per-user upload staging tree | The API still answers; the SPA is not served and `/health/detailed` reports `static_files: unavailable`; the legacy upload path fails as phase 06 records | Per-container, no shared state; residence is phase 06's |
| RQ worker process | all background CSV/aggregate processing | Uploads are accepted and queued but never processed; status stays pending; the worker healthcheck observes the registry, so a dead worker is visible | Broker and worker are independent; the app's request path does not block on job completion |

### Appendix D — Anonymous ingress surface as published by the running app

```text
$ python -c "import json; d=json.load(open('.ai/context/openapi.json',encoding='utf-8')); print('\n'.join(sorted(m.upper().ljust(6)+p for p,item in d['paths'].items() for m,o in item.items() if m in ('get','post','put','patch','delete') and 'security' not in o)))"
GET   /
GET   /health
POST  /api/v1/auth/login
POST  /api/v1/auth/login/form
POST  /api/v1/auth/refresh
POST  /api/v1/auth/register-request
POST  /api/v1/client-errors
```
*(supports: "the anonymous surface is exactly these seven operations"; every other operation carries a `security` requirement, including `/health/detailed`.)*

### Appendix E — Identifier namespace check

```text
$ python -c "import re,glob; ids=set(); [ids.update(re.findall(r'EXT-[0-9]{3}', open(f,encoding='utf-8',errors='ignore').read())) for f in glob.glob('.ai/**/*.md',recursive=True)]; print(sorted(ids))"
['EXT-001', 'EXT-002', 'EXT-003', 'EXT-004', 'EXT-005', 'EXT-006', 'EXT-007', 'EXT-008', 'EXT-009', 'EXT-010']
```
*(supports: "the first ten identifiers are already spent by the historical external-boundary remediation referenced from `docs/SPEC.md` and the design reference; this report therefore starts at EXT-011 and does not reuse the namespace.")*

### Appendix F — Limits of this report

The rate-limit findings are static proofs: no Redis was running, so no simultaneous burst was driven and no TTL was advanced. The body-size finding is a static proof from the pinned FastAPI source plus the project's own statement of the same ordering; no large body was sent. The Docker network's actual subnet was not observed, so the shipped `FORWARDED_ALLOW_IPS` default could not be matched to it; the documentation already requires the operator to set it and already records the silent single-bucket degradation, so it is not graded here. The project test and lint gates were not re-run; this phase changes no code. The PostgreSQL connection ceiling and the edge's rate-limiting posture are owned by phases 03 and 10 and were not re-measured.
