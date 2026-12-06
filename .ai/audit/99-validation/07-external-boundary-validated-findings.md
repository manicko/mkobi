---
phase: "07"
phase_name: "external-boundary"
id_prefix: "EXT"
mode: "problems-only"
report_status: "validated"
executor: "validator"
severity_taxonomy: ".kilo/commands/audit/phases/07-audit-external-boundary.md#severity-taxonomy"
code_ref: "d7ff8516"
---

# Audit Findings — Validation Report

## Summary

Five audited findings (`EXT-011`–`EXT-015`). Every one is substantiated from the executing
paths in this tree: four are confirmed in place at their audited bands, and one is re-typed
to the phase that owns its concern. `EXT-011` (HIGH) stands: `AsyncRateLimiter.check_rate_limit`
reads, compares and increments in separate awaits, so a parallel sign-in burst is admitted past
the credential-guessing bound the product publishes. `EXT-012` (MEDIUM) and `EXT-013` (MEDIUM)
also stand: the limiter refreshes its window on every allowed request, and the anonymous body
ceiling runs after FastAPI has already buffered and decoded the body. `EXT-014` (LOW) stands:
six declared runtime distributions have no `src/` consumer. `EXT-015` (LOW) is real but is
filed outside phase 07's declared scope; it is re-typed to phase 08, which currently defers the
same policy back to `EXT-015`, so the concern has no owning phase (`VAL-07-006`). No finding was
rejected, merged away, or found unsubstantiated. Two confirmed findings carry a recorded
adjustment: `EXT-013`'s title says "login has no guard at all" where login does have a rate-limit
guard and lacks only a body ceiling, and `EXT-014`'s fix says to "keep" `httpx` in the dev group
where it does not exist, so the change must add it there (its root-cause clause and its evidence
fence are also corrected; the finding stands). Four audit-output defects are recorded
under `VAL-07-…`: the ownership seam, the template/phase pointer drift, evidence fences with no
pasted output, and a source comment that claims the body guard runs before parsing. The highest
band remains `EXT-011` (HIGH).

## Scope

**Examined:** `EXT-011`–`EXT-015`; every primary and secondary anchor; each `Disambiguator`;
each band against phase 07's `Severity Taxonomy`; each `Fix:` and `Verify:` target; the `EXT-`
namespace and the in-tree `EXT-00x` markers; the report's front matter and per-finding fields
against `.codex/templates/audit-findings.md`; the seams against sibling reports (01–16 raw,
01–06 validated); and the vacuous-control angle applied to every shipped test the findings lean
on. Files read on the executing paths include `src/mkobi/core/security.py`,
`src/mkobi/api/routes/{auth,client_errors,upload,ingestion_batches}.py`,
`src/mkobi/services/ingestion_batch_service.py`, `src/mkobi/models/{auth,dashboard,layout,user,data}.py`,
`src/mkobi/app.py`, `src/mkobi/startup.py`, `src/mkobi/config.py`,
`src/mkobi/core/redis_client.py`, the installed FastAPI 0.136.3 `routing.py`,
`pyproject.toml`, `uv.lock`, `docker/{Dockerfile,docker-compose.yml,nginx/nginx.conf.template}`,
`docs/01-auth/auth-api.md`, `docs/08-security/client-error-reporting.md`, `docs/SPEC.md`, and
`tests/{conftest,test_rate_limiting,test_auth,test_client_errors,test_streaming_size_limit,
test_request_boundary_extra_forbid,test_startup_dependency_gate,test_task_queue,test_dashboards_api}.py`.

**Tools:** static reading with `read`/`grep`; PowerShell `Get-ChildItem | Select-String` (the
`rg`-equivalent available in this session); `python` reading `.ai/context/openapi.json`;
`git rev-parse` for the tree. No project gate (`test`, `ruff`, `mypy`) was run; this phase
changes no code.

**Not verified:** no Redis, PostgreSQL, Docker stack or uvicorn process was started, so no
parallel burst, TTL advance or large-body upload was driven — `EXT-011`, `EXT-012` and `EXT-013`
remain static proofs. The actual Docker subnet assigned to `mkobi_default` was not observed, so
the shipped `FORWARDED_ALLOW_IPS` default was not matched to it. `.ai/context/openapi.json` was
read, not regenerated, so its drift against this tree was not re-checked; the seven anonymous
operations it lists were cross-checked against the route decorators, not against a fresh schema.
No test/lint/type gate was re-run.

## Distribution

| Severity | Audited | Confirmed in place | Re-typed | Rejected | Merged | Not substantiated | Unsettled |
|---|---|---|---|---|---|---|---|
| CRITICAL | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| HIGH | 1 | 1 | 0 | 0 | 0 | 0 | 0 |
| MEDIUM | 2 | 2 | 0 | 0 | 0 | 0 | 0 |
| LOW | 2 | 1 | 1 | 0 | 0 | 0 | 0 |
| **Total** | **5** | **4** | **1** | **0** | **0** | **0** | **0** |

Two confirmed findings carry a recorded adjustment (`EXT-013` title narrowed; `EXT-014` cause,
evidence and fix corrected). No band was re-graded. `EXT-015` is not in the phase-07 actionable set; it is
handed to phase 08 with its identifier preserved. Validation-level findings are counted separately
in the `VAL-07-` section and never in this table.

## Findings

| ID | Audited band | Disposition | Anchor resolved | Re-derived by |
|---|---|---|---|---|
| EXT-011 | HIGH | confirmed | yes (`src/mkobi/core/security.py`) | static |
| EXT-012 | MEDIUM | confirmed | yes (`src/mkobi/core/security.py`) | static |
| EXT-013 | MEDIUM | confirmed (title narrowed) | yes (`src/mkobi/api/routes/client_errors.py`) | static + installed FastAPI source + OpenAPI read |
| EXT-014 | LOW | confirmed (cause, fix and evidence corrected) | yes (`pyproject.toml` tokens) | re-ran the import scan |
| EXT-015 | LOW | re-typed to phase 08 | yes (`src/mkobi/models/dashboard.py`) | static |

### EXT-011 — [HIGH] — CONFIRMED

**Anchor:** `src/mkobi/core/security.py::AsyncRateLimiter.check_rate_limit` — resolves (class at
118, method at 123). Secondary anchors resolve: `src/mkobi/core/security.py::RateLimiter.check_rate_limit`
(75), `src/mkobi/api/routes/auth.py::_enforce_dual_rate_limit` (141),
`src/mkobi/api/routes/client_errors.py::report_client_error` (89) and
`src/mkobi/services/ingestion_batch_service.py::IngestionBatchService.upload_member` (462).
**Disambiguator:** `"attempts = await self._redis.get(key)"` occurs inside the primary method
(line 138). **Checked:** static; no Redis was started.

**Problem:** the method reads `attempts = await self._redis.get(key)` (138), compares the value
in Python (139), and only then enters a `pipeline()` that issues `INCR` and `EXPIRE` (144–147).
The `await` on the read is a scheduling point; another task, or another uvicorn worker against
the same Redis, can read the same pre-burst value and pass the comparison before either
increment lands. On a fresh key every interleaved request reads `None` and passes. The pipeline
makes the two writes atomic; it does not make the check-and-write atomic. No `WATCH`, `SET NX`,
Lua `EVAL` or `INCR`-first comparison exists in the module (re-run search returns no match). The
sync twin `RateLimiter.check_rate_limit` (75–115) has the identical shape.

**Repro:** static. (1) `_enforce_dual_rate_limit` (141–177) checks the peer key and the
identifier key through the same method; login passes 5/50 at ttl 300 (auth 205–214), refresh
10/100 at 300 (439–448), register-request 3/30 at 3600 (792–801). (2) `client-errors` (108) and
the legacy upload (206–210) pass 100/3600; the managed upload passes its computed allowance at
3600 (488–498). (3) Because the read is awaited before the pipeline, N requests can all observe
the same absent/under-limit value and all be admitted; the counter reaches N only afterwards.
(4) The shipped tests drive the limiter one call at a time: `tests/test_rate_limiting.py::TestAsyncRateLimiterUnit`
(569) loops five times at 593–599, and `tests/test_auth.py` (398–434) does the same; neither uses
`asyncio.gather` or `create_task` on the limiter.

**Impact:** an unauthenticated caller who can send parallel requests gets a burst-width number
of password guesses per window instead of the documented 5 per identifier and 50 per peer
(`docs/01-auth/auth-api.md` lines 46 and 568). The same mechanism weakens registration flooding,
client-error submission and both upload bounds. The guesses served cannot be withdrawn. The test
suite is green because it never exercises concurrency.

**Root cause:** check-then-act across an `await`, implemented with a read outside the pipeline and
two writes inside it, rather than one server-side atomic operation.

**Why this band:** HIGH retained. The rubric's HIGH clause "a guard that permits where it was
meant to bound" applies directly, and the over-admission is a silent correctness failure with no
self-healing path. Not CRITICAL: nothing is exposed or destroyed, and the burst is bounded by its
own width. Not MEDIUM: this is a bypass of the control, not a degraded-availability outcome.

**Fix:** make the check-and-increment one operation in `AsyncRateLimiter.check_rate_limit` and
`RateLimiter.check_rate_limit`: a Lua script that reads, compares, increments and sets the TTL
only on creation, or `INCR`-first with a refusal when the returned value exceeds `max_attempts`
and `TTL` read for `Retry-After`. Route both bounds of `_enforce_dual_rate_limit` through it.
Extend `tests/conftest.py::MockRedis`/`MockPipeline` with the chosen primitive; do not
reinterpret the doubles.

**Verify:** `new test needed: test_concurrent_login_attempts_do_not_exceed_identifier_bound`.

**Related:** EXT-012, EXT-013.

### EXT-012 — [MEDIUM] — CONFIRMED

**Anchor:** `src/mkobi/core/security.py::AsyncRateLimiter.check_rate_limit` — resolves.
Secondary `src/mkobi/core/security.py::RateLimiter.check_rate_limit` resolves.
**Disambiguator:** `"pipeline.expire(key, ttl)"` is a substring of line 146 inside the primary
method. **Checked:** static; no TTL was advanced.

**Problem:** the allowed path unconditionally calls `EXPIRE` on every increment (144–147). A key
used below `max_attempts` per window therefore never decays while traffic continues: each
allowed request moves its expiry forward. The documented fixed window ("5 attempts per 5
minutes per email, 50 per 5 minutes per IP", `docs/01-auth/auth-api.md` line 46; thresholds at
568) is not the implemented semantics; the same holds for `upload:{user_id}` at 100/3600
(`src/mkobi/api/routes/upload.py` 206–210) and `client-errors:{client_ip}` at 100/3600
(`src/mkobi/api/routes/client_errors.py` 108). Only the blocked path leaves the TTL alone.

**Repro:** static trace. (1) A shared egress sends one login per minute for different accounts;
each is allowed, so each `INCR` refreshes the peer key's 300 s TTL. (2) At the 50th allowed
request the peer counter reaches 50 and the next is refused, although the peer's rate is one
tenth of the advertised ceiling. (3) The lockout ends 300 s after the last allowed request, then
the cycle repeats. (4) An uploader sending one file every five minutes reaches 100 after about
8 h 20 min and is then refused for an hour. The shipped test doubles cannot observe any of this:
`tests/conftest.py::MockRedis.get` ignores `_ttls` (413–414), `expire` only stores
`_ttls[key] = ttl` (450–451), and `ttl` returns the stored value or 300 (453–455). No test
advances a TTL; `tests/test_rate_limiting.py::test_rate_limit_reset_allow_writes` (149–218)
manually pops both keys (198–205) rather than expiring them.

**Impact:** an office behind one NAT is periodically locked out at rates well below the
advertised ceiling, and a regular uploader loses the upload path for an hour after ordinary
intermittent work. Support sees a `429` that is correct per the code and wrong per the published
contract.

**Root cause:** a fixed window implemented with an unconditional TTL refresh on every increment
instead of a TTL set once when the counter is created.

**Why this band:** MEDIUM retained. It is a bounded operability gap: the guard refuses
legitimate callers inside the advertised rate and self-clears after a quiet window. Not HIGH: it
refuses rather than permits. Not LOW: a shared egress is locked out at ordinary traffic, not only
at the advertised ceiling.

**Fix:** set the expiry only when the increment creates the key, and leave an existing key's TTL
untouched; carry the remaining TTL into `Retry-After`. This conditional `EXPIRE` must be part of
the same atomic operation as `EXT-011`'s `INCR`; a crash between a bare `INCR` and a later
`EXPIRE` would leave a key with no TTL and refuse the caller until it is deleted manually.

**Verify:** `new test needed: test_rate_limit_window_expires_while_traffic_continues`.

**Related:** EXT-011, EXT-013.

### EXT-013 — [MEDIUM] — CONFIRMED (title narrowed)

**Anchor:** `src/mkobi/api/routes/client_errors.py::enforce_declared_content_length` — resolves
(definition at 30). Secondary anchors resolve: `src/mkobi/api/routes/client_errors.py::report_client_error`
(89), `src/mkobi/models/auth.py::LoginRequest` (10) and `src/mkobi/api/routes/auth.py::login`
(257). **Disambiguator:** `"content-length"` occurs inside the primary function (39).
**Checked:** static against the installed FastAPI 0.136.3 source and the route declarations; no
large body was sent.

**Problem:** FastAPI reads and JSON-decodes the whole request body before it solves any
dependency. In the installed `fastapi/routing.py`, `body_bytes = await request.body()` is at 409,
`json_body = await request.json()` at 422, and `solve_dependencies` at 457. The project's
`enforce_declared_content_length` is attached as `dependencies=[Depends(...)]` (87), so it runs
after that read; it can return 413 for a declared oversized body but cannot prevent the buffering
or the JSON decode. The rate limit is inside the handler (108), so a body that fails validation
never reaches it. The project already states this ordering in
`AdmissionJsonGuardRoute` (`src/mkobi/api/routes/ingestion_batches.py` 79–99) and uses a route
class for the batch admission path (126) precisely because a `Depends` is too late.
`POST /auth/login` (249–274), `/auth/login/form` (277–302) and `/auth/register-request`
(744–758) have no body-ceiling guard at all; `LoginRequest.password` is a bare `str` (14), so
its only ceiling is nginx's `client_max_body_size` (`docker/nginx/nginx.conf.template` 47, 70;
default `512m` at `docker/docker-compose.yml` 476). The client-error documentation states a
declared oversized body is refused "before its values are parsed"
(`docs/08-security/client-error-reporting.md` 69–71); only Pydantic value validation is before
that point — the JSON document has already been parsed.

**Repro:** static. (1) FastAPI's ordering is the installed 0.136.3 `routing.py` lines above.
(2) A chunked `POST /api/v1/client-errors` with no `Content-Length` is fully buffered and decoded
before the guard (which has no declared length to check) returns. (3) A declared `Content-Length`
above `MAX_CLIENT_ERROR_BODY_BYTES` (262 144 at `src/mkobi/models/data.py` 61) is answered 413,
but only after the same buffering. (4) `POST /api/v1/auth/login` with an oversized `password` is
buffered, accepted by `EmailStr` on the only validated field, and only then reaches
`verify_password`, which truncates it to 72 bytes (`src/mkobi/core/security.py` 166–199).
(5) The container limit is 1 GiB (`docker/docker-compose.yml` 258) with four uvicorn workers
(`docker/Dockerfile` 254), so concurrent large bodies can exhaust it.

**Impact:** an unauthenticated caller can drive the single app container toward memory
exhaustion, forced garbage collection or an OOM kill without a credential. A killed container
takes every surface down until restart; `/health` probes only the database
(`src/mkobi/app.py` 334–368), so the cause is not visible from the probe alone.

**Root cause:** the byte-bound decision was placed in a dependency, which FastAPI solves after
the body read, while the edge cap was sized for authenticated uploads rather than anonymous
JSON; the auth request model has no field cap either.

**Why this band:** MEDIUM retained. It is a bounded resource/operability gap: the edge still caps
one request at 512 MiB and the outcome is pressure rather than a silent correctness or credential
failure. Not LOW: an anonymous caller can exhaust the container.

**Adjustment recorded:** the title's "login has no guard at all" is too broad. Login has a
dual rate-limit guard (`src/mkobi/api/routes/auth.py` 205–214); what it lacks is a body-ceiling
guard. The defect and the band are unchanged.

**Fix:** enforce the ceiling before the parser. Prefer one ASGI `RequestBodyLimitMiddleware` in
`core/` that counts `receive` events against a configured limit and returns the existing RFC 9457
413, registered in `create_app`; alternatively apply a route class like `AdmissionJsonGuardRoute`
to every anonymous JSON route. Exempt the multipart upload and managed-member paths, which stream
their own bounded artefacts. Add a `max_length`/byte validator to `LoginRequest.password` and
`ChangePasswordRequest.current_password` as defence in depth.

**Verify:** `new test needed: test_anonymous_json_body_is_refused_before_it_is_buffered`.

**Related:** EXT-011, EXT-012.

### EXT-014 — [LOW] — CONFIRMED (cause, fix and evidence corrected)

**Anchor:** `pyproject.toml::"tenacity>=9.1.4"` — resolves (line 35). Secondary anchors resolve:
`pyproject.toml::"httpx>=0.28.1"` (25), `"requests>=2.33.1"` (29), `"asgiref>=3.11.1"` (32),
`"pyjwt>=2.12.1"` (33), `"plotly>=5.20.0"` (22). **Disambiguator:** `"tenacity>=9.1.4"` occurs
inside `[project].dependencies`. **Checked:** ran; the import scan was re-executed in this
validation and returns no matches.

**Problem:** the production dependency set declares six direct distributions that no module under
`src/` imports. `plotly` appears only as the layout-template literal `"plotly_white"`
(`src/mkobi/config.py` 1541); `httpx` is used only by the test tier; `requests` arrives
transitively through the dev `docker` package (`uv.lock` 451–457); `tenacity` has no retry call
site; `pyjwt` sits beside the used `python-jose` (`src/mkobi/core/security.py` 11);
`asgiref` is a Django async helper in a non-Django stack. The startup gate is consistent with
this: `APP_REQUIRED_MODULES`/`WORKER_REQUIRED_MODULES` (`src/mkobi/startup.py` 22, 38) exclude
all six, and `tests/test_startup_dependency_gate.py` (37–46) asserts they are absent.
`tests/test_task_queue.py::TestServicesDoNotImportRq` (205) stays green.

**Repro:** re-run. The scan over every `src/**/*.py` for
`^\s*(import|from)\s+(httpx|tenacity|jwt|asgiref|plotly|requests)\b` returns no matches. The
only `plotly` occurrence is the template literal. `uv.lock` shows `docker` depends on `requests`
(456) and `testcontainers` is a dev entry (798). `httpx` is a direct `mkobi` dependency at
`uv.lock` 771, not a testcontainers transitive.

**Impact:** the image is larger and the vulnerability-scan surface wider than the code needs, and
the manifest reads as if the service had outbound HTTP, retry and JWT capability it does not
exercise. No runtime behaviour changes.

**Root cause:** manifest residue in `pyproject.toml` that the startup-gate split exposed but did
not create; `docs/SPEC.md` records it as hand-over `HO-7`, owned by phase 01, and deliberately did
not edit `pyproject.toml` during the external-boundary remediation. The input's "left when the
startup gate was split" is not reproducible — the split edited the required-module lists, not the
manifest — but the residue and the finding are unaffected.

**Why this band:** LOW retained; the rubric's LOW clause "a declared dependency or capability the
code does not implement" applies exactly.

**Adjustment recorded:** the fix says to keep `httpx` in `[dependency-groups].dev` "where the
test client needs it", but the dev group (`pyproject.toml` 211–225) does not declare `httpx` at
all. Removing it from `[project].dependencies` without adding it to `dev` would break the many
tests that import `httpx` directly. The corrected instruction is: remove the six from
`[project].dependencies`, **add** `httpx` to `[dependency-groups].dev`, keep `python-jose`,
regenerate `uv.lock`, and re-run the scan. The report's `Checked: ran` fence contains the
placeholder `matches-above` rather than the command output; that is recorded as `VAL-07-008`,
not a defect in the finding.

**Verify:** `new test needed: test_runtime_manifest_has_no_unreferenced_distribution`.

**Related:** HO-7; historical `EXT-009`.

### EXT-015 — [LOW] — RE-TYPED TO PHASE 08 (substantiated; outside phase 07's declared scope)

**Anchor:** `src/mkobi/models/dashboard.py::DashboardCreate` — resolves (133). Secondary anchors
resolve: `src/mkobi/models/layout.py::LayoutCreate` (48), `src/mkobi/models/layout.py::LayoutUpdate`
(66), `src/mkobi/models/user.py::UserUpdateRequest` (158). **Disambiguator:**
`"Model for creating new dashboard"` occurs inside the primary class docstring (134).
**Checked:** static.

**Problem:** the strict write-boundary policy is inconsistent. `DashboardUpdate` declares
`extra="forbid"` (227–228) and `DashboardCreate` declares no `extra` policy (152–172); Pydantic's
default is `ignore`, so an undeclared top-level key is silently dropped on create. `LayoutCreate`
(51–63), `LayoutUpdate` (72–84), `UserUpdateRequest` (163–170) and `UserUpdateActiveRequest`
(178–185) also declare no `extra`. `GraphCreate`/`GraphUpdate` (`src/mkobi/models/graph.py`
103–117, 126–136) and `ProcessingConfigUpdate` (`src/mkobi/models/processing_configs.py` 36–43)
do forbid. A `POST /api/v1/dashboards/` carrying a misspelled `descrption` answers `201` with a
null description; the same typo on `PUT /api/v1/dashboards/{id}` answers `422`.

**Repro:** static. (1) `DashboardCreate.model_config` supplies `from_attributes` and an example,
no `extra`; `DashboardUpdate.model_config` supplies `extra="forbid"`. (2) The create/update
siblings above supply no `extra`. (3) The OpenAPI document therefore publishes `additionalProperties: false` on the four DP-5
models while the create siblings publish no such constraint. (4) The shipped DP-5 regression
`tests/test_request_boundary_extra_forbid.py` declares its scope as the four models
(lines 1–15) and exercises exactly those; it contains zero cases for `DashboardCreate`,
`LayoutCreate`, `LayoutUpdate`, `UserUpdateRequest` or `UserUpdateActiveRequest`. (5) The nested
filter element's deliberate `extra="allow"` (`DashboardFilterConfig`, `src/mkobi/models/dashboard.py`
54) is a separate contract and must stay permissive; `tests/test_dashboards_api.py::test_undeclared_filter_keys_survive_a_save_round_trip`
(885) pins it.

**Impact:** an external consumer gets a success response that did not apply a field it sent and
only discovers it when the resource reads back with defaults; support cannot tell a dropped field
from an omitted one. The generated first-party client masks the problem.

**Root cause:** the `DP-5` remediation was scoped to four named models and declared the policy per
model rather than at a shared base (a shared base was unsafe because a parent's `extra` policy
propagates into nested `TypedDict` fields, as `docs/SPEC.md` 3.40 records); the remaining models
were never dispositioned.

**Why this band:** LOW is defensible under phase 07's rubric (an undocumented model-policy
divergence with a client-side consequence and no server-state corruption). It is **not** re-graded
here: phase 08 owns the boundary-validation discipline, and its MEDIUM clause "an unvalidated
boundary on a non-critical path" may apply. Phase 08 must settle the band when it adopts the
finding.

**Disposition:** substantiated, but re-typed to phase 08 (boundary validation discipline). Phase
07's own `Scope Boundaries` assigns "boundary-model strictness" to 08, and block 8 says "08 owns
the production-code boundary surface; this block owns the inbound integration boundary." Phase
08's report says the same divergence "is EXT-015's and was not re-filed"
(`.ai/audit/08-code-quality/findings.md` 761), so both phases defer to each other; the ownership
gap is recorded as `VAL-07-006`. `EXT-015` is excluded from the phase-07 actionable set and is
handed to 08 with its identifier preserved; it is not rejected.

**Fix (for phase 08 to choose):** either declare `extra="forbid"` individually on
`DashboardCreate`, `LayoutCreate`, `LayoutUpdate`, `UserUpdateRequest`, `UserUpdateActiveRequest`
and the remaining write models, or record each exception in the API documentation and the
published schema. Do not move the policy to a shared base, and do not override
`DashboardFilterConfig`'s nested `extra="allow"`.

**Verify:** `new test needed: test_create_and_update_reject_the_same_undeclared_field`.

**Related:** `docs/SPEC.md` row 3.40 (`DP-5`); phase 08 `QLT-001` (same models, different
defect); `VAL-07-006`.

## Validation-Level Findings

These are defects in the audit output or its tooling, graded on the phase-99 scale. The prefix
continues the prior phase-07 validation range: `VAL-07-005` is cited in `docs/SPEC.md` row 3.41,
so `VAL-07-001`–`005` are treated as taken and this pass starts at `VAL-07-006` rather than
re-minting a number.

| ID | Severity | Anchor | Title |
|---|---|---|---|
| VAL-07-006 | MEDIUM | `.ai/audit/07-external-boundary/findings.md::"#### EXT-015"` | EXT-015 is filed in the phase that disclaims it, and the owning phase defers it back |
| VAL-07-007 | LOW | `.kilo/commands/audit/phases/99-audit-validate.md::"- Template:"` | The validation phase's template path, zone rule and anchor base do not resolve against the template under validation |
| VAL-07-008 | LOW | `.ai/audit/07-external-boundary/findings.md::"matches-above"` | Two evidence fences carry synthesized markers instead of command output; one scope is narrower than its claim |
| VAL-07-009 | LOW | `src/mkobi/models/data.py::"before parsing"` | A source comment says the body guard runs before parsing; the executing path parses first |

### VAL-07-006 — [MEDIUM] EXT-015 has no owning phase

**Anchor:** `.ai/audit/07-external-boundary/findings.md::"#### EXT-015"` — resolves. Secondary:
`.kilo/commands/audit/phases/07-audit-external-boundary.md::"boundary-model strictness"` (Scope
Boundaries) and `.ai/audit/08-code-quality/findings.md::"EXT-015's"` (coverage table).
**Problem:** phase 07's `Scope Boundaries` assigns "boundary-model strictness" to phase 08, and
its block 8 closes with "08 owns the production-code boundary surface; this block owns the inbound
integration boundary." Phase 08's coverage table says the same divergence "is EXT-015's and was
not re-filed". The two reports therefore defer to each other; the phase file is itself
self-contradictory, because block 8's opening sentence invites the request-model convention
inventory that the scope paragraph assigns elsewhere. `EXT-015` is substantiated on the merits
(see above), so this is an ownership defect, not a wrong finding.
**Impact:** boundary-model strictness currently has no phase that will put it on a roadmap. A
reader who treats both reports as complete loses the work. The band is also unsettled: 08's
MEDIUM clause "an unvalidated boundary on a non-critical path" may apply, so the LOW may be too
low once the owning phase grades it.
**Fix:** assign exactly one owner and ensure exactly one report carries `EXT-015`; either phase
08 adopts it (with its own band), or phase 07's scope paragraph is amended to own the
request-model convention. Do not renumber or re-anchor the finding from this report.
**Verify:** not applicable (audit-tooling defect).

### VAL-07-007 — [LOW] The validation phase's template pointers and zone rule do not resolve

**Anchor:** `.kilo/commands/audit/phases/99-audit-validate.md::"- Template:"` and
`.codex/templates/audit-findings.md::"severity_taxonomy"`.
**Problem:** phase 99 declares the template at `.ai/audit/templates/audit-findings.md`; that path
is absent, and the resolving artefact is `.codex/templates/audit-findings.md`. The template's own
validation comment points at `.agents/skills/99-validate/references/workflow.md`, which is also
absent (this run used the legacy `.kilo` phase). The template's
`severity_taxonomy` example renders as
`.codex/audit-phases.md07-audit-external-boundary.md#severity-taxonomy`, which does not exist;
the input report correctly points at
`.kilo/commands/audit/phases/07-audit-external-boundary.md#severity-taxonomy`, which does. Phase
99 also mandates that each finding's "zone" be the block title quoted verbatim, but the resolving
template carries no `Zone` field, so the rule cannot be applied to any finding. The template's
anchor example is src-relative (`core/paths.py`) while its gate 1 requires the path to appear in
`git ls-files` (repo-relative); the input report follows the example, and all five anchors
resolve under `src/mkobi/`, but none of `core/security.py`, `api/routes/…`, `models/…`,
`services/…` appears in `git ls-files` as written. This is the same class as `VAL-04-005`; it is
recorded per phase rather than repaired from inside a per-phase run.
**Impact:** a reader following the template path finds nothing; the zone check was not
performable; a later run must know which path base the gate intends. No finding is invalidated.
**Fix:** repoint the phase's `- Template:` line and the template's `severity_taxonomy` example;
restore a `Zone` field or drop the mandate; state the anchor path base in the template.
**Verify:** `new test needed: test_audit_template_and_rubric_pointers_resolve` (or a doc-link check).

### VAL-07-008 — [LOW] Two `ran` fences carry synthesized markers; one namespace scan is narrower than its claim

**Anchor:** `.ai/audit/07-external-boundary/findings.md::"matches-above"` (EXT-014 evidence);
`.ai/audit/07-external-boundary/findings.md::"---no atomic primitive above---"` (EXT-011
evidence); `.ai/audit/07-external-boundary/findings.md::"Appendix E"`.
**Problem:** `EXT-014` declares `Checked: ran`, but its fence contains the placeholder
`matches-above` instead of the command output; template gate 4 requires the output to be pasted.
`EXT-011`'s search fence uses the synthesized marker `---no atomic primitive above---` rather than
raw output. `Appendix E`'s provenance command scans only `.ai/**/*.md`, while its supporting
claim also cites `docs/SPEC.md` and the design reference. This validation re-ran both searches
(both return no matches) and re-derived the namespace repository-wide, so every claim holds; the
defect is the evidence form, not the finding.
**Impact:** none on the audit's conclusions; the fences cannot be audited mechanically as written.
**Fix:** paste the raw output (or its empty result/exit status), or change `Checked:` to `static`
and state the absence; widen the namespace scan to the repository or restate its scope.
**Verify:** not applicable (evidence form).

### VAL-07-009 — [LOW] A source comment says the body guard runs before parsing

**Anchor:** `src/mkobi/models/data.py::"before parsing"` (lines 57–58).
**Problem:** the comment says "a body that announces a Content-Length above this is refused
before parsing". The executing path is a FastAPI dependency solved after
`body_bytes = await request.body()` and `json_body = await request.json()`
(`.venv/Lib/site-packages/fastapi/routing.py` 409, 422, 457); the refusal is before Pydantic
model validation, not before parsing. `src/mkobi/api/routes/client_errors.py` (33–35) words the
same fact correctly ("ahead of the model validation"). This comment is the artefact `EXT-013`
would leave behind as a false reassurance that the read is bounded.
**Impact:** a future maintainer may believe the anonymous body is bounded before it is buffered
and skip the `EXT-013` fix. No runtime behaviour changes.
**Fix:** correct the comment to "before Pydantic model validation"; do not change the guard's
placement from this report.
**Verify:** not applicable (comment correction).

## Cross-Finding Analysis

The ingress-abuse cluster holds, but it is not one finding. `EXT-011` (non-atomic
check-then-act) and `EXT-012` (TTL refreshed on every allowed request) share a method and a
remediation window, not a root cause: making the check atomic does not fix the window, and setting
the TTL once does not make the check atomic. The report calls them "merge candidates"; this
validation refutes that framing and keeps both actionable, co-scheduled but distinct, each with
its own regression test. `EXT-013` compounds the cluster from the other side: a rejected body
never reaches the counter, and the body is parsed before either the ceiling or the counter runs.
`EXT-014` is independent manifest residue with no behavioural overlap. `EXT-015` is a boundary
model-policy divergence; it touches the same dashboard models as phase 08's `QLT-001` but is a
different defect (the name rule, not the undeclared-key policy), so it is not a duplicate — it is
an ownership gap. No two audited findings contradict each other.

The vacuous-control angle explains why the defects survived: the shipped controls exist, declare
narrow scopes and decide nothing about the reported behaviour. `TestAsyncRateLimiterUnit` and
`test_auth.py` examine 0 concurrency cases; `MockRedis` examines 0 TTL-expiry cases;
`test_startup_dependency_gate.py` examines 0 `pyproject.toml` entries;
`test_request_boundary_extra_forbid.py` examines 0 create-side models. Each is green over the
exact gap its finding describes, and each is a remediation blocker rather than a pass.

## Roadmap

1. **Now:** `EXT-011` + `EXT-012` as one rewrite of `AsyncRateLimiter.check_rate_limit` and its
   sync twin (atomic check-and-increment; expiry set only on creation), with the `MockRedis`/
   `MockPipeline` doubles extended and the sequential tests kept green.
2. **Now, after the limiter lands:** `EXT-013` — a pre-parse ceiling for the anonymous JSON routes,
   chosen as one ASGI middleware (the smaller blast radius) with the multipart paths exempt.
3. **Then:** `EXT-014` — remove the six manifest entries, add `httpx` to the dev group, regenerate
   the lock, re-run the scan.
4. **Hand to phase 08:** `EXT-015` — 08 adopts it, settles the band under its own rubric, and
   chooses forbid-versus-document.
5. **Tooling, before the next phase run:** `VAL-07-006`–`VAL-07-009`.

## Rollout Safety

- **EXT-011:** the atomic form must preserve the `(allowed, retry_after)` contract and both
  failure arms; the six call sites and the sequential assertions must stay green. Extending the
  doubles is a test-only change; do not reinterpret the existing assertions as concurrency tests.
- **EXT-012:** existing keys already in Redis carry the old window; do not flush them. A bare
  `INCR` followed by a conditional `EXPIRE` is not enough: if the process dies between them the
  key has no TTL and the caller is refused until manual deletion. Put the conditional expiry in
  the same atomic operation as the increment.
- **EXT-013:** a global receive-counting middleware would also cap the authenticated 100 MiB
  upload and the managed-member upload. Scope it to the anonymous JSON routes or exempt the
  multipart paths; keep the 413 body RFC 9457 and the existing `test_client_errors.py` 413
  assertion true.
- **EXT-014:** `prod` builds with `uv sync --frozen --no-dev`, so moving `httpx` out of runtime is
  safe only if the dev group declares it; it does not today. `requests` must remain reachable for
  the dev `testcontainers`/`docker` chain. Regenerate `uv.lock` and re-run the scan in the same
  change.
- **EXT-015:** adding `forbid` can reject a client that sends a tolerated extra today; declare it
  per model, never on a shared base, and keep the nested `DashboardFilterConfig` `extra="allow"`
  and its round-trip test green. Phase 08 owns the decision.
- **VAL rows:** tooling and comment corrections, no runtime effect.

## Warnings

- **Architectural:** the limiter's check-then-act pattern exists in both the async and sync
  classes; fixing only the async one leaves a second site. The temp-password store shows the
  correct pattern (`GET`+`DELETE` inside one `MULTI`/`EXEC`), so the codebase already knows it.
- **Reliability:** `EXT-012` locks out a shared NAT at ordinary traffic and an uploader for an
  hour; `EXT-013` lets an anonymous caller drive the single 1 GiB app container toward OOM.
- **Maintainability:** one shipped comment says the body guard runs "before parsing"
  (`models/data.py`), and the client-error documentation implies it bounds the read; a future fix
  may be skipped on that belief.
- **Documentation:** `docs/01-auth/auth-api.md` publishes fixed windows the code does not
  implement; `docs/08-security/client-error-reporting.md` says "before its values are parsed",
  which is true only of Pydantic validation.
- **Cross-phase:** `EXT-015` has no owner (`VAL-07-006`); phase 15's `SEC-202` depends on
  `EXT-013`; phase 08 cross-references `EXT-015` without adopting it.

## Required Fixes

1. Resolve the `EXT-015` ownership gap before either phase 07 or phase 08 is treated as complete
   (`VAL-07-006`); do not renumber.
2. Repoint the phase-99 template path and the template's `severity_taxonomy` example, and either
   restore the `Zone` field or drop the mandate (`VAL-07-007`).
3. Paste the missing evidence output and widen the namespace scan (`VAL-07-008`).
4. Correct the `src/mkobi/models/data.py` "before parsing" comment in the owning task
   (`VAL-07-009`); never from this report.
5. Do not close `EXT-011`, `EXT-012` or `EXT-013` without the new concurrency, window and
   pre-parse tests named in their `Verify:` fields.

## Advisory Recommendations

- Prefer one ASGI `RequestBodyLimitMiddleware` over seven route-class applications for `EXT-013`;
  it is one registration and one configured ceiling, with a path predicate for the multipart
  exemptions.
- Implement `EXT-011` and `EXT-012` with one Lua script so the conditional expiry is atomic with
  the increment; it also gives the test double a single primitive to model.
- Add a shared manifest check that reads `[project].dependencies` and fails when a distribution
  has no `src/` importer (or is declared in the wrong tier), so `EXT-014` cannot regress.
- Add a documentation assertion that the body-ceiling sentence names the correct boundary
  ("before Pydantic validation"), so `VAL-07-009`'s class of comment cannot return.
- Record in phase 08's report that it has adopted `EXT-015` (with the band it settles), so the
  next tree-wide search does not show the concern as unowned.

## Appendices

### Appendix A — Finding-ID namespace ruling

The phase declares `EXT-` in its Report Output. This run mints `EXT-011`–`EXT-015`. Re-derived
provenance for the earlier range: `docs/SPEC.md` rows 3.33–3.41 name `EXT-001`–`EXT-010`;
`tests/test_startup_dependency_gate.py` (line 3), `tests/test_slash_routing.py` (line 1),
`tests/test_request_boundary_extra_forbid.py` (line 1) and `tests/test_config.py` (line 572)
carry `EXT-006`, `EXT-007`, `EXT-009` and `EXT-010`; `src/mkobi/app.py` (line 282) carries
`EXT-006`; `.ai/plans/design/references/SPEC.md` repeats the rows. A repository-wide search for
`EXT-[0-9]{3}` confirms the same ten and finds no `EXT-011`+ outside `.ai/audit/`; the sibling
reports that mention `EXT-011`, `EXT-013` and `EXT-015` (`15-security-baseline` and
`08-code-quality`) are cross-references to this report, not separate mints. The compound form is `EXT-011` (declared prefix + minted integer). The other
phases use `TOPO-`, `CFG-`, `TXN-`, `ART-`, `QLT-`, `TST-`, `OPS-`, `PERF-`, `AUTZ-`, `FE-`,
`MIG-`, `SEC-`, `DP-` and `VAL-`; no namespace is shared. **Ruling:** the declared namespace is
reused and continued at 011; no second namespace is minted; the in-source `EXT-00x` markers are
load-bearing remediation provenance and are retained, not retired as drift. No collision was
found. The input's Appendix E command scanned only `.ai/**/*.md`; the repository-wide
re-derivation here confirms its claim (`VAL-07-008` records the narrower fence, not a false
claim).

### Appendix B — Template contract

The resolving template is `.codex/templates/audit-findings.md`; the phase's declared
`.ai/audit/templates/audit-findings.md` is absent (`VAL-07-007`). Front matter: `phase`,
`phase_name`, `id_prefix`, `mode`, `report_status`, `severity_taxonomy` and `code_ref` are all
present (7/7); `code_ref` matches HEAD `d7ff8516`; `report_status` is `draft` (correct for a raw
report); `severity_taxonomy` resolves to
`.kilo/commands/audit/phases/07-audit-external-boundary.md#severity-taxonomy`. The raw report has
no `executor` field; the template does not mandate one for a raw phase report. Per finding, all
eleven mandated fields (Anchor, Disambiguator, Checked, Why this band, Problem, Repro, Impact,
Root cause, Fix, Verify, Related) are present for 5/5; each primary anchor's Disambiguator occurs
inside it (5/5). All five primary anchors and the fifteen secondary anchors resolve under
`src/mkobi/`; no `:<digits>` locator occurs in a locator field (line numbers appear only inside
evidence fences). The path base is src-relative while template gate 1 is repo-relative; this is
the template ambiguity recorded in `VAL-07-007`, and it invalidates no anchor. The template
carries no `Zone` field, so the phase-99 zone rule cannot be applied (`VAL-07-007`). The empty
state is not used because the report has findings. The report's `phase: "07"` matches the phase
that wrote it; no front-matter field is dishonest.

### Appendix C — Evidence re-derived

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
*(supports EXT-011 and EXT-012: the read is outside the pipeline; the compare is in Python; the
expiry is unconditional on the allowed path)*

```text
$ Select-String -Path src/mkobi/core/security.py -Pattern '\b(eval|evalsha|watch|unwatch|setnx)\b'
NO MATCHES
$ Get-ChildItem src -Recurse -Filter *.py | Select-String -Pattern '^\s*(import|from)\s+(httpx|tenacity|jwt|asgiref|plotly|requests)\b'
NO MATCHES
```
*(supports EXT-011's "no atomic primitive" and EXT-014's "no src/ consumer"; both re-run in this
validation, replacing the input's synthesized markers — `VAL-07-008`)*

```text
tests/conftest.py:413:    async def get(self, key):
tests/conftest.py:414:        return self._data.get(key)
tests/conftest.py:450:    async def expire(self, key, ttl):
tests/conftest.py:451:        self._ttls[key] = ttl
tests/conftest.py:453:    async def ttl(self, key):
tests/conftest.py:455:        return self._ttls.get(key, 300)
tests/test_rate_limiting.py:593:        for i in range(5):
tests/test_rate_limiting.py:597:        # 6th request should be blocked
tests/test_rate_limiting.py:599:        assert allowed is False, "6th attempt should be blocked"
```
*(supports EXT-012: the double stores a TTL and never expires it; the tests count sequentially)*

```text
.venv/Lib/site-packages/fastapi/routing.py:409:                body_bytes = await request.body()
.venv/Lib/site-packages/fastapi/routing.py:422:                                    json_body = await request.json()
.venv/Lib/site-packages/fastapi/routing.py:457:        solved_result = await solve_dependencies(
src/mkobi/api/routes/client_errors.py:30:async def enforce_declared_content_length(request: Request) -> None:
src/mkobi/api/routes/client_errors.py:87:    dependencies=[Depends(enforce_declared_content_length)],
src/mkobi/api/routes/client_errors.py:108:    allowed, retry_after = await rate_limiter.check_rate_limit(rate_limit_key, max_attempts=100, ttl=3600)
src/mkobi/api/routes/ingestion_batches.py:82:    FastAPI decodes a JSON body *before* it solves any dependency, so a
src/mkobi/api/routes/ingestion_batches.py:126:    route_class_override=AdmissionJsonGuardRoute,
src/mkobi/models/auth.py:13:    email: EmailStr
src/mkobi/models/auth.py:14:    password: str
docker/nginx/nginx.conf.template:47:        client_max_body_size ${NGINX_CLIENT_MAX_BODY_SIZE};
docker/nginx/nginx.conf.template:70:        location /api {
docker/docker-compose.yml:258:          memory: 1G
docker/docker-compose.yml:476:      NGINX_CLIENT_MAX_BODY_SIZE: ${NGINX_CLIENT_MAX_BODY_SIZE:-512m}
docker/Dockerfile:254:CMD ["uvicorn", "src.mkobi.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "4"]
```
*(supports EXT-013: the body is read/decoded before dependencies; the ceiling and the counter are
after that read; login's password is unbounded; the edge is 512 MiB and the container is 1 GiB /
four workers)*

```text
pyproject.toml:22:    "plotly>=5.20.0",
pyproject.toml:25:    "httpx>=0.28.1",
pyproject.toml:29:    "requests>=2.33.1",
pyproject.toml:32:    "asgiref>=3.11.1",
pyproject.toml:33:    "pyjwt>=2.12.1",
pyproject.toml:35:    "tenacity>=9.1.4",
pyproject.toml:211:[dependency-groups]
pyproject.toml:212:dev = [
pyproject.toml:213:    "pytest>=9.0.0",
pyproject.toml:214:    "pytest-asyncio>=1.3.0",
pyproject.toml:215:    "pytest-mock>=3.15.1",
pyproject.toml:216:    "pytest-cov>=5.0.0",
pyproject.toml:217:    "ruff>=0.15.1",
pyproject.toml:218:    "mypy>=1.10.0",
pyproject.toml:219:    "types-requests>=2.33.0.20260408",
pyproject.toml:220:    "testcontainers[postgres,redis]>=4.0.0",
pyproject.toml:221:    "types-pyyaml>=6.0.12.20260408",
pyproject.toml:222:    "types-aiofiles>=25.1.0.20260508",
pyproject.toml:223:    "pytest-xdist>=3.0.0",
pyproject.toml:224:    "watchfiles>=1.0.0",
pyproject.toml:225:]
uv.lock:451:name = "docker"
uv.lock:456:    { name = "requests" },
uv.lock:771:    { name = "httpx" },     # direct mkobi dependency
uv.lock:798:    { name = "testcontainers", extra = ["redis"] },
src/mkobi/config.py:1541:        template: str = "plotly_white"
```
*(supports EXT-014 and its corrected fix: `httpx` is not in the dev group, so the cleanup must
add it there)*

```text
src/mkobi/models/dashboard.py:133:class DashboardCreate(BaseModel):
src/mkobi/models/dashboard.py:152:    model_config = ConfigDict(
src/mkobi/models/dashboard.py:153:        from_attributes=True,
src/mkobi/models/dashboard.py:219:class DashboardUpdate(BaseModel):
src/mkobi/models/dashboard.py:227:    model_config = ConfigDict(
src/mkobi/models/dashboard.py:228:        extra="forbid",
src/mkobi/models/layout.py:48:class LayoutCreate(LayoutBase):
src/mkobi/models/layout.py:51:    model_config = ConfigDict(
src/mkobi/models/layout.py:66:class LayoutUpdate(BaseModel):
src/mkobi/models/layout.py:72:    model_config = ConfigDict(
src/mkobi/models/user.py:158:class UserUpdateRequest(BaseModel):
src/mkobi/models/user.py:163:    model_config = ConfigDict(
src/mkobi/models/user.py:173:class UserUpdateActiveRequest(BaseModel):
src/mkobi/models/user.py:178:    model_config = ConfigDict(
```
*(supports EXT-015: create and its siblings carry no `extra` policy while the update sibling
forbids; `tests/test_request_boundary_extra_forbid.py` 1–15 scopes its guard to the four DP-5
models and covers none of these)*

```text
$ python -c "import json; d=json.load(open('.ai/context/openapi.json',encoding='utf-8')); print('\n'.join(sorted(m.upper().ljust(6)+p for p,item in d['paths'].items() for m,o in item.items() if m in ('get','post','put','patch','delete') and 'security' not in o)))"
GET   /
GET   /health
POST  /api/v1/auth/login
POST  /api/v1/auth/login/form
POST  /api/v1/auth/refresh
POST  /api/v1/auth/register-request
POST  /api/v1/client-errors

$ (repository-wide search for EXT-[0-9]{3}; grep tool, .venv excluded)
EXT-001 … EXT-010 appear in docs/SPEC.md, tests and src; EXT-011+ appear only under .ai/audit
```
*(supports EXT-013's anonymous surface and Appendix A's namespace ruling; the OpenAPI file was
read, not regenerated)*

### Appendix D — Coverage ledger and residual footer

| Validation block | Reached | Items re-derived |
|---|---|---|
| 1. Claim re-derived from the executing path | yes | 5/5 findings; 5/5 primary and 15/15 secondary anchors; 5/5 disambiguators; 5 causes tested separately; 4 confirmed in place, 1 re-typed |
| 2. Vacuous-control angle and bindings | yes | 6 shipped controls: rate-limit unit/integration (0 concurrency items), `MockRedis` TTL (0 expiry items), `test_startup_dependency_gate` (0 manifest items), `test_client_errors` 413 (1 post-parse item), `test_streaming_size_limit` (streamed-body items), `test_request_boundary_extra_forbid` (4/4 DP-5 models, 0 create models). Four controls are green over the exact gap their finding names. Phase 07 binds neither shared angle by name; no drifted binding |
| 3. Grade against the phase rubric | yes | 5 bands; 0 re-graded; `EXT-011` HIGH, `EXT-012`/`EXT-013` MEDIUM, `EXT-014` LOW retained; `EXT-015` deferred to phase 08's rubric (potential MEDIUM) |
| 4. Which side moves | yes | 4 code-load-bearing (`EXT-011`, `012`, `013`, `014`); 1 unresolved code-vs-document direction deferred to 08 (`EXT-015`); no dead-code label. Documentation corrections named for `EXT-012`, `EXT-013`, `VAL-07-009` |
| 5. Recommendation executable | yes | 4 executable after correction (`EXT-011`, `012` with atomic conditional expiry, `013` with one chosen middleware, `014` with `httpx` added to dev); 1 unusable until phase 08 chooses forbid-versus-document (`EXT-015`) |
| 6. Cross-phase conflict, ownership, merge, seam | yes | siblings 01–16 raw and 01–06 validated searched for the five IDs and the HO-7 / rate-limit / strictness subjects; 01, 08 and 15 read in detail; 0 merges; 1 ownership conflict (`EXT-015`); 3 cross-references (15→`EXT-011`/`013`, 08→`EXT-015`); 1 seam violation (`EXT-015` outside phase 07's declared scope) |
| 7. Finding-ID namespace | yes | `EXT-` declared and minted at 011; `EXT-001`–`010` reproduced; 0 collisions; compound form `EXT-011`; no reuse across phases; 0 unreproducible provenance; ruling in Appendix A |
| 8. Shared template contract | yes | 7/7 front-matter fields; 11/11 per-finding fields for 5/5; no `Zone` field in the resolving template; 1 anchor-base ambiguity; 1 evidence-form defect (`VAL-07-008`); 0 reports with a wrong `phase:` value |
| 9. Input rests on its own blocks | yes | 5/5 map to declared blocks (1, 4, 7, 8, 9); every finding also rests on an independent observation or probe; no finding arrived from an angle the declared blocks do not name |
| 10. Report as artefact | yes | tally 5 = 4 confirmed + 1 re-typed; IDs preserved; `EXT` and `VAL` tables separate; no mandatory field missing; no unsettled claim recorded as confirmed |
| 11. Shared angles defined once | yes | the vacuous-control angle is not bound by name in phase 07; the cross-resource side-effect angle is not bound either (block 6 defers it to phase 05); 0 drifted bindings, 0 citations of an undefined angle |

Not settled in this environment, and never recorded as confirmed beyond the static proof stated
above: a parallel sign-in burst against a real Redis (`EXT-011`), a TTL advance under continuing
traffic (`EXT-012`), and a large anonymous body against a running app (`EXT-013`); the actual
Docker subnet and the `FORWARDED_ALLOW_IPS` default; drift between `.ai/context/openapi.json` and
this tree (the file was read, not regenerated); and the project test/lint/type gates (not run).
`EXT-014`'s "ran" claim was re-executed as a static search; no database, cache or container was
started for any finding.
