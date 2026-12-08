# 07a — Execution plan: external boundary remediation (plan 07)

Status: implementation-ready. Planning artifact only — no production or test code is changed by this file.

## 1. Provenance and scope guard

**Source plan:** `07-external-boundary-remediation-plan.md` (this folder).
**Pre-execution audit (current-tree facts + gaps B-1..B-4, D-1..D-4):** `.ai/tmp/07-external-boundary-preaudit.md`.
**Validated findings:** `.ai/audit/99-validation/07-external-boundary-validated-findings.md`.
**Integration order:** `.ai/plans/postaudit/README.md` §"Integration order" (HTTP boundaries ship the shared admission machinery before plan 10; the limiter ships independently).
**Project rules:** `AGENTS.md`. **Config standard:** `docs/06-backend/configuration-management-standard.md` (§"Internal technical constants": named typed constants in the owning module, no ENV for unsupported implementation bounds).

**Tech Lead decisions incorporated (not re-opened):** (1) one Lua primitive owned by `core/security.py`, both adapters call it, mock extends the same primitive; (2) pure ASGI pass-through receive-counting body middleware, registered first so CORS/GZip/security headers wrap it, exact `(method, path)` table on `/api/v1`, shared RFC 9457 builder extracted from `utils/exceptions.py`; (3) 256 KiB telemetry ceiling stays in `models/data.py`, a separate 256 KiB auth-envelope typed constant lives in the auth module and bounds current-passwords in JSON+form and `ChangePasswordRequest.current_password`, plan 15 consumes it; (4) middleware forwards chunks and only counts them, with a reusable receive seam; plan 10 adds parameterized-route matching plus multipart limits/parser spooling at that seam; (5) dependencies are an independent, file-disjoint block.

**In scope:** EXT-011, EXT-012, EXT-013, EXT-014, VAL-07-009.

**Explicitly out of scope (owned elsewhere — do not touch):**
- EXT-015 / `VAL-07-006` and boundary write-model strictness → plan 08.
- VAL-07-007 (template/taxonomy/anchor-base tooling) → plan 01; VAL-07-008 (evidence-fence form) → audit owner.
- nginx edge `client_max_body_size` and the 100 MiB authenticated upload ceiling, managed-member admission budget, tmpfs spool, concurrent parser slots, multipart streaming limits/parser spooling → plan 10.
- Session-specific Redis failure mapping → plan 04. Reusable Redis fixture clock/expiry semantics → plan 09 (07 owns product limiter + fixed-window assertions; 09 owns the injectable monotonic clock).

**Do-not-change monitors (preserve exactly):** `client_errors.py` raw `request.client.host` peer handling (keep the `client-errors:<ip>` namespace, no `_resolve_client_ip`); the `(allowed, retry_after | None)` limiter tuple; the existing 413 body shape (`FILE_TOO_LARGE`, `application/problem+json`); bcrypt 72-byte truncation in `_truncate_password`; the distinct new-password policy.

## 2. Architecture check (validate-batch-and-plan step 5)

**Traced request path (one real anonymous JSON call):** nginx edge (`client_max_body_size`) → Starlette user middleware stack (outermost→inner: SecurityHeaders → GZip → CORS) → **body admission middleware (new)** → `ExceptionMiddleware` → router → FastAPI body aggregation (`await request.body()` then `json_body = await request.json()`) → Pydantic model validation → route handler.

**Classification of assumptions:**

| Concern | Class | Note |
|---|---|---|
| Fixed-window admission (N per identifier/peer per TTL) | Product rule | Semantics published in `docs/01-auth/auth-api.md`; enforce atomically. |
| Anonymous body byte ceiling before parse; RFC 9457 413 | Product rule | EXT-013 objective; body shape is a contract. |
| Auth-envelope UTF-8 byte bound on current password | Product rule | Defence-in-depth over the transport ceiling; plan 15 reuses it. |
| bcrypt 72-byte truncation; new-password policy | Product rule | Unchanged; auth-envelope bound is distinct and larger. |
| Lua `EVAL` vs `WATCH/MULTI`; script text | Implementation choice | One server-side operation is the requirement, not the mechanism. |
| ASGI `receive` wrapping; sentinel short-circuit | Adapter concern | Pure ASGI, no buffering; short-circuit sits outside `ExceptionMiddleware`. |
| Middleware position (added first ⇒ wrapped by CORS/GZip/SecurityHeaders) | Adapter concern | Starlette `add_middleware` inserts at index 0; last-added is outermost. |
| nginx `client_max_body_size` | Adapter concern | Edge cap; not the app ceiling. Out of scope. |
| Exact `(method, path)` table vs path predicate | Implementation choice | Exact table chosen: no router aliases exist (D-2); parameterized routes never match, so uploads/managed are inherently exempt. |
| Ceiling constant placement (`data.py` vs auth module) | Implementation choice | Authority stays with each concern's owning module. |

**Boundary test against plan 10's streaming multipart change:** Plan 10 must count actual bytes (including no declared length), pass chunks to the parser without buffering, hold concurrent parser slots, and close parser tempfiles on refusal. Plan 07's middleware therefore must **not** buffer or pre-fill `request._body` (unlike `ingestion_batches._receive_within_budget`). It forwards every `http.request` chunk unchanged and only accumulates a byte counter. The seam plan 10 consumes: the single receive wrapper where byte accounting already lives (10 attaches slot acquire/release and parser-tempfile tracking there). Because multipart routes are parameterized, plan 10 also extends route matching (pattern/resolved paths) when it adds its entries; the exact-path table in 07 does not match `/upload/{id}` or `.../members/{member_id}`. Compatibility impact: plan 10 depends on this pass-through shape; 07 must not assume buffered bodies.

**Smallest viable alternative compared:** applying `AdmissionJsonGuardRoute`-style route classes to every anonymous JSON route. Rejected because it requires seven route-class applications, each re-buffers, and gives plan 10 no shared streaming receive seam. The single middleware is one registration, one ceiling table, one error path, and one seam for plan 10.

**Recommended design + trade-off:** one pure-ASGI `RequestBodyAdmissionMiddleware` with an exact `(method, path) → ceiling` table and a shared `build_problem_response`. Trade-off: because the middleware sits outside `ExceptionMiddleware`, it cannot raise `AppException` and must render the 413 itself through the shared builder; in exchange, declared-oversize requests are refused before the app is invoked and streamed-oversize requests abort at body read so the JSON decode and route handler are never reached (no buffering).

**Acceptance check that proves the boundary:** an instrumented handler spy (client-errors/ login/ register-request) records zero invocations for declared- and chunked-over-limit requests, each returning exactly one `application/problem+json` 413, while an in-limit request reaches the handler and a streamed multipart upload (not table-matched) reaches upload handling un-buffered.

## 3. Dependency-ordered blocks

File-disjointness: Block A (`core/security.py`, `tests/conftest.py`, rate-limit/auth tests) and Block B (`utils/exceptions.py`, new `core/request_body_admission.py`, `app.py`, `api/routes/client_errors.py`, `models/auth.py`, `models/data.py`, docs, client-error tests) and Block C (`pyproject.toml`, `uv.lock`, manifest test) share **no files**. They may run concurrently. The semantic ordering **A before B** is retained so each boundary control carries distinct acceptance evidence (source plan §Implementation sequence) and so auth rate-limit behavior is stable when B's auth tests run; C is independent and may start immediately.

```
A (limiter)  ──semantic evidence──▶  B (body admission)
C (dependencies)  — independent, parallel with A and/or B
```

### Block A — Atomic rate limiter (EXT-011 + EXT-012)

**Goal:** one Redis server-side operation decides admission and fixed-window expiry for both adapters, preserving every caller contract.

**Owning agent role:** implementor (backend). Reviewer: validator.

**In-scope files and semantic units:**
- `src/mkobi/core/security.py`
  - Module level: add one `Final` Lua script constant (e.g. `ATOMIC_RATE_LIMIT_SCRIPT`) that: reads `GET key`; if `tonumber(get) >= tonumber(ARGV[1])` returns `{0, pttl_or_fallback}`; else `INCR key`; if the resulting `PTTL key < 0` (new key, or pre-existing key with no expiry) `EXPIRE key ARGV[2]`; returns `{1, 0}`. The conditional expiry lives inside this one script (EXT-012). A legacy key without TTL gains a bounded lifetime in the same operation while retaining its count.
  - `RateLimiter.check_rate_limit`: replace the `get` + pipeline body with one `self._redis.eval(ATOMIC_RATE_LIMIT_SCRIPT, 1, key, max_attempts, ttl)` call; map the returned pair to `(True, None)` / `(False, retry_after)` where `retry_after` is the positive remaining window, falling back to `ttl` when the script's pttl is non-positive. Preserve signature, both exception arms (`fail_closed` → `(False, ttl)`; else `(True, None)`), and logging.
  - `AsyncRateLimiter.check_rate_limit`: identical, using `await self._redis.eval(...)`. Preserve signature, tuple contract, fail-open/fail-closed arms, logging.
  - Keep both classes (sync has no `src/` caller today — test-only; document that fact in the class/method docstring rather than deleting it).
- `tests/conftest.py`
  - `MockRedis`: add `eval(self, script, numkeys, *keys_and_args)` modeling the single primitive against the existing `_data`/`_ttls` stores — read count, compare against `max_attempts`, return `(0, remaining_ttl_or_ttl)` when blocked, else increment and set expiry only when the key had no expiry, return `(1, 0)`. Model the TTL store so a correct fixed-window double is observable where plan 09's clock later plugs in; do not reinterpret it as a concurrency proof.
  - `MockPipeline`: may delegate to the same primitive if the script is dispatched there; otherwise leave command replay intact. Do not change existing queued `get`/`exists`/`delete` semantics.
  - Import the product script constant (or dispatch on it) so the double cannot drift from the shipped primitive.

**Change description:** the double change is mandatory (B-1): without an `eval` on the double, the broad `except Exception` turns every first call fail-closed and flips `TestAsyncRateLimiterUnit`/`test_auth.py` assertions. The double models the primitive; real concurrency is proven on isolated real Redis, not the double.

**Tests to add/update (acceptance evidence named in the source plan):**
- Keep green (exact contracts): `tests/test_rate_limiting.py::TestRateLimitingIntegration` (login/refresh/register-request 429 + `Retry-After`; allow-after-window) and `TestAsyncRateLimiterUnit` (under-limit `(True, None)`; over-limit `(False, positive retry)`; TTL returned when blocked); `tests/test_auth.py` login/refresh/register-request dual-bound and 429 shapes.
- Add (real isolated Redis, pattern of `tests/dashboard_packages/test_batch_transport.py` real-Redis connection): `test_concurrent_login_attempts_do_not_exceed_identifier_bound` — N concurrent `gather`ed decisions through both `RateLimiter` and `AsyncRateLimiter` admit exactly `max_attempts`; a pre-seeded near-limit bucket refuses with a positive retry delay; `test_rate_limit_window_expires_while_traffic_continues` — continuous allowed traffic does not extend the deadline and the next allowed decision after `ttl` starts a fresh window; fail-open (`fail_closed=False` → `(True, None)` on outage) and fail-closed (`True` → `(False, ttl)`) with the outage not extending a successful window; unchanged namespace/limit/TTL assertions for auth, telemetry and both upload namespaces.

**Risks/rollback:** existing Redis keys carry old windows — the script leaves an existing TTL untouched and only adds a TTL when one is missing, so no flush is required. Rollback = revert the commit; existing counters age out naturally (no Redis reset). Risk of `eval` unavailable on the client version is covered by `redis>=7.4.0`; the double covers unit tests.

### Block B — Body admission middleware + shared problem builder (EXT-013 + VAL-07-009)

**Goal:** bound the four exact anonymous body routes before FastAPI parses, render one RFC 9457 413, and add the auth-envelope byte bound; correct the stale comment/doc.

**Owning agent role:** implementor (backend). Reviewer: validator.

**In-scope files and semantic units:**
- `src/mkobi/utils/exceptions.py`
  - Add `build_problem_response(code, detail="", *, details=None, headers=None, status_code=None) -> JSONResponse` that reuses `ErrorResponse`, `get_error_title`, and `_ERROR_CODE_STATUS_MAP`, returning `media_type="application/problem+json"`. Refactor `app_exception_handler` to call it (single rendering path). This is the only new shared abstraction; plan 10 consumes it.
- `src/mkobi/core/request_body_admission.py` (new)
  - `RequestBodyAdmissionMiddleware(app, api_prefix, route_limits=ADMISSION_ROUTE_LIMITS)`: pure ASGI `__call__(scope, receive, send)`. `create_app` passes the existing `API_PREFIX` so the middleware does not duplicate or hard-code `/api/v1`.
  - `ADMISSION_ROUTE_LIMITS: Final[tuple[tuple[str, str, int, str], ...]]` of `(method, suffix, ceiling, detail)`:
    - `("POST", "/client-errors", MAX_CLIENT_ERROR_BODY_BYTES, "Client error report exceeds the maximum allowed size")`
    - `("POST", "/auth/login", MAX_AUTH_ENVELOPE_BYTES, "Request body exceeds the maximum allowed size")`
    - `("POST", "/auth/login/form", MAX_AUTH_ENVELOPE_BYTES, "Request body exceeds the maximum allowed size")`
    - `("POST", "/auth/register-request", MAX_AUTH_ENVELOPE_BYTES, "Request body exceeds the maximum allowed size")`
  - The middleware builds full `(method, api_prefix + suffix) → (ceiling, detail)` matching at construction, so `API_PREFIX` stays the single authority.
  - Non-matching `(method, path)` (incl. all parameterized/multipart/authenticated routes) pass straight through — this is how uploads and managed admission stay untouched, with no alias branch.
  - Declared `Content-Length` above the ceiling → send the 413 immediately without invoking `self.app`.
  - Otherwise wrap `receive` to accumulate delivered bytes and forward each `http.request` chunk unchanged (no buffering, no `request._body` prefill). On cumulative bytes above the ceiling, abort body read via a private sentinel caught by the middleware (guard `send` with a `response_started` flag so a response already begun is never overwritten); send one 413. Handle `http.disconnect` by stopping accounting and forwarding. The JSON decode and route handler are never reached because body read aborts first.
  - Document the plan 10 extension seam in the class docstring: `route_limits` accepts added **exact** entries; multipart routes are parameterized, so plan 10 extends the matcher (or supplies resolved paths) while reusing the receive wrapper as the single attach point for byte accounting, parser-slot acquire/release, and parser tempfile tracking; chunks are forwarded unchanged for parser spooling.
- `src/mkobi/app.py` — in `create_app`, `application.add_middleware(RequestBodyAdmissionMiddleware)` **before** the CORS/GZip/SecurityHeaders `add_middleware` calls, so runtime order is SecurityHeaders → GZip → CORS → admission → ExceptionMiddleware → router.
- `src/mkobi/api/routes/client_errors.py` — remove `enforce_declared_content_length` and its `dependencies=[Depends(...)]` wiring; keep parsed-value truncation (`_bounded`, `_bounded_error`) and handler rate limiting (100/3600, `client-errors:<ip>`).
- `src/mkobi/models/auth.py` — add `MAX_AUTH_ENVELOPE_BYTES = 262144` (typed internal constant, documented rationale, no ENV) and a reusable UTF-8 byte validator; apply to `LoginRequest.password` (JSON defence-in-depth) and `ChangePasswordRequest.current_password`. Keep bcrypt truncation and the new-password policy.
- `src/mkobi/api/routes/auth.py` — apply the same auth-envelope byte check to the form-login verification path (`login_form` / `_handle_login`) before `AuthService.authenticate` → `verify_password`, returning the existing 422 problem shape. Do not change rate-limit call order.
- `src/mkobi/models/data.py` — correct the `MAX_CLIENT_ERROR_BODY_BYTES` comment "refused before parsing" → "refused before Pydantic model validation" (VAL-07-009).
- `docs/08-security/client-error-reporting.md` — describe early byte admission (new middleware) and later field-value validation; remove the impression that the dependency bounded the read.

**Tests to add/update:**
- Keep green (exact contracts): `tests/test_client_errors.py::TestDeclaredLengthRejection` (declared 262145-byte body → 413, `code=="FILE_TOO_LARGE"`, `status==413`, `application/problem+json`) and `TestParsedValueTruncation` (no declared length, oversized parsed value accepted 204 then truncated) — both must still pass after `enforce_declared_content_length` removal; `tests/test_auth.py` login/form/register-request behavior; `tests/test_streaming_size_limit.py`; `tests/dashboard_packages/test_batch_transport.py`; `tests/test_dashboards_api.py`.
- Add (finite ASGI fixture): `test_anonymous_json_body_is_refused_before_it_is_buffered` (declared over-limit → one 413, handler spy not called); chunked over-limit (no declared length) → one 413, handler never entered; malformed in-limit body → existing 422 validation unchanged; valid in-limit JSON and form login → endpoint behavior unchanged; `register-request` over-limit → 413; disconnect during receive → no 500/no crash; telemetry truncation unchanged (204); uploads and managed admission untouched.
- Auth-envelope evidence (corrected after review): a login/form password above the 256 KiB envelope necessarily makes the body exceed the same ceiling, so it is refused **413 by the middleware before parsing** — assert that, plus a direct model-validation test that `LoginRequest` rejects a `password` above the UTF-8 byte bound (defence in depth). `ChangePasswordRequest.current_password` is not table-matched (authenticated route), so its over-bound field is refused **422 by the DTO** before verification; assert that on `/api/v1/auth/change-password`. Plan 15 consumes this bound and must not re-add it.

**Risks/rollback:** middleware is outside `ExceptionMiddleware` — the sentinel-and-render path is the guard; if it regresses, tests fail visibly (no silent 500). Route table is exact and additive. Rollback per-commit: revert restores `enforce_declared_content_length` and drops the middleware registration; no data migration.

### Block C — Runtime dependency pruning (EXT-014)

**Goal:** remove six unused runtime declarations, add `httpx` to dev, regenerate the lock, preserve the test graph.

**Owning agent role:** implementor (build/deps). Reviewer: validator.

**In-scope files and semantic units:**
- `pyproject.toml`
  - `[project].dependencies`: remove `plotly`, `httpx`, `requests`, `asgiref`, `pyjwt`, `tenacity`. Keep `python-jose`.
  - `[dependency-groups].dev`: add `httpx` (tests import it directly and it is not a `testcontainers` transitive).
  - Leave `requests` reachable via dev `testcontainers → docker → requests`; do not add or remove it from `dev`.
- `uv.lock`: regenerate with `uv lock` (do not hand-edit).

**Change description:** production builds use `uv sync --frozen --no-dev`, so `httpx` is safe to drop from runtime only because it moves to `dev`. `plotly` remains only as the `"plotly_white"` template literal in `config.py` (not an import); `jose` (python-jose) is the used JWT lib and stays.

**Tests/verification (acceptance evidence named in the source plan):**
- Add `test_runtime_manifest_has_no_unreferenced_distribution`: parse `[project].dependencies` and assert the six are absent, `httpx` is in `dev`, `python-jose` is retained, and no `src/` module imports any of the six.
- Keep green: `tests/test_startup_dependency_gate.py` (six gated at neither entrypoint; sets disjoint), `tests/test_task_queue.py::TestServicesDoNotImportRq`.
- Run: `uv lock --check`; a frozen prod install (`uv sync --frozen --no-dev`) dependency inventory excludes the six and the startup dependency gate + smoke pass; a frozen dev install runs the HTTP-client tests (`tests/conftest.py` `httpx` import, `tests/test_cors.py`, `tests/test_client_errors.py`) and the testcontainer imports.

**Risks/rollback:** lock regeneration may pull transitive churn — review the diff and keep it to the six removals + `httpx` dev move; `pyproject.toml` is also edited by plan 08 (different section: mypy overrides) — coordinate/merge by section. Rollback = revert `pyproject.toml` + `uv.lock` together.

## 4. Test matrix

| Area | Test / contract | Type | Expected evidence |
|---|---|---|---|
| Limiter | `TestAsyncRateLimiterUnit`, `TestRateLimitingIntegration`, `test_auth.py` dual bounds | existing | stay green: `(allowed, retry\|None)`, namespaces, limits, 429 + `Retry-After` |
| Limiter | `test_concurrent_login_attempts_do_not_exceed_identifier_bound` | new (real Redis) | exactly `max` admitted under `gather`; both adapters |
| Limiter | surviving existing bucket | new (real Redis) | one refusal with positive retry delay; rollback needs no Redis reset |
| Limiter | `test_rate_limit_window_expires_while_traffic_continues` | new (real Redis) | no deadline refresh under traffic; fresh window after `ttl` |
| Limiter | fail-open / fail-closed | new | outage → configured arm, no successful-window extension |
| Limiter | `MockRedis.eval` primitive | new/updated unit | model single operation; existing sequential tests unflipped |
| Body | declared over-limit 413 (`TestDeclaredLengthRejection`) | existing | 413 `FILE_TOO_LARGE`, `application/problem+json` |
| Body | `test_anonymous_json_body_is_refused_before_it_is_buffered` | new | one 413, handler spy not called |
| Body | chunked over-limit (no declared length) | new | one 413, decode/handler never entered |
| Body | malformed in-limit body | new | existing 422 validation unchanged |
| Body | in-limit JSON + form login | new | endpoint behavior unchanged |
| Body | disconnect during receive | new | no 500/crash |
| Body | `TestParsedValueTruncation` (telemetry truncation) | existing | 204, truncation unchanged |
| Body | uploads / managed admission | existing (`test_streaming_size_limit`, `test_batch_transport`, `test_dashboards_api`) | own limits, untouched |
| Body | auth-envelope bound | new | login/form over-limit → 413 pre-parse; `ChangePasswordRequest` over-bound → 422 before verification; direct `LoginRequest` model validation rejects over-bound password |
| Deps | `test_runtime_manifest_has_no_unreferenced_distribution` | new | six absent, `httpx` in dev, `python-jose` kept, no `src/` importers |
| Deps | `test_startup_dependency_gate`, frozen prod inventory, dev HTTP-client/testcontainer tests | existing + commands | gate passes, inventory excludes six, dev tests run |

## 5. Task alignment (template fields inline; no separate YAML files)

### EXT-011 — atomic limiter
```yaml
id: EXT-011
title: Make rate-limit check-and-increment one atomic server-side operation
status: pending
priority: high
depends_on: []
source_reference: .ai/plans/postaudit/http-boundaries/07-external-boundary-remediation-plan.md
source_section: Implementation sequence 1; Acceptance criteria 1-2
files:
  - path: src/mkobi/core/security.py
    targets: [{type: class, name: RateLimiter}, {type: class, name: AsyncRateLimiter}]
    semantic_anchors: {method: check_rate_limit, module_constant: ATOMIC_RATE_LIMIT_SCRIPT}
  - path: tests/conftest.py
    targets: [{type: class, name: MockRedis}, {type: class, name: MockPipeline}]
changes:
  - {action: refactor, description: "Both adapters call one Lua eval; read/compare/increment atomic; keep tuple contract, namespaces, limits, TTLs, fail arms"}
  - {action: add_code, description: "MockRedis.eval models the single primitive; import product script constant"}
acceptance_criteria:
  - concurrent burst admits exactly configured count (both adapters, real Redis)
  - surviving bucket refuses with positive retry; rollback needs no Redis reset
  - sequential suite stays green; sequential tests not reinterpreted as concurrency
```

### EXT-012 — fixed-window expiry
```yaml
id: EXT-012
title: Set expiry once on creation; derive retry from the same window
status: pending
priority: high
depends_on: [EXT-011]      # same Lua operation; same commit
source_reference: .ai/plans/postaudit/http-boundaries/07-external-boundary-remediation-plan.md
source_section: Implementation sequence 1; Acceptance criteria 1
files:
  - path: src/mkobi/core/security.py
    targets: [{type: module_constant, name: ATOMIC_RATE_LIMIT_SCRIPT}]
changes:
  - {action: add_code, description: "Conditional EXPIRE only when PTTL<0 (new or legacy no-TTL); existing TTL untouched; legacy key gains bounded lifetime retaining count"}
acceptance_criteria:
  - window expires under continuing traffic; next allowed decision starts fresh window
  - existing keys keep aging to their deadline; no Redis reset for rollback
```

### EXT-013 — pre-parse body admission
```yaml
id: EXT-013
title: Bound anonymous JSON/form bodies before FastAPI parses them
status: pending
priority: high
depends_on: [EXT-011, EXT-012]
source_reference: .ai/plans/postaudit/http-boundaries/07-external-boundary-remediation-plan.md
source_section: Implementation sequence 2; Acceptance criteria 3
files:
  - path: src/mkobi/core/request_body_admission.py     # new
    targets: [{type: class, name: RequestBodyAdmissionMiddleware}, {type: module_constant, name: ADMISSION_PATH_LIMITS}]
  - path: src/mkobi/app.py
    targets: [{type: function, name: create_app}]
  - path: src/mkobi/utils/exceptions.py
    targets: [{type: function, name: build_problem_response}, {type: function, name: add_exception_handlers}]
  - path: src/mkobi/api/routes/client_errors.py
    targets: [{type: function, name: enforce_declared_content_length}, {type: function, name: report_client_error}]
  - path: src/mkobi/models/auth.py
    targets: [{type: class, name: LoginRequest}, {type: class, name: ChangePasswordRequest}, {type: module_constant, name: MAX_AUTH_ENVELOPE_BYTES}]
  - path: src/mkobi/api/routes/auth.py
    targets: [{type: function, name: login_form}, {type: function, name: _handle_login}]
changes:
  - {action: add_code, description: "Pure ASGI pass-through receive-counting middleware, exact table, self-rendered RFC 9457 413 via shared builder"}
  - {action: add_code, description: "Register middleware before CORS/GZip/SecurityHeaders in create_app"}
  - {action: delete_code, description: "Remove enforce_declared_content_length and its Depends wiring; keep truncation + handler rate limit"}
  - {action: add_code, description: "Auth-envelope UTF-8 byte bound on LoginRequest/ChangePasswordRequest + form verification path"}
acceptance_criteria:
  - declared and chunked over-limit → one 413, parser/handler never entered
  - in-limit JSON/form keep validation + behavior; malformed in-limit 422; disconnect safe
  - telemetry truncation unchanged; uploads/managed untouched
```

### EXT-014 — dependency pruning
```yaml
id: EXT-014
title: Remove six unused runtime distributions; add httpx to dev
status: pending
priority: medium
depends_on: []
source_reference: .ai/plans/postaudit/http-boundaries/07-external-boundary-remediation-plan.md
source_section: Implementation sequence 3; Acceptance criteria 4
files:
  - path: pyproject.toml
    targets: [{type: section, name: "[project].dependencies"}, {type: section, name: "[dependency-groups].dev"}]
  - path: uv.lock
changes:
  - {action: delete_code, description: "Drop plotly/httpx/requests/asgiref/pyjwt/tenacity from runtime; keep python-jose"}
  - {action: add_code, description: "Add httpx to dev; regenerate uv.lock via uv lock"}
acceptance_criteria:
  - frozen prod inventory excludes the six; startup gate + smoke pass
  - frozen dev runs HTTP-client + testcontainer tests; uv lock --check clean
  - manifest test proves no src/ importer of the six
```

### VAL-07-009 — comment/doc correction
```yaml
id: VAL-07-009
title: Correct the "before parsing" body-guard comment and doc
status: pending
priority: low
depends_on: [EXT-013]
source_reference: .ai/plans/postaudit/http-boundaries/07-external-boundary-remediation-plan.md
source_section: Source and coverage row VAL-07-009
files:
  - path: src/mkobi/models/data.py
    targets: [{type: module_constant, name: MAX_CLIENT_ERROR_BODY_BYTES}]
  - path: docs/08-security/client-error-reporting.md
changes:
  - {action: edit_text, description: "'before parsing' -> 'before Pydantic model validation'"}
  - {action: edit_text, description: "Describe early byte admission + later field-value validation"}
acceptance_criteria:
  - comment states Pydantic-validation boundary, never the read boundary
  - doc matches shipped middleware + truncation behavior
```

## 6. Implementation order and commit boundaries

- **A — `fix(security): make rate-limit admission atomic with fixed-window expiry`**
  Stage: `src/mkobi/core/security.py`, `tests/conftest.py`, `tests/test_rate_limiting.py`, `tests/test_auth.py` (and any new real-Redis test module). No other files.
- **B — `feat(http): bound anonymous bodies before parse and share RFC 9457 413 rendering`**
  Stage: `src/mkobi/core/request_body_admission.py`, `src/mkobi/utils/exceptions.py`, `src/mkobi/app.py`, `src/mkobi/api/routes/client_errors.py`, `src/mkobi/api/routes/auth.py`, `src/mkobi/models/auth.py`, `src/mkobi/models/data.py`, `docs/08-security/client-error-reporting.md`, client-error/auth tests. The VAL-07-009 comment/doc edit may be a separate `docs(...)` commit inside B if review prefers.
- **C — `build(deps): drop unused runtime distributions and add httpx to dev`**
  Stage: `pyproject.toml`, `uv.lock`, manifest test.

Order: land A, then B (distinct evidence); C may land before, between, or after A/B — it is file-disjoint. No history rewrites; each block is a self-contained revertible commit. Coordinate `app.py` with plans 01/08/10 (same `create_app`) and `pyproject.toml` with plan 08 (mypy overrides section) at merge time; 07 edits only the dependency sections.

## Residual technical uncertainty (bounded)

- The streamed over-limit short-circuit relies on a private sentinel propagating out of `request.body()` through `ExceptionMiddleware` (which re-raises unhandled types) to the admission middleware; the acceptance spy proves the handler is not entered, but the exact exception surface should be confirmed against the installed FastAPI during implementation.
- The mock `eval` models the primitive but not a wall-clock; the authoritative fixed-window/concurrency proofs run on isolated real Redis. Plan 09 later replaces the double's time source — coordinate the double's TTL store shape so 09's clock drops in without re-editing the primitive model.
- CORS behavior for the pre-invocation 413 (header injection on a response produced by the middleware itself) should be asserted in the new body tests rather than assumed.

## Progress log

| Date | Block | State | Evidence |
|---|---|---|---|
| 2026-12-06 | A — atomic limiter (EXT-011/012) | complete | Commit `bacb6ed8`; `core/security.py` one Lua primitive for both adapters; `MockRedis.eval` parity; real-Redis concurrency/window/fail-mode tests in `tests/test_rate_limit_atomicity.py`; existing limiter/auth suites green. |
| 2026-12-06 | B — body admission (EXT-013/VAL-07-009) | complete | Commits `3a38db58` + `9432a221`; scoped ASGI middleware with `API_PREFIX` single authority, shared `build_problem_response`, auth-envelope UTF-8 bound; `tests/test_request_body_admission.py` (18 tests) and existing 413/truncation/auth/upload suites green. |
| 2026-12-06 | C — dependency pruning (EXT-014) | complete | Commit `203b599e`; six runtime declarations removed, `httpx` in dev, `python-jose` retained, `uv.lock` regenerated, `tests/test_runtime_manifest.py`; `uv lock --check` clean and frozen prod export excludes the six. |
| 2026-12-06 | Documentation | complete | Commit `407ba05d`; `docs/08-security/client-error-reporting.md`, `docs/01-auth/auth-api.md`, `docs/06-backend/architecture.md` (HO-7 resolved), `docs/SPEC.md` 3.49. |
| 2026-12-06 | Independent validation | complete | Validator verdict PASS WITH REQUIRED FIXES, then PASS after fixes. Required findings F1–F4 closed in `b7ed222d`; F5/F6/F8 nits closed in the same commit. Reports: `.ai/tmp/07-postimplementation-validation.md`, `.ai/tmp/07-postimplementation-revalidation.md`. |

**Review corrections applied during execution**
- The admission table derives its full paths from `create_app`'s `API_PREFIX` instead of duplicating `/api/v1`.
- The auth-envelope evidence is split correctly: login/form over-limit is a middleware 413; `ChangePasswordRequest.current_password` over-bound is a DTO 422 (authenticated route, not table-matched). The plan-15 handoff must consume the bound, not re-add it.
- The 07 branch applies the shared current-password bound (source plan step 2); plan 15 consumes and verifies it on the change-password gate.
- The plan-10 handoff was corrected: the middleware matches exact paths only; plan 10 must extend the matcher (or supply static resolved paths) and reuse the receive/byte-accounting seam.

## Final validation result

| Finding | Severity | Resolution | Evidence |
|---|---|---|---|
| F1 — over-stated plan-10 route-table handoff | major (contract) | Closed by correcting the docstring to exact-only matching plus a matcher extension for parameterized multipart paths; no unused matcher added. | `src/mkobi/core/request_body_admission.py` extension-seam docstring |
| F2 — contradictory transport/validation comment | minor | Closed; the comment now separates declared refusal, streamed abort, Pydantic/handler boundary and post-parse truncation. | `src/mkobi/models/data.py::MAX_CLIENT_ERROR_BODY_BYTES` |
| F3 — missing handler-entry / no-attempt evidence | minor | Closed; a 413 leaves no `client-errors:`/`login:` counter in either mock Redis the handlers resolve; an in-limit probe shows the counters are written on the same mocks. | `tests/test_request_body_admission.py::_assert_no_limiter_keys` |
| F4 — window-test margin; legacy no-TTL branch untested | advisory | Closed; `ttl` widened to 3 s and a real-Redis legacy test covers allowed and refused branches. | `tests/test_rate_limit_atomicity.py` |
| F5/F6/F8 — dead assertion, untyped constant, misleading docstring | nit | Closed. | Same commit `b7ed222d` |

**Gates after fixes:** 26 passed (admission + atomicity), 50 passed (client-errors/auth/rate-limiting), 16 passed (manifest/startup gate); `ruff check src/mkobi tests` clean; `mypy src/mkobi` clean (151 files); `uv lock --check` clean; frozen prod export excludes all six removed distributions.

**Accepted residual risks**
- The private `_BodyTooLarge(BaseException)` sentinel depends on FastAPI/Starlette catching only `Exception` around the body read; the failing 413 tests make an upstream change visible.
- A response that has already started before an abort cannot be replaced with a 413; the middleware logs instead. The four bounded routes read the body before responding, so this branch is defensive only.
- The positive CORS case is not asserted (the test config has no allowed origin); the layering is confirmed by the security-header assertions and by registration order.
- `AUTH_ENVELOPE_BYTES` does not bound the transport for the authenticated change-password route; its DTO bound is the control there (plan 15 owns the route gate).
- Fixed-window admission intentionally allows up to 2N across a window boundary; this is the documented fixed-window contract, not a defect.


