# Task 211 — Backend/worker configuration ownership and contract audit

**Status:** read-only audit complete. Three artifacts produced; no source, test, config, migration or lockfile was modified.
**Evidence revision:** `018298216f4f6ae0d8c04792b182c47ae0e5b5ce` (branch `feat/react`).
HEAD was exactly `0182982` for the whole audit, so every in-scope measurement and every `path:line` citation below is against that revision. At delivery HEAD had advanced to `b894c5c96b0c76c2d0a81c88db88c7cc913520c8` (six commits, all documentation/tooling from the dependency batch and the sibling audits). I re-checked only my in-scope paths: `git diff --stat 0182982..HEAD -- src tests` touches exactly one path — the newly tracked `tests/test_dependency_scan.py` (+331) — and **no existing `src/` or `tests/` file changed**, so every observation here remains valid at the new HEAD. Consequence for coverage, stated plainly: `git ls-files src tests` is now **343**, while this ledger stays pinned at `0182982` with **342** rows (the correction instruction forbids ledger-row edits). One `reviewed_no_policy` row for `tests/test_dependency_scan.py` must be added by the consolidator, or by a re-issue at ≥ `b894c5c9`, before the "every tracked file accounted for" criterion is re-accepted. [observation]
**Interpreter:** `.venv/Scripts/python.exe` (Python 3.14.0, pydantic 2.13, sqlalchemy 2.0.50, rq 2.9.1). The default `python` lacks sqlalchemy and is not usable for these probes.
**Scope:** every tracked file under `src/` (156) and `tests/` (186) = **342** files, plus read-only cross-layer reads in `frontend/`, `alembic/`, `docker/` for tracing only (owned by 212/213).

Labels used below: **[observation]** = measured or read directly; **[proposal]** = my recommendation; **[unmeasured]** = assumption or inference not executed.

---

## 1. Deliverables and coverage

| Artifact | Rows | Composition |
| --- | --- | --- |
| `.ai/research/configuration/211-backend-file-ledger.csv` | **342** (exact) | 132 `reviewed_with_policy`, 200 `reviewed_no_policy`, 10 `excluded`/`fixture` |
| `.ai/research/configuration/211-backend-configuration-inventory.csv` | **166** concepts | operational 52, internal_constant 39, api_contract 38, infrastructure 20, derived 7, secret 6, design_token 4 |
| this report | — | — |

Ledger denominator: `git ls-files src tests` at `0182982` returns 342 paths (src 156, tests 186); the row count equals it exactly. Every row carries `evidence_revision=018298216f4f6ae0d8c04792b182c47ae0e5b5ce`. At delivery HEAD (`b894c5c9`) the denominator is 343 because of one newly tracked dependency-scan test — see the revision note at the top; that row is deliberately not added here.

Exclusions (10, all legitimate historical artifacts, **not defects**): `tests/dashboard_packages/fixtures/theiss_frozen_v1/*.json` (6) and `tests/dashboard_packages/fixtures/theiss_design_v2/*.json` (4). These are the frozen B07 acceptance baseline and the accepted v2 design snapshot. They are pinned by content, not by convenience: `tests/dashboard_packages/test_package_v2_resource.py` asserts the packaged resource equals the v2 fixture file by file and digest, and `tests/dashboard_packages/theiss_v2_package_rollback.py` holds `FROZEN_V1_FINGERPRINT` for the v1 fixture with the rollback and rehearsal suites consuming it. Rewriting either would invalidate the acceptance evidence. [observation]

No generated file and no binary file exists under `src/` or `tests/`. The non-`.py` tracked files are the ten fixtures above, five dashboard-package JSON resources, `src/mkobi/settings/app.yaml`, `src/mkobi/settings/README.md` and `src/mkobi/py.typed`; all were reviewed as source. [observation]

**Review convention stated honestly:** a file is `reviewed_with_policy` when it defines, reads or pins a *configuration concept* (deployment setting, named internal bound, API size/vocabulary contract, derived value, secret). A single-field string-length constraint inside one DTO (for example `GraphCreate.name` `min_length=1`) is DTO-local and is recorded as `reviewed_no_policy`, not invented as a setting. I read every file in scope at least at the level of its module docstring, public definitions, numeric constants and settings references, and read the policy-bearing modules in full (§3). [observation]

**What was executed (read-only):** nested `ManagedBatchSettings`/`Settings` env-override probes, `BatchCreateRequest` 64/65/500/501 probes, `BatchStatus` 500-member probe, OpenAPI schema introspection, `rq` default-timeout inspection, and `git grep`/file reads. **Not executed:** docker, database, live services, imports of untracked `.env*` files. No `.env` was read; `Settings(_env_file=None)` was used in probes so a repository `.env` could not influence a result.

---

## 2. Executive summary — severity order

The promise that fails hardest is the one the audit was commissioned for: **`max_members` is configurable in name only.** A deployment can lower it (and B07 does, to 35) but cannot raise it even to 65, because the setting's own validator caps it at 64 and four further layers independently cap it at 64/63.

1. **F1 — the deployment policy cannot express the requirement.** `ManagedBatchSettings.max_members` is `Field(default=64, ge=1, le=64)` (`src/mkobi/config.py:610`). `MANAGED_BATCH__MAX_MEMBERS=500` is refused at settings construction. Measured. [observation]
2. **F2 — the same policy is duplicated as four structural invariants** (public DTO, internal admission DTO, worker check, ORM/DB CHECK). Any one of them alone blocks >64. The service's `len(request.members) > max_members` guard is therefore only reachable for *lowered* settings. [observation]
3. **F3 — latent worker crash for an already-accepted large inventory.** `run_ingestion_batch` rebuilds `BatchAdmission` from database rows (`src/mkobi/workers/ingestion_batch_worker.py:352`), and that model still enforces `max_length=64`. A >64 inventory would raise outside any failure-settlement arm and end as an opaque `FAILED` after `max_attempts` redeliveries. [observation]
4. **F4 — lowering `max_members` breaks batches that were already accepted.** `prepare_batch` re-checks the *live* setting against the *persisted* inventory (`src/mkobi/data/processing/package_batch.py:721`). [observation]
5. **F5 — the admission window is not advertised; the browser owns a hard 110 s.** Server persists a 120 s deadline, the client hard-codes `budgetMs: 110_000`, and `BatchStatus` carries no admission/expiry field. Raising the server value cannot reach the UI. [observation]
6. **F6 — policy lifetime is mixed:** admission deadline and lifetime are persisted; job timeout, lease, heartbeat and the advertised observation window are read live, so an accepted batch's execution and advertised timing change on restart/operator edit. [observation]
7. **F7 — `job_timeout_seconds` has no upper bound and is missing from the coherence validator**, so it can exceed `lifetime_seconds` and the lease relationships are only partly checked. [observation]
8. **F8 — no application-level request-body bound before DTO materialization.** Only nginx `client_max_body_size` (512 MiB default) and post-parse `maxItems: 64` stand between a caller and a fully parsed body. The one earlier bound in the tree is the client-error endpoint. [observation]
9. **F9 — the managed per-member compressed limit is silently capped by a legacy upload setting** through `min(upload.max_file_size, managed.max_member_compressed_bytes)`. Raising the managed value alone changes nothing. [observation]
10. **F10 — `database.lock_timeout_ms` has no validation**, and its documented relationship to the stale-processing backstop exists only in a comment; `0` would disable PostgreSQL's lock timeout. [observation]
11. **F11 — the legacy upload path inherits RQ's 180 s job timeout** while stale recovery waits 30 minutes, so the two halves of one user-facing operation use unrelated timing authorities. [observation]
12. **F12 — `src/mkobi/settings/app.yaml` is a second copy of many code defaults** and outranks them, so editing a `Field` default silently does nothing. [observation]
13. **F13 — `src/mkobi/settings/README.md` documents values that are wrong** (30-minute access token, `DATABASE__USER=postgres`) and a variable that is not a field (`API_BASE_URL`). [observation]
14. **F14 — 12 routes repeat the pagination bound `100/1000`** with no single owner. [observation]
15. **F16/F17 — there is no runtime capability projection, and generated TypeScript from today's OpenAPI would bake `maxItems: 64` in as a static ceiling.** [observation] + [proposal]
16. **F18 — thirteen managed-batch settings (and `DATA__*`, JWT TTLs, pool, stale and retention keys) have no Compose projection**, so in the shipped topology they cannot be set by an operator at all. [observation; 213 owns the fix]

---

## 3. Method and evidence base

### 3.1 Documents read first
Task 211 YAML; plan 79 (method, ledger/inventory columns, finding schema, confirmed-problem table); `docs/06-backend/configuration-management-standard.md` (classification authority); `AGENTS.md` at `0182982`; the batch triage `.ai/tmp/audit-211-213-batch.md` (premises reused, not re-derived, and spot-checked).

### 3.2 Modules read in full (policy-bearing)
`src/mkobi/config.py` (1304 lines), `models/enums.py`, `models/ingestion_batch.py`, `models/dashboard_query.py` (request bounds), `models/data.py` (bounds), `api/routes/ingestion_batches.py`, `api/routes/upload.py`, `api/routes/client_errors.py`, `api/routes/auth.py` (rate-limit and token paths), `api/deps.py`, `app.py`, `core/security.py`, `core/redis_client.py`, `core/task_queue.py`, `core/logging_config.py`, `core/reconciler_lease.py` (constants + lifecycle), `services/ingestion_batch_service.py`, `services/ingestion_batch_reconciliation.py`, `services/file_processing.py`, `services/file_cleanup.py`, `data/processing/package_batch.py` (budget/prepare paths and the merge tail), `data/loaders/loader.py` (head + size probe), `data/storage/manager.py` (statement derivation), `workers/ingestion_batch_worker.py`, `db/repositories/ingestion_batch_repo.py`, `db/models/ingestion_batch.py`, `db/session.py`, `rq_worker_wrapper.py`, `utils/batch_staging.py`, `settings/app.yaml`, `settings/README.md`, plus targeted reads of the test modules that pin these values.

### 3.3 Probes actually run (outputs reproduced verbatim in Appendix A)

| Probe | Result |
| --- | --- |
| `ManagedBatchSettings(max_members=64)` | accepted |
| `ManagedBatchSettings(max_members=65)` | `less_than_equal`: "Input should be less than or equal to 64" |
| `ManagedBatchSettings(max_members=500)` | `less_than_equal`: same |
| `Settings(_env_file=None)` with `MANAGED_BATCH__MAX_MEMBERS=500` | rejected, `loc=('managed_batch','max_members')`, `ctx={'le':64}` |
| `Settings(_env_file=None)` with `...=35` | accepted, value 35, `job_timeout=900 admission=120 lease=120` |
| `BatchCreateRequest` with 64 members | accepted |
| `...` 65 / 500 / 501 | `too_long`: "Tuple should have at most 64 items after validation" |
| `BatchAdmission.model_fields['members']` metadata | `[MinLen(1), MaxLen(64)]` |
| `BatchStatus` with 500 members | **accepted** (status projection is not the cap) |
| OpenAPI `BatchCreateRequest.members` | `{"maxItems": 64, "minItems": 1}` |
| OpenAPI `BatchStatus` | only timing field is `observation_window_seconds` |
| `rq` 2.9.1 `Queue.DEFAULT_TIMEOUT` | **180** s (`rq/queue.py:103` in the venv) |

### 3.4 Things I did **not** claim
- I did not start docker or a database, so I have **no** measurement of a live deployment's effective values. Every "effective" number below is either a code default, a probe of the model, or a value the repository's own tests pin.
- I did not verify the running B07 overlay's effect; I read its literals and cite 213 for deployment precedence.
- I did not re-derive migration history beyond the ORM/CHECK text and the one migration line needed to locate the constraint; 213 owns it.

---

## 4. The max-members chain, end to end

### 4.1 Authority and projections

| Layer | Location | Bound | Class |
| --- | --- | --- | --- |
| Deployment setting | `src/mkobi/config.py:610` | `Field(default=64, ge=1, le=64)` | operational (the intended authority) |
| Public request DTO | `src/mkobi/models/ingestion_batch.py:459` | `BatchCreateRequest.members: min_length=1, max_length=64` | api_contract |
| Internal admission DTO | `src/mkobi/models/ingestion_batch.py:65` | `BatchAdmission.members: min_length=1, max_length=64` | api_contract |
| Service guard | `src/mkobi/services/ingestion_batch_service.py:339` | `len(request.members) > config.managed_batch.max_members` | projection |
| Repository guard | `src/mkobi/db/repositories/ingestion_batch_repo.py:66` | `len(admission.members) > settings.max_members` | projection |
| Worker prep guard | `src/mkobi/data/processing/package_batch.py:721` | `len(admission.members) > settings.max_members` | projection |
| ORM/DB | `src/mkobi/db/models/ingestion_batch.py:88`, `:153` | `expected_members BETWEEN 1 AND 64`, `ordinal BETWEEN 0 AND 63` | persistent integrity (213 owns the migration) |
| Browser | `frontend/src/features/upload/model/managedBatchState.ts:40` (212 scope) | `MAX_BATCH_MEMBERS = 64` | mirror |

[observation] The setting is the only *validated* authority, and it is the one that refuses the requirement. Everything below it repeats 64, so "raise the env var" fails at the first layer and would fail at four more if it did not.

`BatchInput` is **not** the batch. `BatchCreateRequest.members` is a tuple of `BatchInput`, and each `BatchInput` describes exactly one file: `filename` (`min_length=1, max_length=255`) plus `extension` (`FileExtensionEnum`). `BatchInput.extension` accepts the values `"csv"` and `"csv.gz"` **without a leading dot** (`src/mkobi/models/enums.py:192-193`), and the validator requires the filename to end with `"." + value` (`models/ingestion_batch.py:451`). A synthetic probe that writes `"extension": ".csv"` is refused for the wrong reason — worth stating because a naive 500-member fixture will fail on the extension, not on the count. [observation]

### 4.2 Proof of the 500-member refusal at the model seams
The probe output in §3.3 is the falsifiable evidence: 64 accepted, 65 and 500 refused at the DTO with `too_long`; `max_members=500` refused at the setting with `less_than_equal`. The two refusals are independent — even a patched DTO would be stopped by the setting's `le=64`, and even a patched setting would be stopped by the DTO. [observation]

### 4.3 Every reader/reconstructor that could reject an already-accepted >64 inventory
This is the core deliverable. I traced all construction sites of the admission contract and all reads of the member inventory:

| # | Reader | Location | Behaviour for >64 | Settles an error? |
| --- | --- | --- | --- | --- |
| R1 | `IngestionBatchRepository.create_admission` | `db/repositories/ingestion_batch_repo.py:66` | raises `ValueError` before insert | yes (service rolls back) |
| R2 | DB CHECK on insert/update | `db/models/ingestion_batch.py:88`, `:153` | `IntegrityError` at flush | yes (service rolls back) |
| R3 | `BatchAdmission` construction at create | `services/ingestion_batch_service.py:346` | `ValidationError` (max_length) | yes (rollback) |
| R4 | `BatchAdmission` reconstruction in the worker | `workers/ingestion_batch_worker.py:352` | `ValidationError` **outside** the failure arm | **no** — see below |
| R5 | `prepare_batch` live-setting check | `data/processing/package_batch.py:721` | `FILE_TOO_LARGE` "Managed member count exceeded" | yes (typed failure path) |
| R6 | `IngestionBatchService.status` member projection | `services/ingestion_batch_service.py:283-312` | **no cap**; 500 `BatchMemberStatus` entries validate (probe) | n/a |
| R7 | `rebuild_options` per-member loop | `workers/ingestion_batch_worker.py:183-231` | no member-count dependency | n/a |
| R8 | `_ready()` count/status predicate | `db/repositories/ingestion_batch_repo.py:124-137` | compares member count to `expected_members`; count-agnostic | n/a |
| R9 | singleton/ordinal uniqueness | `models/ingestion_batch.py:67-73`; `db/models/ingestion_batch.py:149-153` | `ordinal BETWEEN 0 AND 63` rejects ordinal ≥ 64 at the DB | yes (DB) |

**R4 is the dangerous one.** `run_ingestion_batch` claims the batch, commits, then reads members and builds `BatchAdmission`. A `ValidationError` there propagates out of the coroutine; RQ records a failed job, but the batch row keeps `status=preparing` with a live lease. The reconciler eventually revokes and redelivers under a new generation (`services/ingestion_batch_reconciliation.py:88-93`), which hits the same construction, until `attempts >= max_attempts` and `revoke_and_redeliver` writes `FAILED` **without an error object** (`db/repositories/ingestion_batch_repo.py:599-608`). The user-visible outcome would be "failed, no reason". [observation of the code path; unmeasured because no such batch can currently exist]

**R5 is the reachable one today.** `max_members` can be lowered (B07 pins 35). If an operator creates a 35-member batch and then restarts with `MANAGED_BATCH__MAX_MEMBERS=10`, `prepare_batch` refuses the *already accepted* inventory with `FILE_TOO_LARGE`. That is a persisted-policy violation: the acceptance decision was made under the old value, and nothing froze it. [observation]

### 4.4 What has to change, in dependency order
[proposal] (no implementation here; Codex decides)

**Ownership of this half:** 211 owns the settings/DTO/service half of the change described below. The schema and migration half belongs to 213 (its D1). The two halves are one change, and the final choice between the alternatives below is Codex's consolidation ruling plus user approval — not this audit's. No second audit needs to restate this section; 213 D1 should cite it and change only the persistence side.

1. Remove `le=64` from the setting and give the count a validated upper bound that is a real capacity statement (finite, positive), not a mirror of a DTO literal.
2. Remove the member-count maximum from the DTOs entirely: `BatchCreateRequest` and `BatchAdmission` carry **no** count maximum, and admission is enforced where the policy already lives — `src/mkobi/services/ingestion_batch_service.py:339` against the resolved setting, plus the repository guard at `src/mkobi/db/repositories/ingestion_batch_repo.py:66`. The DB half (dropping `BETWEEN 1 AND 64` / `ordinal BETWEEN 0 AND 63` while keeping positivity, contiguity, uniqueness and FKs) is 213's D1.
   **Why no published count maximum:** a derived `max_length` would publish `maxItems` in OpenAPI (`models/ingestion_batch.py:459` today yields `maxItems: 64`), which F17 shows would bake a deployment policy into every generated client. A count is policy, so it must not be a schema constant. **Rejected alternative, in one line:** keeping a derived `max_length` on the DTOs would publish `maxItems`, freezing the policy in generated clients and defeating the capability channel of §5.4.
   **The structural bound that stays:** request-body protection is a different kind of bound. A create-batch body ceiling derived from the effective member policy plus the filename ceiling (plus a fixed envelope) is a *transport/memory* limit, not a deployment mirror: it bounds one request's bytes, not how many members a deployment accepts, and it must therefore be a real limit even when `max_members` is 500 (see §6).
3. Make preparation compare the persisted count, not the live setting: `len(admission.members)` against `expected_members` read from the same batch row the worker already loads. This is the smallest change: `expected_members` is **already** persisted at admission (`db/repositories/ingestion_batch_repo.py:74`) and `_ready()` already compares the member count against it (R8, `:124-137`), so the comparison needs no DDL and can never reject a legitimately accepted batch. Persisting a *new* frozen-count column is a demoted alternative only: it would require a migration that 213 does not schedule and would change 213's rollout order.
4. Rebuild the admission contract in the worker without re-validating the *count* against a deployment setting — validate integrity (ordinals, uniqueness, references) and the persisted policy, not today's environment.

Acceptance check (falsifiable): with `MANAGED_BATCH__MAX_MEMBERS=500`, POST 500 tiny members → 201; 501 → 422 problem+json with `VALIDATION_ERROR` and no durable row; restart the API and worker with `...=10` between finalize and preparation → the accepted 500-member batch still completes; the existing 35-member B07 path is unchanged. [proposal]

---

## 5. Admission timing, the 110-second window, and policy lifetime

### 5.1 Who owns the deadline
[observation]

- **Server admission deadline is persisted at creation**: `admission_deadline = now + admission_timeout_seconds` (`db/repositories/ingestion_batch_repo.py:78-79`), default 120 s (`config.py:621`), plus `expires_at = now + lifetime_seconds` (`:80`).
- **The upload endpoint enforces the persisted one, not the setting**: `deadline = min(batch.admission_deadline, batch.expires_at)` (`services/ingestion_batch_service.py:386`), wrapped in `asyncio.timeout` (`:421-423`), and re-checked in SQL on every state write (`admission_is_live`, `record_uploaded_member`, `accept_admission`).
- **Finalize requires the same deadline**: `accept_admission` predicate includes `admission_deadline > clock_timestamp()` (`db/repositories/ingestion_batch_repo.py:195-209`).
- **The browser owns a different, fixed number**: `ADMISSION_LIMITS.budgetMs = 110_000` (`frontend/src/features/upload/model/useManagedBatchController.ts:226`), enforced by `isBudgetSpent()` at `:1545`, with the comment at `:217-220` calling it "the shared timing contract's whole local admission/transfer/finalize window".
- **Nothing advertises the server window**: `BatchStatus` has no `admission_deadline`/`expires_at`; its only timing field is `observation_window_seconds` (verified by schema introspection). [observation]

So: the server is authoritative for a *batch that already exists*; the client is authoritative for *how long it is willing to keep trying*, and that number is a compiled constant that no deployment can change.

### 5.2 The consequence of changing the setting
[observation]
- Lowering `ADMISSION_TIMEOUT_SECONDS` (say 60) makes the server refuse before the client's 110 s budget: the client's last uploads/finalize receive `INVALID_TRANSITION` "Batch admission deadline elapsed" (`services/ingestion_batch_service.py:479-483`). Recoverable and honest, but the UI's own budget is now a lie.
- Raising it (say 600) has **no effect on the browser at all**; the client abandons at 110 s with a local timeout while the server would still accept. The two authorities silently disagree in the direction the deployment cannot influence.
- The default pair (110 vs 120) is coherent only by construction: 10 s of slack, undocumented except in two comments. [observation]

### 5.3 Freeze list for a new admission
[proposal] Freeze at admission (persist) the values that decide whether an accepted batch can finish. One item below needs no new storage — it only needs to be *read*:
- effective member count (`max_members` at acceptance) — the accepted count is already persisted as `expected_members` (`db/repositories/ingestion_batch_repo.py:74`); the defect is that preparation compares the live setting instead of that value (`data/processing/package_batch.py:721`). Compare against the persisted count; no new column (§4.4 step 3);
- admission deadline — already persisted;
- execution deadline (`job_timeout_seconds`) — **not** persisted; read live at `workers/ingestion_batch_worker.py:374` and `:453`;
- lease/heartbeat — **not** persisted; read live at every renewal;
- the advertised observation window — **not** persisted; recomputed per status read (`services/ingestion_batch_service.py:326-329`).

Keep live (safe to change, and desirable): reconciliation cadence, cleanup bounds, `max_rows_*`, filter-value cardinality, logging. [proposal]

### 5.4 Minimum capability projection
[proposal] One authenticated, dashboard-scoped read (no new framework) returning only: effective `max_members`, effective per-member compressed/expanded limit, total limits, accepted input kinds, and the admission window in seconds with which instant it starts from. The browser then derives its own budget from the server value instead of `110_000`, and `BatchStatus` continues to carry the observation window. Cross-link 212 for the consumer side; do not invent a second endpoint in 212.

Acceptance check: with `ADMISSION_TIMEOUT_SECONDS=600`, a loaded capability response reports 600 and the browser does not abandon at 110 s; with 60, it reports 60 and reports the refusal as a deadline refusal, not a network error. [proposal]

---

## 6. Request-body protection before DTO materialization

[observation] There are exactly three relevant facts:

1. **No application middleware or dependency bounds a JSON request body.** `create_app` installs CORS, GZip and security headers only (`src/mkobi/app.py:300-317`). The single pre-parse Content-Length guard in the tree is the client-error endpoint (`api/routes/client_errors.py:30-50`, ceiling `MAX_CLIENT_ERROR_BODY_BYTES=262144` at `models/data.py:61`). [observation]
2. **The edge does bound it.** nginx carries `client_max_body_size ${NGINX_CLIENT_MAX_BODY_SIZE};` (`docker/nginx/nginx.conf.template:47`, rendered by `docker/nginx/entrypoint-render.sh:16`), defaulting to `512m` (`docker/docker-compose.yml:413`; also `512m` in `docker/docker-compose.b07.override.yml:81`). That is a *transport* bound for every route, including `POST /dashboards/{id}/ingestion-batches`. [observation; deployment precedence is 213's]
3. **The semantic bound is applied only after the body is fully parsed.** `BatchCreateRequest.members` validates `maxItems: 64` post-parse; `DashboardPackageQueryRequest` re-serialises and rejects above `MAX_REQUEST_BYTES = 1 MiB` also post-parse (`models/dashboard_query.py:199`). A create-batch body that is legal at 64 members is a few kilobytes (64 × roughly 60 bytes of filename plus extension); the only thing preventing a 500 MB body from being materialised in the API process today is nginx. A direct API caller (or a Compose topology without the edge) reaches the parser with no project bound. [observation]

[proposal] Do not remove the edge bound and do not introduce unbounded streaming parsing. Add a **small, early, semantic** bound on the create-batch route: a dependency that refuses a declared `Content-Length` above a value derived from the effective member policy and the filename ceiling (plus a fixed envelope), answered as RFC 9457 413; and, for a chunked body, a bounded reader. The pattern already exists in this repository (`enforce_declared_content_length`), so this is reuse, not a new framework. Keep nginx as defence in depth.

Compatibility risk: a legitimate 500-member declaration body must still fit — derive the bound from the policy rather than hard-coding a number, otherwise the fix re-creates F1 at the transport layer.
Acceptance check: with `max_members=500`, a 501-member body is refused **before** model construction (assert no `BatchCreateRequest` instance is created, e.g. by timing or by a counting validator), and a body of 600 MB is refused with 413 at the app when the edge is bypassed. [proposal]

---

## 7. Configuration ownership map (summary; full detail in the inventory CSV)

### 7.1 Groups and owners
[observation unless stated]

| Group | Owner (authority) | Concepts | Deployment override |
| --- | --- | --- | --- |
| Tier/app identity | `config.Settings`, `config.AppSettings` | environment, debug, name, version, cookie secure | ENV |
| Database | `config.DatabaseSettings` | host/port/name/user/password, test db, admin creds, pool (4), application name, lock timeout | ENV |
| Auth | `config.JWTSettings`, `core.security` | secret, algorithm, access/refresh TTL, bcrypt rounds, 72-byte password bound, cookie name/flags, revocation TTL (derived), per-site rate limits | ENV for TTLs/secret only |
| Managed ingestion | `config.ManagedBatchSettings` | 22 operational bounds | ENV |
| Legacy upload/loader | `config.UploadSettings`, `models.data.LoaderConfig` | size, extensions, lazy threshold, temp dir, MIME vocabulary, loader 1 GiB ceiling | ENV |
| Read path | `config.DataSettings`, `models.dashboard_query` | row caps, filter cardinality, query timeout/grace, request bounds, option paging | ENV for the four policy values only |
| API shape | route `Query` literals, `models.data`, `models.ingestion_batch` | pagination 100/1000, filter payload bounds, client-error bounds, member/count/ordinal, diagnostics caps, error vocabulary | none (code review) |
| Storage | `data.storage.manager` | bind-parameter ceiling, columns/row, rows/statement (derived) | none |
| Queue/redis | `core.redis_client`, `core.task_queue`, `rq_worker_wrapper`, `core.reconciler_lease` | host/port/db/password, socket bounds, zero-retry pin, queue name, delivery grace, worker retry/backoff, lease TTL, reconciler op timeout | ENV for redis only |
| Logging | `config.LoggingSettings`, `db.starter` | level, json, file, retention days | ENV |
| Presentation | `config.ChartsSettings` | colours, YoY styles, layout template/margin | ENV (design tokens) |
| Secrets | `SECRET_FIELD_REGISTRY` (`config.py:457-461`) | db password/admin creds, JWT secret, redis password | ENV or `*_FILE` |

The registry is a genuine strength: `SECRET_FIELD_REGISTRY` derives the `*_FILE` allow-list and the all-field set from the model, and raises if the registry names a field that no longer exists (`config.py:464-567`). That is the "one definition, derived projections" property the standard asks for, already implemented for secrets. [observation]

### 7.2 Duplicate and conflicting authorities found

| Concept | Authorities | Conflict |
| --- | --- | --- |
| member count | setting, `BatchCreateRequest`, `BatchAdmission`, worker check, ORM CHECK, frontend mirror | 5×64 + 1×63; see §4 |
| member compressed size | `MANAGED_BATCH__MAX_MEMBER_COMPRESSED_BYTES` and `UPLOAD__MAX_FILE_SIZE_MB` | effective = `min()` at `services/ingestion_batch_service.py:433-436`; raising the managed value alone is inert (F9) |
| input kinds | `upload.allowed_extensions` (filename suffix), `MimeTypeEnum` (content), `BatchInput.supported_input` (declared kind + filename), `FileExtensionEnum` | four vocabularies; `allowed_extensions` is ENV-overridable but is not validated to be a subset of `FileExtensionEnum` |
| pagination bound | 12 route literals | identical values, no owner (F14) |
| timing | `job_timeout_seconds`, `admission_timeout_seconds`, `execution_lease_seconds`, `heartbeat_seconds`, `lifetime_seconds`, `memberUploadMs`, `budgetMs`, `pollBudgetMs`, `OBSERVATION_SETTLEMENT_ALLOWANCE_SECONDS`, RQ default 180, RQ `+60` kill | ten numbers, four owners, one comment linking them |
| pool policy | `database.pool.*` (configurable) and `STARTER_POOL_*` (constants) | deliberate separation, but neither is validated against the other |
| defaults | `config.py` `Field` defaults and `src/mkobi/settings/app.yaml` | YAML outranks code; editing a default silently does nothing (F12) |
| documentation | `src/mkobi/settings/README.md` | contradicts code (F13) |

### 7.3 The two unrelated 64s (guard-rail for sibling audits)
`ingestion.batch.max_members = 64` (`config.py:610`) and `api.query.chart_ids.max = 64` (`models/dashboard_query.py:48`) are different concepts that happen to share a literal, as do `api.filters.max_key_length = 64` (`models/data.py:507`) and the ORM `ordinal BETWEEN 0 AND 63`. A `grep 64` sweep cannot distinguish them; concept ids can. 212 must not mirror `MAX_BATCH_MEMBERS` from the query bound or vice versa. [observation]

### 7.4 Settings loading path and precedence

[observation]

1. **One source order, declared once:** environment → `*_FILE` secret files → `.env` → `src/mkobi/settings/app.yaml` → code defaults (`config.Settings.settings_customise_sources`, `src/mkobi/config.py:1059-1100`). `init_settings` (constructor kwargs) is deliberately **last**, so `Settings(**data)` cannot override an environment value (`config.py:1077-1084`).
2. **Secret-file intake is allow-listed and derived:** `SecretsFileSource.__call__` (`config.py:198-253`) only honours `*_FILE` names whose base is a secret-bearing field, derived from `SECRET_FIELD_REGISTRY` (`config.py:457-461`, `464-507`). A `*_FILE` naming a non-secret field logs a warning and is ignored; one naming no field is debug-only. This is the right shape: the allow-list cannot drift from the model.
3. **Startup:** `create_app`'s module scope calls `get_config()` (`app.py:52`) *before* the lifespan; `Settings.__init__` logs a redacted summary, creates the upload temp directory and logs security warnings (`config.py:1102-1123`). The worker entry point resolves its own `Settings` in its own process (`rq_worker_wrapper.py` → `get_config()`), so api and worker are two independent resolutions of the same environment — which is why F18 and the cross-service check in §8.3 matter.
4. **No hot reload:** `get_config()` caches a process-global singleton (`config.py:1278-1294`); every consumer imports the resolved object. A change requires a process restart (or service recreation for the bundle path). The inventory's `restart_requirement` column records this per concept.

---

## 8. Fail-fast coverage: local validation vs real cross-service agreement

### 8.1 What is validated today
[observation]

- `ManagedBatchSettings.coherent_limits` (`config.py:635-652`) checks: `heartbeat < lease < lifetime`; `lock ≤ statement`; `max(statement, heartbeat) + margin < lease`; `admission ≤ lifetime`; `chunk_rows ≤ max_aggregate_rows`; `member ≤ total` for compressed and expanded. Every field is positive (`max_members` `ge=1`, the rest `gt=0`).
- `DatabaseSettings`: `pool_size` refuses 0 with a precise rationale (`:365-389`), `max_overflow` `0..500`, `pool_timeout` `1..300`, `pool_recycle` `-1..86400`.
- `RedisSettings`: both socket bounds `0 < x ≤ 60`.
- `Settings`: admin credential strength, debug-in-production refusal, CORS placeholder refusal, CORS scheme filtering, `temp_password_ttl ≥ 60`, weak/placeholder secrets in production, `DATABASE_URL` requires a password in production.
- `JwtSettings`: secret ≥ 32 chars and not a known weak value.
- `LoaderConfig`: `1 .. CsvLoaderLimit.MAX_FILE_BYTES`; `ManagedBatchSettings.max_member_expanded_bytes` carries the same ceiling, so the two cannot drift (`tests/test_config.py:2699-2786`).

### 8.2 What is not validated (each is a fail-fast gap)
[observation]

| Field | Gap | Failure mode if set badly |
| --- | --- | --- |
| `database.lock_timeout_ms` | no `ge`/`le`, no cross-check | `0` disables PostgreSQL `lock_timeout`; a huge value outlives the stale-processing backstop the comment cites |
| `config.processing.stale_timeout_minutes` | no bounds, no relation to lock timeout or to the legacy job timeout | recovery reclaims a job that is still running, or waits for hours |
| `upload.max_file_size_mb` | no `ge`/`le` | negative → every upload refused with 413; huge → OOM before the loader ceiling |
| `upload.lazy_threshold_mb` | none | negative disables the lazy path |
| `jwt.access_token_expire_minutes` / `refresh_*` | no `gt` | `0` mints already-expired tokens; refresh `<` access is silently accepted |
| `jwt.algorithm` | free string | a non-HMAC algorithm with an HMAC secret fails at request time, not startup |
| `ingestion.job_timeout_seconds` | `gt=0` only, missing from the coherence validator | can exceed `lifetime_seconds`; the worker then runs past expiry and the failure settlement is refused by the liveness predicate (`db/repositories/ingestion_batch_repo.py:515-520`, `:563`), leaving the batch to be marked `EXPIRED` by the reconciler instead of `FAILED` with its real cause |
| `data.response.max_rows_*` | `ge=0` only | `0` silently serves empty charts; a huge total defeats the 1 GiB derivation in the class docstring |
| `logging.retention_days` | none (starter ignores `<=0`) | retention silently disabled |
| `config.files.stale_threshold_hours` | none (negative is a no-op) | sweep silently disabled |
| `charts.*` | none | presentation only; acceptable |

### 8.3 Cross-service agreement: what is proven and what is not
[observation] The strongest existing evidence is `tests/test_managed_import_env.py`: it renders the **real** Compose files and compares the nine capacity keys to `Settings`. That genuinely proves *rendered env → validated settings* for defaults, a custom envelope and the B07 envelope. It cannot prove what a running container has. What does **not** exist:

- no check that the API process and the worker process resolved the same member/compressed/lease/timeout values (they read the same Compose block, but nothing asserts it at runtime);
- no check that the DB CHECK ceiling, the DTO ceiling and the setting agree (they agree today only because all three are 64);
- no check that the client's fixed 110 s is coherent with the server's admission timeout (there is no shared artifact to check);
- no hosted CI: the gate is `Makefile.ps1` (already established in the batch triage; 213 owns it).

[proposal] Add **one** integration test that constructs two `Settings` instances from overridden environments and asserts the cross-service relationships that matter: `api.managed_batch == worker.managed_batch` for the persisted-policy fields, `admission_timeout < lifetime`, `max(statement, heartbeat) + margin < lease < lifetime`, `job_timeout < lifetime`, and `max_members` within any surviving DB ceiling that the ORM metadata declares (read `IngestionBatch.__table__.constraints`, do not copy the literal). Everything else stays a local validator. Do not claim cross-service agreement from source text.

---

## 9. Generation opportunities (no second registry, no configuration service)

### 9.1 Already derivable from current metadata
[observation]
- **Every field name, type, default and `ge/le/gt/lt` bound** is available from `Settings.model_fields` (nested models included) — the inventory's type/default/range columns can be generated for ~120 of the 166 concepts.
- **Every env key** is derivable from the same walk `_all_field_env_names` already performs (`config.py:510-567`), including aliases (`ENV`, `ADMIN_USERNAME`, `UPLOAD__MAX_FILE_SIZE_MB`, `FRONTEND__DIST_DIR`).
- **Secret detection** is already a registry (`SECRET_FIELD_REGISTRY`), so `classification=secret` and redaction are generatable.
- **API bounds** are derivable from `model_json_schema()` (`maxItems`, `maxLength`, `minimum`, `maximum`, enum members) — I verified `BatchCreateRequest.members` yields `maxItems: 64`.
- **Cross-field relations** are exactly the conditions inside `coherent_limits`; they can be emitted as documentation text from the validator's own messages if each check names its concepts.
- **Derived values** (`upload.max_file_size_bytes`, `storage.rows_per_statement`, `auth.revocation.marker_ttl_seconds`, `ingestion.status.observation_window_seconds`, `queue.worker.liveness_ttl_seconds`) are already computed in code with a formula; the inventory records the formula.

### 9.2 The small annotations that are missing
[proposal] Rather than a registry, add per-field metadata at the owner and read it back:
- a `classification` marker (the seven standard values) and a `description` on each `Field` that lacks a rationale comment;
- a `concept_id` marker only where a concept spans layers (member count, compressed size, admission window, lease/timeout family) so projections can be cross-checked;
- on each module-level constant that is a real bound, a one-line rationale (many already have one — `loader.py:25-28`, `task_queue.py:44-62`, `ingestion_batch.py:108-126` are exemplary);
- a relation declaration for the timeout/lease family so the validator and the documentation come from the same list.

### 9.3 Drift checks that need no live-value registry
[proposal]
1. **Inventory regeneration diff**: generate the CSV from `Settings.model_fields` + `model_json_schema()` + a small table of non-settings constants; fail if the committed CSV differs. The CSV is the artifact, not a runtime registry.
2. **Env parity**: for every ENV-capable field, require the Compose key to exist and to carry a default equal to the Field default (the existing `test_managed_import_env.py` pattern, generalised) — with an explicit allow-list for deliberately different deployment defaults.
3. **Contract parity**: for every DTO field that also exists as a deployment concept, assert the static schema bound is not narrower than the policy's declared maximum (this is the check that would have caught F1 before it shipped).
4. **Documentation drift**: assert `src/mkobi/settings/README.md` examples equal the resolved defaults (catches F13 mechanically).
5. **Hardcoding guards, scoped**: forbid a numeric literal equal to a policy default in a module that consumes that policy, with a justified exception list (fixtures, frozen snapshots, migrations). Do not ban literals globally.

---

## 10. Backend OpenAPI ↔ frontend consumers, and a minimal generated contract

### 10.1 Shapes and vocabularies the client already depends on
[observation] `BatchStatus`, `BatchMemberStatus`, `BatchFailure`, `BatchCounts`, `BlankNumericCellDiagnostics`, `BatchLoadRequest`, `BatchCreateRequest`/`BatchInput`, `IngestionBatchStatus`, `IngestionMemberStatus`, `IngestionCleanupStatus`, `ErrorCode`, plus the managed-query contracts (`DashboardPackageQueryRequest`, `TypedValue`, `DashboardQueryValueReason`, `DashboardQueryRowStatus`). The frontend consumes them by hand today; the batch triage established there is no OpenAPI generation script.

Two contract facts matter for a generator:
- `BatchStatus` exposes **no** admission deadline or expiry — so any generated type cannot carry one (F5).
- `BatchCreateRequest.members` exposes `maxItems: 64` — a generated TypeScript type or a generated validator would **bake the deployment policy in** (F17).

### 10.2 Recommendation (minimal, no new client)
[proposal]
1. Publish the ingestion capability read from §5.4 and generate its type too, so policy has a runtime channel and shapes have a static one.
2. Generate **only** the ingestion/query contract types from `openapi.json` into one checked-in file, via a small script; keep the existing HTTP transport.
3. In the generator, emit *types* and *enum vocabularies*; **do not** emit `maxItems`/`maximum` as assertions for fields that are policy projections (member count, byte limits). Shape ceilings that are genuinely structural (filename ≤ 255, ordinal ≥ 0, progress 0..100) may stay.
4. CI drift check: regenerate and fail on diff; fail if a policy-projected field gains a numeric maximum in the schema.
5. Targeted hardcoding guard: fail if the frontend re-declares a value for a concept id that the capability read now supplies (212 owns the frontend side of this rule).
6. Runtime capability failure must be a visible read-recovery state, not an invented unlimited fallback — restate, do not redesign (212 owns the state machine).

Compatibility risk: an old browser bundle stays more restrictive than the server during transition; the plan already accepts that, and it must not be described as "the UI supports 500" until 212 ships the capability-driven path.

---

## 11. Findings (full field set)

Ordering is by severity of the broken configuration promise.

---

### F1 — `max_members` cannot express 500; even 65 is refused at the setting

- **Concept / units:** `ingestion.batch.max_members`, integer member count.
- **Location:** `src/mkobi/config.py:610`.
- **Default:** 64. **Effective runtime value:** 64 (probed). `MANAGED_BATCH__MAX_MEMBERS=500` → refused; `=35` → accepted (probed).
- **Authority:** `ManagedBatchSettings` is the intended sole authority; the `le=64` clause makes it a cap rather than a policy.
- **Consumers:** `services/ingestion_batch_service.py:339`, `db/repositories/ingestion_batch_repo.py:66`, `data/processing/package_batch.py:721`, plus the DTO/ORM copies (§4.1).
- **Duplication/conflict:** four structural copies + one browser mirror.
- **Scope:** batch (global per deployment).
- **Visibility/sensitivity:** public in effect (refusal is user-visible); not sensitive.
- **Env / Compose path:** `MANAGED_BATCH__MAX_MEMBERS` → `docker/docker-compose.yml:196` (api) and `:310` (worker) → `docker/.env.production:61` (commented default).
- **Min/max provenance:** `ge=1` is a domain rule (a batch with zero members is not a batch); `le=64` has **no recorded rationale** and collides with the DTO/DB literals — it is the defect.
- **Existing tests:** `tests/test_config.py:2696` asserts `max_members == 64`; `:2656-2661` rejects non-positive/unbounded; there is **no** test for a value above 64 (it would fail).
- **Smallest recommendation:** [proposal] replace `le=64` with a validated finite upper bound that reflects real capacity, and remove the count maximum from the DTOs entirely so the count stays a runtime policy (§4.4 step 2); the DB side is 213's D1.
- **Compatibility risk:** low for reads (no schema change needed for the setting); high for the DB migration (213).
- **Acceptance check:** probe `ManagedBatchSettings(max_members=500)` succeeds; `Settings(MANAGED_BATCH__MAX_MEMBERS=500)` succeeds; the OpenAPI for `BatchCreateRequest.members` carries **no** numeric maximum (so no generated client can pin the policy), while the service still refuses 501 under a 500 setting.

---

### F2 — The member-count policy is duplicated as four independent invariants

- **Concept / units:** same as F1; also `ingestion.batch.request.max_members`, `ingestion.admission.max_members`, `ingestion.member.ordinal_domain`.
- **Locations:** `models/ingestion_batch.py:459`, `:65`, `db/models/ingestion_batch.py:88`, `:153`.
- **Default:** 64 / 64 / 1..64 / 0..63.
- **Effective value:** measured — 65 members are refused by the DTO even if the setting is bypassed by mutation; 500 `BatchStatus` members validate (status is not a cap).
- **Authority:** should be the setting; is in practice the intersection of five literals.
- **Consumers:** as F1; plus `alembic/versions/000000000002_add_ingestion_batches.py:76` and `:153` for existing installations (213).
- **Duplication/conflict:** yes — the core confirmed problem of plan 79, still present at `0182982`.
- **Scope:** request + batch + database.
- **Visibility/sensitivity:** public refusal (`maxItems` in OpenAPI).
- **Env / Compose:** as F1.
- **Provenance:** each literal is a deployment policy copied into a structural constraint; `ordinal 0..63` is derived from the count cap.
- **Existing tests:** `tests/dashboard_packages/test_batch_api.py:104-131` lowers the setting and asserts a problem+json refusal with no durable row; `tests/dashboard_packages/test_batch_preparation.py:276-311` exercises every budget; none can express >64.
- **Recommendation:** [proposal] one authority (the setting); the DTOs carry no count maximum (policy is not schema), the service guard enforces the resolved setting, and the DB keeps positivity/contiguity/uniqueness only (213's D1). See §4.4 step 2.
- **Compatibility risk:** existing rows are all ≤64, so relaxing is forward-compatible; downgrade must refuse retained >64 data (213).
- **Acceptance check:** a single test that reads `IngestionBatch.__table__.constraints`, the DTO schema and the setting and asserts (a) the ORM keeps only positivity/uniqueness, (b) the DTO exposes no numeric maximum, and (c) the service refuses one above the resolved setting.

---

### F3 — Worker admission reconstruction would crash an accepted >64 inventory without settling an error

- **Concept:** `ingestion.admission.max_members` as a *reader* of persisted state.
- **Location:** `workers/ingestion_batch_worker.py:352`.
- **Default:** max_length 64.
- **Effective value:** not measurable today (no such batch can exist), but the construction is unconditional.
- **Authority:** the DTO, not the setting — which is the defect.
- **Consumers:** none below it; the failure escapes before preparation.
- **Duplication/conflict:** yes (fifth copy).
- **Scope:** batch.
- **Visibility:** user sees `FAILED` with no detail.
- **Env/Compose:** indirect (via F1/F2).
- **Provenance:** the model's `Field(max_length=64)`.
- **Existing tests:** `tests/dashboard_packages/test_batch_repository.py` reconstructs admissions at ≤64; no test covers an over-cap row.
- **Recommendation:** [proposal] validate integrity and the persisted policy, not today's environment; on failure, write a typed `BatchFailure` before returning (§4.4 step 4).
- **Compatibility risk:** none while counts ≤64.
- **Acceptance check:** insert a 65-member batch directly (test-only fixture) and run `run_ingestion_batch`; it must either prepare or fail with a typed detail, never hang in `preparing`.

---

### F4 — Lowering `max_members` after acceptance fails an already-accepted batch

- **Concept:** `ingestion.batch.max_members` vs persisted inventory.
- **Location:** `data/processing/package_batch.py:721`.
- **Default:** 64. **Effective value:** live setting at preparation time.
- **Authority:** the live setting overrides the admission decision — wrong direction.
- **Consumers:** `run_ingestion_batch` → `prepare_batch`.
- **Duplication/conflict:** it is the same concept applied twice with different lifetimes.
- **Scope:** batch.
- **Visibility:** user sees `FILE_TOO_LARGE` "Managed member count exceeded" for a batch that was accepted minutes earlier.
- **Env/Compose:** `MANAGED_BATCH__MAX_MEMBERS`.
- **Provenance:** the guard is a defensive check that compares against the live setting, although the accepted count is already persisted as `expected_members` (`db/repositories/ingestion_batch_repo.py:74`) and already compared by `_ready()` (`:124-137`) — the guard simply does not use it.
- **Existing tests:** none for a policy change between admission and preparation.
- **Recommendation:** [proposal] make preparation compare `len(admission.members)` to the persisted `expected_members` (already written at `db/repositories/ingestion_batch_repo.py:74` and already used by `_ready()`), so the live setting governs only new admissions. This is the smallest change and needs no DDL. A new persisted frozen-count column is a demoted alternative: it would need a migration 213 does not schedule and would change 213's rollout order.
- **Compatibility risk:** low; the comparison reuses a column that already exists.
- **Acceptance check:** accept 5 members with `max_members=5`, restart with `max_members=2`, run preparation → completes; a *new* 5-member request is refused. Then set the persisted `expected_members` and the member rows out of agreement in a test fixture → preparation refuses, proving the comparison is live.

---

### F5 — The admission window is not advertised; the browser hard-codes 110 s against a server default of 120 s

- **Concept:** `ingestion.admission.timeout_seconds` (server, persisted) and the client's `ADMISSION_LIMITS.budgetMs` (212).
- **Locations:** `config.py:621`; `db/repositories/ingestion_batch_repo.py:78-79`; `services/ingestion_batch_service.py:386`; client `frontend/src/features/upload/model/useManagedBatchController.ts:226`, `:1545`.
- **Default:** 120 s server, 110 s client. **Measured effective:** 120 and 110 respectively (probe + source).
- **Authority:** server is authoritative for an existing batch; the client is authoritative for persistence of effort, and cannot learn the server value.
- **Consumers:** `upload_member`, `finalize` (`accept_admission`), the client controller.
- **Duplication/conflict:** two authorities, no channel.
- **Scope:** request/batch/dashboard.
- **Visibility:** public timing behaviour; not sensitive.
- **Env/Compose:** `MANAGED_BATCH__ADMISSION_TIMEOUT_SECONDS` is **not present in `docker/` at all** (verified by grep across `docker/`), and Compose declares every forwarded key explicitly with no `env_file:` — so this setting cannot reach a container in the shipped topology (see F18). [observation]
- **Provenance:** `gt=0` plus `admission ≤ lifetime`; the 110 is a comment-documented "shared timing contract" with no artifact behind it.
- **Existing tests:** `tests/dashboard_packages/test_batch_api.py:459-500` pins the observation window, not the admission window; no parity test exists.
- **Recommendation:** [proposal] advertise the admission window in a capability read and in `BatchStatus`; let 212 derive the local budget.
- **Compatibility risk:** old bundles keep 110 s; acceptable.
- **Acceptance check:** server reports its window; with 600 configured, a client that uses the value does not abandon before the server deadline.

---

### F6 — Policy lifetime is mixed: deadlines persisted, execution/timing live

- **Concept:** `ingestion.job.timeout_seconds`, `ingestion.execution.lease_seconds`, `ingestion.execution.heartbeat_seconds`, `ingestion.status.observation_window_seconds` vs `ingestion.admission.timeout_seconds`/`lifetime_seconds`.
- **Locations:** persisted at `db/repositories/ingestion_batch_repo.py:78-80`; live reads at `workers/ingestion_batch_worker.py:374`, `:453`, `:136`; recomputed at `services/ingestion_batch_service.py:326-329`.
- **Default:** 900 / 120 / 20; advertised 1200; admission 120; lifetime 86400.
- **Measured effective:** defaults as above.
- **Authority:** the live process environment, for values that were never stored.
- **Consumers:** worker, reconciler, status.
- **Duplication/conflict:** one concept (how long may this batch run) with two lifetimes.
- **Scope:** batch.
- **Visibility:** the advertised window is public.
- **Env/Compose:** `MANAGED_BATCH__JOB_TIMEOUT_SECONDS` (`docker-compose.yml:204`, `:318`; B07 pins 2400 at `docker-compose.b07.override.yml:41`, `:72`).
- **Provenance:** `gt=0`; relations partial (§F7).
- **Existing tests:** `test_batch_publication.py` and `test_batch_recovery.py` cover renewals and deadlines; none covers a settings change across a restart.
- **Recommendation:** [proposal] persist the execution deadline and the advertised window at acceptance (freeze list §5.3).
- **Compatibility risk:** additive columns; old rows fall back to a computed value.
- **Acceptance check:** accept a batch, change the timeout, restart, finish it → the deadline and advertised window equal the acceptance-time values.

---

### F7 — `job_timeout_seconds` is unbounded and missing from the coherence validator

- **Concept:** `ingestion.job.timeout_seconds`.
- **Location:** `config.py:620`; validator `config.py:635-652`.
- **Default:** 900. **Range:** `>0` only.
- **Authority:** `ManagedBatchSettings`.
- **Consumers:** worker deadline, RQ delivery timeout (`+60`), observation window, reconciler delivery.
- **Duplication/conflict:** with `lifetime_seconds` and `execution_lease_seconds`, unvalidated.
- **Scope:** batch.
- **Env/Compose:** as F6.
- **Provenance:** `Field(default=900, gt=0)`.
- **Existing tests:** `test_config.py:2656` includes it in the positive-only list; no test for `job_timeout > lifetime`.
- **Recommendation:** [proposal] add `job_timeout < lifetime` and `job_timeout > 0` with an explicit relation, plus a documented ceiling justified by capacity.
- **Compatibility risk:** B07's 2400 must remain valid; any ceiling must exceed it.
- **Acceptance check:** `ManagedBatchSettings(job_timeout_seconds=100_000, lifetime_seconds=86_400)` is refused; 2400 is accepted.

---

### F8 — No application-level body bound before DTO materialization

- **Concept:** request-body protection for `POST /ingestion-batches` (and JSON routes generally).
- **Location:** `src/mkobi/app.py:300-317` (no bound); `api/routes/ingestion_batches.py:23-30`; the only early guard is `api/routes/client_errors.py:30-50`.
- **Default:** none in the app; edge `512m`.
- **Effective value:** `512 MiB` at the edge (`docker-compose.yml:413`), unbounded inside the app. [unmeasured for a live deployment]
- **Authority:** deployment (213) for the edge; nobody for the app.
- **Consumers:** FastAPI/Starlette body reader.
- **Duplication/conflict:** transport bound ≠ semantic bound; a 20 KB request can legally be 512 MB.
- **Scope:** request.
- **Visibility:** transport.
- **Env/Compose:** `NGINX_CLIENT_MAX_BODY_SIZE`.
- **Provenance:** nginx default chosen for uploads, inherited by JSON routes.
- **Existing tests:** `tests/test_client_errors.py:144` pins the one early guard; nothing pins a create-batch bound.
- **Recommendation:** [proposal] add a derived early Content-Length dependency for create-batch (§6); keep the edge bound.
- **Compatibility risk:** must be derived from the policy, or it re-creates F1 at the transport layer.
- **Acceptance check:** §6.

---

### F9 — The managed per-member compressed limit is silently capped by a legacy upload setting

- **Concept:** `ingestion.member.max_compressed_bytes` (and `upload.max_file_size_bytes`).
- **Location:** `services/ingestion_batch_service.py:431-443`; `config.py:1259`.
- **Default:** managed 100 MiB (`104857600`), legacy 100 MiB; effective `min()` = 100 MiB.
- **Effective value:** `min(UPLOAD__MAX_FILE_SIZE_MB, MANAGED_BATCH__MAX_MEMBER_COMPRESSED_BYTES)`; raising only the managed key changes nothing.
- **Authority:** two settings for one ceiling.
- **Consumers:** streaming admission and `validate_file` in `upload_member`.
- **Duplication/conflict:** yes; the min() is honest but undocumented as a policy relationship, and the legacy key is not in the managed concept's dependency list anywhere in code.
- **Scope:** request/batch.
- **Visibility:** refusal is public ("Managed batch compressed input limit exceeded").
- **Env/Compose:** both keys exist in `docker-compose.yml:191` and `:197`.
- **Provenance:** managed `gt=0` and `member ≤ total`; legacy key has no bound at all.
- **Existing tests:** `tests/dashboard_packages/test_batch_api.py:344` sets `max_member_compressed_bytes=5` (below the legacy cap, so the interaction is invisible); `tests/test_managed_import_env.py` keeps member ≤ 16 MiB.
- **Recommendation:** [proposal] either derive one from the other explicitly (managed effective = `min` declared in the model) or remove the legacy ceiling from the managed path (the managed path has its own total bound).
- **Compatibility risk:** B07 uses 16 MiB compressed, below both — safe.
- **Acceptance check:** set managed to 256 MiB and legacy to 100 MiB; a 150 MiB member is refused with a message naming the *legacy* concept (or accepted if the legacy cap is removed) — today it is refused with the managed message, which misattributes the limit.

---

### F10 — `database.lock_timeout_ms` has no validation and its relationship is a comment

- **Concept:** `database.lock_timeout_ms`.
- **Location:** `config.py:276` (bare default), rationale `config.py:271-275`; consumers `db/advisory_lock.py:123`, `db/migration_lock.py:84`, `db/test_database_lock.py:117`.
- **Default:** 180000 ms.
- **Effective:** 180000 (code default; not separately probed).
- **Authority:** `DatabaseSettings`.
- **Duplication/conflict:** the comment asserts "below the 30-minute stale_processing_timeout backstop"; no validator enforces it.
- **Scope:** global.
- **Visibility:** internal.
- **Env/Compose:** `DATABASE__LOCK_TIMEOUT_MS`.
- **Provenance:** none — no `ge`/`le`, no cross-field model validator.
- **Existing tests:** `tests/test_advisory_lock.py`, `tests/test_migration_lock.py` exercise behaviour at the default; none pins the range.
- **Recommendation:** [proposal] `ge=1` (or a documented minimum), `le` tied to the stale backstop, and a `Settings`-level validator comparing the two.
- **Compatibility risk:** default unaffected.
- **Acceptance check:** `DATABASE__LOCK_TIMEOUT_MS=0` is refused at startup with a message naming the concept; a value above the stale backstop is refused.

---

### F11 — Two unrelated timing authorities for the legacy upload path

- **Concept:** `queue.rq.default_job_timeout_seconds` (inherited, unowned) vs `config.processing.stale_timeout_minutes`.
- **Locations:** `services/file_processing.py:335` (enqueue without `job_timeout`); `rq/queue.py:103` in the venv (`DEFAULT_TIMEOUT = 180`); `config.py:809` (30 min); `app.py:162-163`.
- **Default:** 180 s broker kill; 1800 s before the sweep considers a row stale.
- **Effective value:** 180 (measured from the installed library; the project passes none).
- **Authority:** the lockfile for the kill; settings for the reclaim.
- **Consumers:** `process_csv_background_sync`, the reconciler loop.
- **Duplication/conflict:** the managed path deliberately derives `job_timeout + 60`; the legacy path derives nothing.
- **Scope:** upload (legacy).
- **Visibility:** internal; user sees a stuck "processing" row for up to 30 minutes.
- **Env/Compose:** none for the 180; `STALE_PROCESSING_TIMEOUT_MINUTES` exists.
- **Provenance:** library default, not a project decision.
- **Existing tests:** `tests/test_task_queue.py` covers the managed path; `tests/test_data_worker.py` covers reconciliation. No test asserts a legacy job timeout.
- **Recommendation:** [proposal] declare the legacy timeout at the submission seam (a named constant or a setting) and validate it against the stale threshold; document that the two paths differ on purpose or unify them.
- **Compatibility risk:** raising the legacy timeout changes the shutdown/restart behaviour of in-flight uploads.
- **Acceptance check:** enqueue a legacy job and assert `job.timeout` equals the declared value and is below `stale_timeout_minutes * 60`.

---

### F12 — `app.yaml` is a second, higher-precedence copy of code defaults

- **Concept:** many (`upload.max_file_size_mb`, `upload.allowed_extensions`, `upload.lazy_threshold_mb`, `auth.jwt.*`, `logging.*`, `charts.*`, `database.host/port/name`).
- **Location:** `src/mkobi/settings/app.yaml:11-90`; precedence `config.py:1094-1100` (env → secrets file → `.env` → YAML → init).
- **Default:** currently equal to the code defaults (checked value by value; no divergence today).
- **Authority:** in practice YAML for every key it contains, because it outranks the `Field` default.
- **Consumers:** all settings consumers.
- **Duplication/conflict:** yes — editing `config.py` for a listed key is a no-op.
- **Scope:** global.
- **Visibility:** internal.
- **Env/Compose:** the YAML is inside the image (`src/mkobi/settings/app.yaml`).
- **Provenance:** `app.yaml` duplicates the Field defaults; `config.py:1070-1085` documents the order.
- **Existing tests:** `tests/test_config.py::TestSettingsFromYaml` and `TestSettingsPriority` cover precedence; none asserts YAML values equal Field defaults.
- **Recommendation:** [proposal] either delete the duplicated keys from YAML and keep only genuinely deployment-shaped values, or add a test asserting equality for every key present in both. The former is smaller and removes the second authority.
- **Compatibility risk:** removing a YAML key falls back to the Field default, which is currently identical.
- **Acceptance check:** change a `Field` default in a test and observe the resolved value change; today it would not for any key present in YAML.

---

### F13 — `src/mkobi/settings/README.md` contradicts the code

- **Concept:** documentation of `auth.access_token.ttl_minutes`, `database.user`, `auth.jwt.algorithm`, and a non-existent `API_BASE_URL`.
- **Location:** `src/mkobi/settings/README.md:23` (`DATABASE__USER=postgres`), `:32` (`JWT__ACCESS_TOKEN_EXPIRE_MINUTES=30`), `:49` (`API_BASE_URL`), plus omissions (no managed-batch keys).
- **Default in code:** `mkobi_app`, 15 minutes, no such field.
- **Effective:** code wins; the document is wrong.
- **Authority:** `config.py`.
- **Consumers:** operators.
- **Duplication/conflict:** yes, documentation drift inside `src/`.
- **Scope:** global.
- **Visibility:** internal (repository doc).
- **Env/Compose:** `API_BASE_URL` is silently ignored (`extra="ignore"`), which is the dangerous half: an operator can set it and see nothing.
- **Provenance:** stale hand-written examples.
- **Existing tests:** none.
- **Recommendation:** [proposal] generate the example block from `Settings.model_fields` (defaults + env names) and assert equality in CI.
- **Compatibility risk:** none.
- **Acceptance check:** the README's example values equal `Settings().model_dump()` projections; `API_BASE_URL` is either removed or becomes a real field.

---

### F14 — Twelve routes repeat the pagination bound with no owner

- **Concept:** `api.pagination.max_limit` / `api.pagination.default_limit`.
- **Locations:** `admin.py:63`, `:372`; `dashboards_access.py:153`; `dashboards_crud.py:68`, `:219`; `dashboards_filters.py:206`; `dashboards_graphs.py:160`; `filter_values.py:62`; `graphs.py:168`; `layouts.py:161`; `processing_logs.py:65`; `users.py:109`.
- **Default:** 100 / 1000.
- **Effective:** identical in all twelve (verified by grep).
- **Authority:** none — twelve literals.
- **Duplication/conflict:** yes; a change requires twelve edits.
- **Scope:** global API.
- **Visibility:** public (`maximum: 1000` in OpenAPI per route).
- **Env/Compose:** none; not a deployment policy today.
- **Provenance:** repeated literals; `tests/test_collection_route_bounds.py` enforces *that* every collection route has an upper bound, not that the values agree.
- **Existing tests:** `tests/test_collection_route_bounds.py`.
- **Recommendation:** [proposal] one named constant (or one derived dependency) in the route layer; decide explicitly whether the ceiling is a shape contract (stays) or a deployment policy (moves to Settings). Do not silently make it ENV.
- **Compatibility risk:** lowering it would break clients; keep 1000.
- **Acceptance check:** the OpenAPI `maximum` for every paginated route is the same value and changes in one place.

---

### F15 — Same literal, different concepts (audit guard-rail)

- **Concept:** `ingestion.batch.max_members` (64), `api.query.chart_ids.max` (64), `api.filters.max_key_length` (64), `ordinal 0..63`, `FILTER key count 20`, `MAX_BATCH_MEMBERS` (frontend).
- **Location:** see §7.3.
- **Recommendation:** [proposal] reference concept ids in review comments and CI allow-lists; never "replace all 64".
- **Acceptance check:** the hardcoding guard (if built) keys on concept ids, not on the substring.

---

### F16 — No runtime capability projection at all

- **Concept:** all client-relevant ingestion policy.
- **Location:** absent; `BatchStatus.observation_window_seconds` (`models/ingestion_batch.py:500`) is the only policy value ever returned.
- **Default:** n/a. **Effective:** n/a.
- **Authority:** none.
- **Consumers:** 212 (frontend) has to hard-code everything.
- **Recommendation:** [proposal] §5.4.
- **Acceptance check:** §5.4.

---

### F17 — Generated TypeScript from today's OpenAPI would freeze `maxItems: 64`

- **Concept:** contract generation + policy projection.
- **Location:** `models/ingestion_batch.py:459` → schema `maxItems: 64`.
- **Effect:** any generator that emits array maxima as types/validators bakes a deployment policy into the client.
- **Recommendation:** [proposal] generate types/vocabularies; exclude or annotate policy maxima (§10.2).
- **Acceptance check:** the generated file contains no numeric maximum for member count/byte limits, and the CI check fails if one appears.

---

### F18 — Most managed-batch settings have no Compose projection, so they are unreachable in the shipped topology

- **Concept:** `ingestion.admission.timeout_seconds`, `ingestion.execution.lease_seconds`, `ingestion.execution.heartbeat_seconds`, `ingestion.batch.lifetime_seconds`, `ingestion.execution.max_attempts`, `ingestion.db.statement_timeout_seconds`, `ingestion.db.lock_timeout_seconds`, `ingestion.execution.lease_safety_margin_seconds`, `ingestion.reconciliation.*` (3), `ingestion.cleanup.*` (2); also `data.*` (4), `auth.access_token.ttl_minutes`, `auth.refresh_token.ttl_minutes`, `database.pool.*` (4), `redis.socket_*` (2), `config.processing.stale_*` (2), `logging.retention_days`, `config.temp_password.ttl_seconds`.
- **Location:** `docker/docker-compose.yml:176-204` (api) and `:290-318` (worker) declare exactly nine managed keys plus `UPLOAD__MAX_FILE_SIZE_MB`, `LOGGING__LEVEL`, `LOGGING__JSON_LOGGING`, `RATE_LIMITER_FAIL_CLOSED`, `UPLOAD__TEMP_DIR`. `git grep` over `docker/` finds **no** `ADMISSION_TIMEOUT`, `EXECUTION_LEASE`, `HEARTBEAT`, `LIFETIME`, `MAX_ATTEMPTS`, `DB_STATEMENT`, `DATA__`, `JWT__ACCESS_TOKEN`, `STALE_`, `LOGS_RETENTION`, `TEMP_PASSWORD`, `DATABASE__POOL`, `REDIS__SOCKET`. There is no `env_file:` key in the Compose files and no `.env` copied or mounted into the image (`docker/Dockerfile` copies `src/`, `alembic/`, `alembic.ini`, the bundle; the app filesystem is read-only with only `app_data` writable).
- **Default:** code defaults. **Effective value:** the code default, always, unless someone edits `docker-compose.yml`.
- **Authority:** the setting *claims* ENV support (`Field`, no alias trick); the deployment never forwards it. The operator-facing `.env.production:36-51` also lists keys (`LOGGING__LEVEL`, `RATE_LIMITER_FAIL_CLOSED`) that *are* forwarded and others that are only interpolation inputs.
- **Consumers:** api and worker processes.
- **Duplication/conflict:** yes — the standard's "supported deployment-varying controls must accept ENV" is satisfied in pydantic and violated in deployment.
- **Scope:** global/deployment.
- **Visibility:** internal.
- **Env/Compose:** as above; 213 owns the projection and precedence.
- **Provenance:** Compose decoupled from `Settings.model_fields`; the nine projected keys are exactly the set some earlier task needed, not a derived set.
- **Existing tests:** `tests/test_managed_import_env.py` proves the nine projected keys render correctly; it also asserts `test_capacity_stays_out_of_unrelated_services`. **No test compares the full ENV-capable field set to the Compose key set**, which is why the gap is invisible.
- **Recommendation:** [proposal] generate the Compose key list from the same settings metadata (or assert set equality in a test with a documented allow-list for keys that must not be forwarded, e.g. secrets handled via `*_FILE`). This is a small, mechanical CI check; 213 decides the Compose text.
- **Compatibility risk:** adding forwarded keys changes the rendered Compose file (213's frozen-fixture tests may pin hashes — `test_managed_import_env.py:46-47` pins the overlay and manifest SHA-256, not the base file).
- **Acceptance check:** a test that enumerates `Settings.model_fields` recursively, subtracts secrets, and asserts every remaining field's env name appears in both service blocks or in an explicit "not forwarded" register.

---

## 12. Cross-links, limits of this audit, and out-of-scope observations

**Cross-links (do not re-derive):**
- **213** owns: the migration that holds `BETWEEN 1 AND 64` / `ordinal BETWEEN 0 AND 63` (I only cite `alembic/versions/000000000002_add_ingestion_batches.py:76`, `:153`), the Compose/env projection and defaults (`docker-compose.yml:196-204`, `:310-318`; `.env.production:61-69`, `:87-95`; B07 overlay `:25`, `:61`), the nginx edge bound (`512m`), the `Makefile.ps1` gate, and downgrade refusal.
- **212** owns: `MAX_BATCH_MEMBERS` (`managedBatchState.ts:40`), `ADMISSION_LIMITS.budgetMs` (`useManagedBatchController.ts:226`), the copy strings, and the capability consumer/read-recovery state.
- Concept ids this audit coins and siblings **must reuse verbatim**: `ingestion.batch.max_members`, `ingestion.member.max_compressed_bytes`, `ingestion.batch.max_total_compressed_bytes`, `ingestion.member.max_expanded_bytes`, `ingestion.batch.max_total_expanded_bytes`, `ingestion.batch.max_intermediate_bytes`, `ingestion.batch.max_aggregate_rows`, `ingestion.batch.chunk_rows`, `ingestion.job.timeout_seconds`, `ingestion.admission.timeout_seconds`, `ingestion.execution.lease_seconds`, `ingestion.execution.heartbeat_seconds`, `ingestion.batch.lifetime_seconds`, `ingestion.execution.max_attempts`, `ingestion.status.observation_window_seconds`, `ingestion.member.input_kinds`, `upload.max_file_size_mb`, `upload.allowed_extensions`, `data.response.max_rows_per_graph`, `data.response.max_rows_total`, `data.filters.max_dim_values`, `data.query.timeout_seconds`, `api.pagination.max_limit`, `api.error.vocabulary`, `api.query.request.max_bytes`, `queue.name`, `queue.managed.delivery_grace_seconds`, `queue.rq.default_job_timeout_seconds`.

**Relationship to 213 D1 (consolidator note):** 213's D1 and this report describe **two halves of one change**, not two proposals. The DTO/service half — remove the member-count maximum from `BatchCreateRequest` and `BatchAdmission`, enforce the resolved setting at `services/ingestion_batch_service.py:339` with the repository guard, and compare preparation against the persisted `expected_members` — belongs to **211** and is stated once in §4.4. The schema/migration half — drop `expected_members BETWEEN 1 AND 64` and `ordinal BETWEEN 0 AND 63`, keep positivity/contiguity/uniqueness, and refuse a downgrade with retained >64 data — belongs to **213**. No second audit needs to restate this report's DTO recommendation; D1 should cite §4.4 and change only the persistence side, and Codex's consolidation ruling plus user approval decides the final shape.

**Namespace reconciliation with 212 (read-only cross-check at delivery):** the sibling frontend audit's inventory was present in the same directory when I finished. Most shared ids already match (`ingestion.batch.max_members`, `ingestion.batch.max_total_compressed_bytes`, `ingestion.batch.max_aggregate_rows`, `ingestion.batch.max_intermediate_bytes`, `ingestion.diagnostics.*`, `api.query.option_page.limit`). Where they differ, **this inventory is the authority for anything defined in `src/` or `tests/`**, so Codex should re-key the frontend rows rather than keep two names for one backend concept:

| Backend concept (canonical, 211) | 212 currently uses |
| --- | --- |
| `ingestion.member.max_compressed_bytes` | `ingestion.batch.max_member_compressed_bytes` |
| `ingestion.admission.timeout_seconds` | `ingestion.admission.window_seconds` |
| `ingestion.status.observation_settlement_allowance_seconds` | `ingestion.observation.settlement_allowance_seconds` |
| `ingestion.status.observation_window_seconds` | no single frontend id (split across `ui.batch.observation.*`) |
| `api.query.chart_ids.max` | `api.contract.managed_query.max_chart_ids` |
| `api.query.request.max_bytes` | `api.contract.managed_query.max_request_bytes` |
| `api.query.selection.max_values` | `api.contract.managed_query.max_selection_values` |
| `api.query.value_max_length` | `api.contract.managed_query.max_value_length` |
| `api.query.option_controls.max` | `api.contract.managed_query.max_option_controls` |
| `api.catalog.page_limit` | `api.pagination.package_catalog.default_limit` |
| `auth.password.max_length_bytes` | `api.contract.password_max_bytes` |
| `ingestion.member.filename_max_length` | `api.contract.batch_input_filename_max_length` |

[observation] `ingestion.request.max_body_bytes` exists in 212's inventory but has **no backend authority** — it is the bound this audit reports as missing (F8), so it must not be presented as an existing server contract. The frontend-only `ui.*` ids are legitimately theirs and need no match here.

**Confidence levels:**
- **HIGH** for every `path:line` claim, the probe outputs, the ledger count, and the classification of each concept (the authority is the code I read).
- **MEDIUM** for the *consequence* of F3 (worker crash loop): the code path is read end to end, but it is not executable today, so the "FAILED without detail" outcome is traced, not run.
- **MEDIUM/LOW** for anything about live deployment values; I did not run containers. Statements about the edge bound and B07 literals are read from tracked files and belong to 213.

**Blocked premises:** none. Every premise in plan 79's table reproduced; the two precisions from the batch triage (controller limit is a mirror; `BatchInput.extension` has no dot) were re-confirmed directly.

**Concurrent-owner note (coverage caveat):** the prediction in the earlier draft has now happened. During the audit the dependency batch modified `Makefile.ps1` and added `.ai/tools/run_dependency_scan.py` and `tests/test_dependency_scan.py`; by delivery it had committed them, so HEAD is `b894c5c9` and `git ls-files src tests` is **343**. The only `src/`/`tests/` delta since `0182982` is that one new test file; no tracked source or existing test changed, so this report's facts are unaffected. The ledger deliberately remains the 342-row artifact of `0182982`; the missing row is a coverage bookkeeping item for the consolidator, not a configuration finding.

**Defects noticed outside scope (not fixed, reported only):**
1. `documentation` drift inside `src/` (F13) is technically in my scope and reported; the same drift exists in `docs/` — 213.
2. [observation] `IngestionBatchService.status` allows `members: ()` in `BatchStatus` (OpenAPI minItems absent) while `BatchAdmission` requires ≥1; a batch row whose members were deleted by an out-of-band operation would render an empty member list rather than an error. Low impact, no test.
3. [observation] `upload_member` writes the partial file with `path.open("xb")`; a retried upload of the same member after a crash that left `originals/<id>.csv.partial` on disk raises `FileExistsError`, which is not classified and would surface as a generic 500. No test; the namespace lock makes the window small.
4. [observation] `cleanup_stale_temp_files` globs `*.csv*` at one level under `upload.temp_dir` (`services/file_cleanup.py:158`); managed staging lives under `batches/<id>/...`, so it is not swept today — correct, but the safety depends on the one-level glob, and `lifetime_seconds == stale_file_threshold_hours == 24 h` means the two policies are numerically identical by accident, not by derivation.
5. [observation] `tests/test_mime_admission_contract.py` pins the *removal* of `allowed_mime_types` / `UPLOAD__ALLOWED_MIME_TYPES` from both the settings surface and `app.yaml`. This is a good precedent (a removed key cannot silently return) and a warning to sibling audits not to reintroduce it.

---

## Appendix A — probe transcripts (verbatim)

```
BatchCreateRequest 64: ACCEPTED members=64
BatchCreateRequest 65: REJECTED too_long: Tuple should have at most 64 items after validation, not 65
BatchCreateRequest 500: REJECTED too_long: Tuple should have at most 64 items after validation, not 500
BatchCreateRequest 501: REJECTED too_long: Tuple should have at most 64 items after validation, not 501
ManagedBatchSettings(max_members=64): ACCEPTED
ManagedBatchSettings(max_members=65): REJECTED less_than_equal: Input should be less than or equal to 64
ManagedBatchSettings(max_members=500): REJECTED less_than_equal: Input should be less than or equal to 64
BatchAdmission members constraints: [MinLen(min_length=1), MaxLen(max_length=64)]
BatchStatus 500 members: ACCEPTED 500
```

```
Settings with MANAGED_BATCH__MAX_MEMBERS=500: REJECTED
  {'type': 'less_than_equal', 'loc': ('managed_batch', 'max_members'),
   'msg': 'Input should be less than or equal to 64', 'ctx': {'le': 64}}
Settings with MANAGED_BATCH__MAX_MEMBERS=35: ACCEPTED 35
effective job_timeout/admission/lease: 900 120 120
```

```
BatchCreateRequest.members: {"items": {"$ref": "#/$defs/BatchInput"}, "maxItems": 64, "minItems": 1, ...}
BatchInput.extension: {"$ref": "#/$defs/FileExtensionEnum"}   (values "csv", "csv.gz")
BatchStatus has admission/expires fields: ['observation_window_seconds']
```

```
rq 2.9.1 -> rq/queue.py:103  DEFAULT_TIMEOUT = 180
```

No `.env` file was read. Probes used `Settings(_env_file=None)`; the only environment variables set were synthetic (`MANAGED_BATCH__MAX_MEMBERS`, `JWT__SECRET_KEY`).

## Appendix B — inventory and ledger conventions

- `classification` uses exactly the seven standard classes; `secret` rows carry `REDACTED` for default/value and never contain a real value.
- `authoritative_source` is `repo-relative path:line` of the definition (verified by re-reading each anchor).
- `valid_range` is copied from the actual constraint; `none declared` means the code has no bound — it is not an omission of this audit.
- `restart_requirement` is `process restart` for anything reached through the cached settings singleton (all processes read `get_config()` once per process), `rebuild` for compiled constants/DTOs, `service recreate` for the frontend bundle path.
- `consumers` lists only code paths verified by grep/read; it is not exhaustive of test call sites.
- Ledger `review_status` semantics and the exclusion policy are stated in §1.
