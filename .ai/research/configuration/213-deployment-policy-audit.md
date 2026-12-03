# Task 213 — Persistence, infrastructure and deployment configuration audit

**Status:** `AUDIT_COMPLETE` — read-only. No source, test, schema, migration, Compose, documentation or live deployment was modified, created, staged or reverted. The only files written are the three deliverables in `.ai/research/configuration/` and scratch under `.ai/tmp/213/` (git-ignored).

**Evidence revision:** `018298216f4f6ae0d8c04792b182c47ae0e5b5ce` (branch `feat/react`). Every row of both CSVs carries this revision, and every `path:line` claim below was read at that tree (`git ls-tree -r 0182982` = 1284 files; the scoped subset is 688).

**Working tree and HEAD moved while this audit ran — recorded, not acted on.** [observation]

| Moment | HEAD | `git status --porcelain` (other owners) |
| --- | --- | --- |
| audit start | `0182982` | `M Makefile.ps1`; untracked `.ai/tools/run_dependency_scan.py`, `tests/test_dependency_scan.py`, `.ai/plans/80-dependency-maintenance-batch.md` |
| mid-audit (re-checked at that time) | `747a374c` ("docs(config): add frontend configuration policy audit") | `M Makefile.ps1` (re-read: a 22-line `scan` target plus help text, nothing else); untracked `.ai/tools/run_dependency_scan.py`, `tests/test_dependency_scan.py`, `.ai/plans/80-…`, `docs/10-deployment/dependency-maintenance.md` |

Two sibling deliveries landed during the audit: `3348cbd9` added `.ai/research/configuration/211-backend-{policy-audit.md,file-ledger.csv,configuration-inventory.csv}` and moved task 211 to `done/…_DONE.yaml`; `747a374c` added the three matching `212-frontend-*` artefacts. Net `git ls-files` 1284 → 1290.

**Consequence for coverage:** the ledger denominator is pinned at `0182982` = **688** rows, exactly as the task specifies and the number the acceptance criteria depend on. At commit `b26a8296` — the revision that carries this report — the same rule (tracked minus `src/`, `tests/`, `frontend/`) counts **699**: the pinned scope plus the 11 artefacts added since `0182982` (the six sibling audit artefacts, this report's three files, and two dependency-batch paths, with the four `todo` → `done` task renames netting to zero). If coverage is re-accepted at a later commit, those added rows must appear in the ledger (status would be `excluded/historical`, matching how this ledger treats sibling research records). [observation]

**Docker was not started, stopped, built or pulled.** Read-only rendered-config inspection was executed with `docker compose config --format json` against tracked files and synthetic, non-secret inputs in `.ai/tmp/213/*.env`; only whitelisted keys are reproduced below. No `.env`/secret file was opened. [observation]

Labels: **[observation]** measured or read directly; **[proposal]** recommendation; **[unmeasured]** inference not executed.

---

## 1. Deliverables and coverage

| Artifact | Rows | Composition |
| --- | --- | --- |
| `.ai/research/configuration/213-deployment-file-ledger.csv` | **688** (exact) | 78 `reviewed_with_policy`, 27 `reviewed_no_policy`, 583 `excluded` |
| `.ai/research/configuration/213-deployment-configuration-inventory.csv` | **80** concepts | infrastructure 52, internal_constant 14, derived 12, secret 2 |
| this report | — | — |

Ledger exclusions, all enumerated so nothing is silently unaccounted for: `historical` 427, `agent_asset` 137, `binary` 15, `generated` 2, `lockfile` 2. The 137 agent/vendor assets are `.kilo` 64, `.agents` 40, `.codex` 12, `.opencode` 10, `.idea` 8, `.ai/config.json` 1, `.ai/tasks/templates/*` 2. The 15 binaries are 7 `.jpg`, 4 `.png`, 2 `.pdf`, 1 `.docx`, 1 `.gz`. The 2 generated files are `.ai/context/api-inventory.json` (emitted by `.ai/tools/generate_api_inventory.py`) and `data/logs/app.json.log.1`. The 2 lockfiles are `uv.lock` and `package-lock.json`. The 427 historical files are `.ai/tasks/done|plan`, `.ai/audit`, `.ai/problems`, `.ai/research`, `.ai/researches`, `.ai/plans/{_code-context,design,decisions}` and the superseded Codex plans. **Their contents are outside the policy-refactoring scope**: they are evidence of past decisions, not live configuration owners, and rewriting them would invalidate the record. [observation]

Reviewed outside the excluded sets: all 50 `docs/` files, all 13 `docker/` files, all 8 `alembic/` files, 13 root files, 5 `data/` files, and 20 `.ai` files that are live inputs (plans 29/72/76/77/78/79, the roadmap, tasks 207–213, `.ai/context/*.md`, `.ai/tools/generate_api_inventory.py`). [observation]

**Frozen artefacts are reviewed, not treated as defects.** `docker/docker-compose.b07.override.yml` and `.ai/plans/codex/29-theiss-b07-approved-bounds.json` are the accepted B07 acceptance evidence; the original migration `alembic/versions/000000000002_add_ingestion_batches.py` is the historical schema snapshot. The 64/63 literals in those files are **legitimate historical/acceptance values**, and this audit does not propose rewriting them. What is proposed is a *forward* revision and a *new* operating configuration, never an edit to history. [observation] + [proposal]

**Cross-reference discipline.** `src/` and `tests/` are owned by task 211 and were not re-audited. Backend concept ids, ranges, defaults and the max-members chain are cited from `.ai/research/configuration/211-backend-policy-audit.md` (sections §4, §5, §6, §8, F1–F18) and from `211-backend-configuration-inventory.csv`. Deployment-side rows that project a backend concept name it in `dependencies`; they never claim a second owner. [observation]

---

## 2. Services, environments and the precedence model

[observation] The shipped topology is five long-running services plus a one-shot migrator, and a separate hermetic test project:

| Service | Image / build target | Profile | Owns |
| --- | --- | --- | --- |
| `db` | `postgres:18-bookworm` digest-pinned | — | `postgres_data` |
| `migrate` | `mkobi/migrate` (`prod`) | — | one-shot `alembic upgrade head` |
| `app` | `mkobi/app` (`${DOCKER_TARGET:-prod}`) | — | API, 4 uvicorn workers in `prod` |
| `redis` | `redis:7.4-alpine` digest-pinned | — | `redis_data`, RQ broker, lease |
| `rq-worker` | `mkobi/rq-worker` (`prod`) | — | managed ingestion, legacy uploads |
| `nginx` | `mkobi/nginx` (`frontend-nginx`) | `production` | edge, SPA bundle inside image |
| `frontend` | `Dockerfile.frontend.dev` | dev override only | Vite dev server |
| `tools` | `Dockerfile` (`dev`) | `ci` | credential-free lint/format/typecheck |
| `test-*` | separate project `mkobi-test` | — | pytest lane |

Sources: `docker/docker-compose.yml:12-454`; dev override `:28-319`; test `:26-225`; `docker/Dockerfile:139-254`; `docs/11-guides/docker.md:50-93`.

**Precedence chain for a container-received setting** [observation]:

1. shell environment exported in the invoking shell — wins over `--env-file` for interpolation (`docs/11-guides/docker-capacity.md:99`);
2. `--env-file` (`docker/.env.production`, or repository `.env` for the dev pair);
3. the `${KEY:-default}` default text in the Compose file;
4. a later `-f` file's **literal** in the merged `environment:` map replaces all of the above (Compose maps merge per key; the later value wins);
5. inside the container, the `environment:` value is a real process env var, which outranks `.env` (none mounted) and `src/mkobi/settings/app.yaml` and code defaults (`src/mkobi/config.py:1059-1100`, 211 §7.4);
6. `get_config()` caches one `Settings` per process (`config.py:1278-1294`), so nothing re-reads the environment at runtime.

**Restart semantics** [observation]: an env or resource edit is a *container-create* setting. `restart` does not re-read it; `up -d` recreates changed services; no image rebuild is needed (`docs/11-guides/docker-capacity.md:109-143`). A code/config-default change needs an **image rebuild**; a schema change needs the **migration** service. The inventory records this per row.

**There is no hosted CI.** [observation] `git ls-tree -r 0182982` contains no `.github/`, no workflow file, no `.gitlab-ci.yml`, no Jenkinsfile. The only gate is `Makefile.ps1`:

- `Invoke-Check` (`Makefile.ps1:1117-1137`) runs `lint`, `typecheck`, `fe-lint`, `fe-test`, `migration-check` and **deliberately does not run the pytest suite** (`:1114-1116`, owned by phase 09 / VAL-08-007).
- `migration-check` runs `alembic check` against `bidb_test` and therefore requires the test stack (`:1163-1165`).
- `api-inventory -Check` (`:364-380`) is the only existing generated-artefact drift check.
- `docs/11-guides/docker.md:914-917` states image scanning is not wired; the working tree adds a `scan` target (task 208) whose own comment says it is **not** part of `check` and CI wiring is task 210's decision.
- `docs/10-deployment/deployment.md:736-746` and `:780-817` confirm that API/worker role-parity and any metric exporter are operator-run or absent, not gated.

This is the "CI" this task must reason about: a PowerShell script plus the absence of a pipeline. [observation]

---

## 3. Required trace — `max_members` end to end

### 3.1 The full chain

| Layer | Exact location | Bound / value | Owner |
| --- | --- | --- | --- |
| Operator env name | `docker/docker-compose.yml:196` (app), `:310` (worker) | `${MANAGED_BATCH__MAX_MEMBERS:-64}` | deployment projection |
| Dev override | `docker/docker-compose.override.yml:169-279` | does **not** declare the key → base value survives the map merge | deployment |
| B07 overlay | `docker/docker-compose.b07.override.yml:25` (app), `:61` (worker) | literal `"35"` | frozen acceptance |
| Production env template | `docker/.env.production:61-69` | commented `MANAGED_BATCH__MAX_MEMBERS=64` | documentation |
| Dev/root env template | `.env.example:75-83` | commented `…=64` | documentation |
| Settings | `src/mkobi/config.py:610` | `Field(default=64, ge=1, le=64)` | 211 F1 — intended authority |
| Public DTO | `src/mkobi/models/ingestion_batch.py:459` | `max_length=64` | 211 F2 |
| Internal admission DTO | `src/mkobi/models/ingestion_batch.py:65` | `max_length=64` | 211 F2 |
| Service guard | `src/mkobi/services/ingestion_batch_service.py:339` | `len(request.members) > settings.max_members` | 211 F2 |
| Repository guard | `src/mkobi/db/repositories/ingestion_batch_repo.py:66` | same | 211 F2 |
| Worker prep guard | `src/mkobi/data/processing/package_batch.py:721` | same | 211 F4 |
| Worker reconstruction | `src/mkobi/workers/ingestion_batch_worker.py:352` | `BatchAdmission` `max_length=64` | 211 F3 |
| ORM | `src/mkobi/db/models/ingestion_batch.py:88`, `:153` | `expected_members BETWEEN 1 AND 64`; `ordinal BETWEEN 0 AND 63` | persistence |
| Migration (installed) | `alembic/versions/000000000002_add_ingestion_batches.py:75-77`, `:152-154` | same two CHECKs | frozen history |
| Browser | `frontend/src/features/upload/model/managedBatchState.ts:40` | `MAX_BATCH_MEMBERS = 64` | 212 |

### 3.2 Effective value per environment (rendered, not inferred)

[observation] `docker compose config --format json` with synthetic inputs, filtered to the one key:

| Environment | Files | Rendered `app` / `rq-worker` | Settings result | Effective |
| --- | --- | --- | --- | --- |
| Dev (`Makefile.ps1 up` = base + override) | 2 | `64 / 64` | accepted | **64**, unless the operator env sets 1–64 |
| Production (base only, with or without `--profile production`) | 1 | `64 / 64` | accepted | **64**, unless the operator env sets 1–64 |
| Production + env file containing `…=500` | 1 | `500 / 500` | **refused** (`less_than_equal`, `le=64`) | service does not start |
| Production + B07 overlay last | 2 | `35 / 35` | accepted | **35**, and an env value of 500 is discarded (`35 / 35` rendered with `MANAGED_BATCH__MAX_MEMBERS=500` in the env file) |
| Hermetic test stack | 1 | key absent from both services | accepted | **64** (code default) |
| Host-native process | none | n/a | accepted | operator env 1–64; `.env`/`app.yaml` cannot supply it (no key in `app.yaml`) |

The settings probe at `0182982`, using `.venv/Scripts/python.exe` and `Settings(_env_file=None)` so a repository `.env` could not influence it:

```
35:  ACCEPTED max_members=35
64:  ACCEPTED max_members=64
65:  REJECTED managed_batch.max_members: Input should be less than or equal to 64 [type=less_than_equal]
500: REJECTED (same)
```

### 3.3 Why a `>64` operator value never reaches the DTO or the database

[observation] Ordering is decided by `Settings` construction, which happens at module scope in the API (`src/mkobi/app.py:52` → `get_config()`) and again in the worker process (`src/mkobi/rq_worker_wrapper.py` → `get_config()`, 211 §7.4). `ManagedBatchSettings.max_members` carries `le=64`, so `Settings()` raises `ValidationError` before any route, DTO, service, repository or SQL statement exists. The container exits, Compose restarts it under `restart: unless-stopped`, and the failure repeats. The DTO ceiling (`maxItems: 64`) and the DB CHECK (`BETWEEN 1 AND 64`) are **never consulted** for that attempt; they are independent second and third refusals that would fire only for a caller that bypassed Settings (for example a test that constructs `BatchCreateRequest` directly, which the 211 probes show yields `too_long` at 65).

So the decisive fact for the migration design is: **a deployment value above 64 is refused by the settings layer, and a permissive DTO/DB alone would not make 500 work; conversely, relaxing the setting alone still fails at the DTO and then at the DB.** All three must move together, in the order given in §4.5.

### 3.4 The B07 precedence is correct but surprising

[observation] The overlay's literal beats an operator env value even when the operator sets one, because a later `-f` file's `environment:` mapping replaces the base interpolation result. This is the documented intent ("frozen B07 overlay … pins the B07 values and win over the env-configurable base entries", `docs/11-guides/docker-capacity.md:104-107`; plan 76 §"Environment-based configuration decision"), and it is now proven by render, not by inference. The risk is operational, not architectural: an operator who sets `MANAGED_BATCH__MAX_MEMBERS=500` in `docker/.env.production` and also layers the B07 overlay will silently get 35, and neither the app log nor Compose warns. [observation]

---

## 4. Required deliverable — forward migration proposal (not implemented)

**Nothing below is implemented. The original revision and the ORM are untouched.** This is a design for Codex to approve; the ORM/DTO/settings edits belong to an approved implementation task (211 §4.4).

### 4.1 Goal and non-goals

[proposal] Replace the deployment-specific maximums with stable integrity rules, in one new revision (`000000000006`, `down_revision = "000000000005"`), and mirror it in the ORM:

| Constraint today | New rule | Why |
| --- | --- | --- |
| `ck_ingestion_members_count`: `expected_members BETWEEN 1 AND 64` | `ck_ingestion_members_positive`: `expected_members >= 1` | positivity is a domain invariant; 64 is a deployment policy |
| `ck_ingestion_member_ordinal`: `ordinal BETWEEN 0 AND 63` | `ck_ingestion_member_ordinal_nonnegative`: `ordinal >= 0` | nonnegative ordinals + uniqueness + FK are the real integrity rules |
| `uq_ingestion_member_order`, `uq_ingestion_member_original` | unchanged | uniqueness and identity |
| `ingestion_batch_members.batch_id` FK `ON DELETE CASCADE` | unchanged | ownership/identity |
| deadline/lease/cleanup/revision CHECKs | unchanged | unrelated invariants |

Non-goals: no column type change, no data rewrite, no table rebuild, no env read, no settings-table read. A CHECK expression must never depend on `current_setting()` or a mutable table — PostgreSQL treats CHECK as an immutable row predicate and the value would be evaluated per write with no migration trail (plan 79, "PostgreSQL CHECK constraints"). The `64`/`63` literals **remain** in revision `000000000002` and in the downgrade of `000000000006`, where they are frozen history, not live policy. [proposal]

### 4.2 Upgrade sketch

```python
# alembic/versions/000000000006_stabilize_ingestion_member_integrity.py
revision = "000000000006"
down_revision = "000000000005"

def upgrade() -> None:
    # deterministic lookup like 000000000005: drop every CHECK matching the
    # legacy predicate on the column, whatever it is named; never IF EXISTS by name
    _drop_matching_checks("ingestion_batches", "expected_members", "ck_ingestion_members_count")
    _drop_matching_checks("ingestion_batch_members", "ordinal", "ck_ingestion_member_ordinal")
    # preflight: refuse rather than add a VALID constraint over violating rows
    _require_no_violations("ingestion_batches", "expected_members >= 1")
    _require_no_violations("ingestion_batch_members", "ordinal >= 0")
    op.execute("ALTER TABLE ingestion_batches ADD CONSTRAINT ck_ingestion_members_positive "
               "CHECK (expected_members >= 1) NOT VALID")
    op.execute("ALTER TABLE ingestion_batches VALIDATE CONSTRAINT ck_ingestion_members_positive")
    op.execute("ALTER TABLE ingestion_batch_members ADD CONSTRAINT "
               "ck_ingestion_member_ordinal_nonnegative CHECK (ordinal >= 0) NOT VALID")
    op.execute("ALTER TABLE ingestion_batch_members VALIDATE CONSTRAINT "
               "ck_ingestion_member_ordinal_nonnegative")
```

Design notes, each traceable to an existing project precedent:

- **Deterministic drop by predicate, not name** — same pattern as `000000000005:49-83`, so a database whose constraint was created outside the collapsed baseline cannot silently keep the old bound.
- **`NOT VALID` + `VALIDATE CONSTRAINT`** — the lock cost is stated in `000000000005`'s docstring (`:18-23`): `VALIDATE` takes a weaker lock than an inline `ADD CONSTRAINT`. `VALIDATE` still scans the table, and the `DROP CONSTRAINT` takes `ACCESS EXCLUSIVE` for one statement; both are short for these tables, but a populated deployment should still run the revision in a maintenance window or under the migration advisory lock it already takes (`alembic/env.py:99-171`).
- **Offline mode** — `alembic upgrade --sql` cannot probe; emit the plain DDL (precedent `000000000003:67-71`).
- **Preflight refusal** — if a row violates the new lower bound (impossible under today's CHECK, but possible after an out-of-band edit), raise a named `RuntimeError` naming the table and predicate instead of letting `VALIDATE` fail with a generic error. This converts an opaque failure into an operator instruction, exactly like `AudienceIndexRequiresOutOfBandBuild` (`000000000003:55-85`).
- **Contiguity** — "ordinals 0..n-1 with no gaps" is not expressible in a CHECK (it needs a subquery or a trigger). Keep it as the application/repository invariant it is today (211 R8 compares member count to `expected_members`; the repository inserts `0..n-1`), and keep the uniqueness constraints. Do **not** add a trigger for it; a trigger would be a new, more fragile authority for a property the admission path already guarantees atomically. [proposal]
- **ORM** — remove the upper bounds, declare `CheckConstraint("expected_members >= 1")` and `CheckConstraint("ordinal >= 0")`. This is required for correctness but **is not detected by `alembic check`** (§4.6).

### 4.3 New versus existing databases

[observation] + [proposal]

- **New database:** `000000000000` is a collapsed baseline of 12 pre-ingestion tables (`alembic/versions/000000000000_initial_schema.py:72-290`; no ingestion table). Replaying the chain therefore creates the ingestion tables with the legacy CHECKs in `000000000002`, and `000000000006` replaces them. Head state is identical to an upgraded existing database. No special-casing needed.
- **Existing database:** only `000000000006` runs; the dropped CHECKs are replaced. No backfill, no rewrite, no lock on data rows beyond the validation scan.
- **A database whose head is earlier than `000000000002`** cannot exist in practice (the ORM already depends on those tables), so no guard is needed for "ingestion tables absent".

### 4.4 Downgrade must refuse retained `>64` data

[proposal]

```python
def downgrade() -> None:
    batches = bind.execute(text(
        "SELECT count(*) FROM ingestion_batches WHERE expected_members > 64")).scalar_one()
    members = bind.execute(text(
        "SELECT count(*) FROM ingestion_batch_members WHERE ordinal > 63")).scalar_one()
    if batches or members:
        raise RetainedMembersExceedDowngradeBound(
            f"{batches} batch(es) and {members} member row(s) exceed the historical 64/63 bound; "
            "this downgrade refuses rather than deleting or truncating retained inventory. "
            "Reduce or archive those batches deliberately, then re-run.")
    # re-add the historical constraints NOT VALID + VALIDATE
```

Properties: it never deletes, truncates or rewrites a row; it fails before any DDL; the message names the counts and the operator action; the 64/63 values here are the *historical* bound being restored, not a policy read. In offline mode the refusal cannot be evaluated — the generated SQL must carry the two constraints unconditionally, and the migration docstring must say so. [proposal]

### 4.5 Compatibility and rollout order

[proposal] Order: **migration → compatible backend/worker → frontend → operator env value.**

1. **Migration first is safe.** Old API/worker only ever write ≤64 and read ≤64; dropping an upper bound changes nothing for them. (Same reasoning as 211 F2: the request DTO is a projection of the policy and must not carry a policy constant.)
2. **Then the backend/worker image** that removes the DTO/settings/ORM/DTO-read caps. With the env value still 64, no >64 batch can be created, so mixed old/new readers are harmless.
3. **Then the capability projection and the frontend** (211 §5.4, 212). Old browser bundles stay more restrictive; that is accepted, but must not be described as "the UI supports 500".
4. **Then raise the operator value** (`MANAGED_BATCH__MAX_MEMBERS`, ≤ a newly justified finite upper bound). Only after this step can a >64 row exist.
5. **Downgrade/rollback:** the DB revision downgrade refuses while >64 rows are retained. Separately, **restoring an old application image after >64 rows exist is unsafe** even with the new schema: the old worker reconstructs `BatchAdmission` with `max_length=64` (`workers/ingestion_batch_worker.py:352`, 211 F3) and would end the batch `FAILED` without a reason. A rollback plan must therefore require >64 batches to be terminal and cleaned, or accept that they cannot be processed by the old image. [observation for the code path; unmeasured for a live rollback]
6. **`max_members` must not silently extend every other budget.** `job_timeout_seconds` (`config.py:620`), `admission_timeout_seconds` (`:621`), lease/heartbeat (`:622-623`) and `lifetime_seconds` (`:624`) are independent; the B07 numbers show the intended shape (35 members, 2400 s). Plan 79 says the same: "Increasing count alone must not silently extend all security/time budgets." [observation]

### 4.6 What startup/preflight can prove locally, and what needs rendered/runtime evidence

| Claim | Provable at startup (one process, one DB)? | Evidence needed otherwise |
| --- | --- | --- |
| Settings ranges and cross-field coherence | **Yes** — `coherent_limits` (`config.py:635-652`) already runs | — |
| Configured `max_members` is representable by this database | **Yes, locally, if added**: after `alembic upgrade head`, read `pg_get_constraintdef` / `pg_constraint` for the two member constraints and refuse if the ceiling is narrower than the configured policy | none |
| Deployed `MANAGED_BATCH__MAX_MEMBERS` is accepted and is the admission authority | **Yes** — construction validates it (`config.py:610`); that admission reads the resolved setting is a test assertion (`services/ingestion_batch_service.py:339`), and the request DTO declares no member-count maximum | none; request-shape agreement with an arbitrary client cannot be proven from source text |
| API and worker resolved the same policy | **No** — two processes, possibly two hosts | rendered Compose diff, or a runtime read of `Settings().managed_batch` in both containers (`docs/11-guides/docker-capacity.md:160-166`), or a policy fingerprint in `/health/detailed` |
| API and worker run the same artefact | **No** | the role-evidence harness (`deployment.md:736-746`), operator-run |
| PostgreSQL `max_connections` covers the pool arithmetic | **No** from Compose; yes from the DB (`SHOW max_connections`) | a preflight query |
| Container limits were actually applied | **No** — Compose files declare, the kernel enforces | `docker inspect` (`docker-capacity.md:160-166`) |
| The edge body ceiling agrees with the app ceiling | **No** — it is rendered at nginx start into a tmpfs | rendered `docker compose config` + the entrypoint's own output |

**Copied source text proves none of the cross-service rows.** The existing `tests/test_managed_import_env.py` is the right precedent precisely because it *renders* Compose and compares both services (`:174-209`, `:344-380`). [observation]

---

## 5. Required trace — documented settings, actual consumers, gaps

### 5.1 The projection matrix (the deployment-side headline)

[observation] 211's inventory contains **81 ENV-capable concepts**. Comparing that set against the merged text of all four Compose files (`docker-compose.yml`, `docker-compose.override.yml`, `docker-compose.b07.override.yml`, `docker-compose.test.yml`), **44 of the 81 appear in no service environment at all**; 22 of those 44 are nevertheless documented as operator-settable in maintained `docs/`. Since there is no `env_file:` in any Compose file (verified by `git grep env_file -- docker`) and no `.env` is copied/mounted into the images (`.dockerignore:72-73`), a key that is not in an `environment:` block **cannot reach a container** in the shipped topology.

Groups with no Compose projection (all verified absent):

| Group | Keys | Consumer (211 concept) | Operator impact |
| --- | --- | --- | --- |
| Managed-batch admission/execution policy | `MANAGED_BATCH__ADMISSION_TIMEOUT_SECONDS`, `…EXECUTION_LEASE_SECONDS`, `…HEARTBEAT_SECONDS`, `…LIFETIME_SECONDS`, `…MAX_ATTEMPTS`, `…DB_STATEMENT_TIMEOUT_SECONDS`, `…DB_LOCK_TIMEOUT_SECONDS`, `…LEASE_SAFETY_MARGIN_SECONDS`, `…RECONCILIATION_PAGE_SIZE`, `…RECOVERY_CANDIDATES_PER_TICK`, `…CLEANUP_CANDIDATES_PER_TICK`, `…CLEANUP_ENTRIES_PER_PASS`, `…CLEANUP_PASS_SECONDS` (**13**) | `ingestion.admission.timeout_seconds`, `ingestion.execution.*`, `ingestion.batch.lifetime_seconds`, `ingestion.reconciliation.*`, `ingestion.cleanup.*` | Neither settable nor documented; the 120 s admission and 900 s lease are effectively constants |
| Read path | `DATA__MAX_ROWS_PER_GRAPH`, `DATA__MAX_ROWS_TOTAL`, `DATA__MAX_FILTER_DIM_VALUES`, `DATA__MANAGED_QUERY_TIMEOUT_SECONDS`, `DATA__MANAGED_QUERY_TEARDOWN_GRACE_SECONDS` | `data.*` | Documented (`docs/06-backend/configuration.md:104-108`) and unreachable |
| DB pool / lock | `DATABASE__POOL_SIZE`, `…MAX_OVERFLOW`, `…POOL_TIMEOUT`, `…POOL_RECYCLE`, `…LOCK_TIMEOUT_MS`, `…APPLICATION_NAME` | `database.pool.*`, `database.lock_timeout_ms` | Documented; the 125-connection arithmetic cannot be tuned by an operator in Compose |
| JWT lifetimes | `JWT__ACCESS_TOKEN_EXPIRE_MINUTES`, `JWT__REFRESH_TOKEN_EXPIRE_MINUTES` | `auth.access_token.ttl_minutes`, `auth.refresh_token.ttl_minutes` | `JWT__ALGORITHM` is pinned at HS256; the TTLs are unreachable |
| Housekeeping | `STALE_FILE_THRESHOLD_HOURS`, `STALE_PROCESSING_TIMEOUT_MINUTES`, `STALE_PROCESSING_CLEANUP_INTERVAL_SECONDS`, `LOGS_RETENTION_DAYS`, `TEMP_PASSWORD_TTL_SECONDS` | `config.files.*`, `config.processing.*`, `logging.retention_days`, `config.temp_password.ttl_seconds` | Documented |
| Redis transport bounds | `REDIS__SOCKET_TIMEOUT_SECONDS`, `REDIS__SOCKET_CONNECT_TIMEOUT_SECONDS` | `redis.socket_*` | Documented; note 211's HO-9 reaches only the shared factories |
| Upload vocabulary | `UPLOAD__ALLOWED_EXTENSIONS`, `UPLOAD__LAZY_THRESHOLD_MB` | `upload.allowed_extensions`, `upload.lazy_threshold_mb` | `docker/.env.production:43-48` even tells the operator to set `UPLOAD__ALLOWED_EXTENSIONS` — and Compose never forwards it |
| Presentation / incidental | `APP__NAME`, `APP__VERSION`, `FRONTEND__DIST_DIR`, `ALEMBIC_INI_PATH`, `CHARTS__DEFAULT_COLORS`, `CHARTS__YOY__CURRENT_YEAR_STYLE`, `CHARTS__LAYOUT__TEMPLATE`, `CHARTS__LAYOUT__MARGIN`, `EMAIL__BLOCKED_DOMAINS` | `config.application_*`, `config.frontend.dist_dir`, design tokens, `auth.email.blocked_domains` | Mostly deliberate: version is derived, the SPA is served by nginx in production, design tokens are 212's |

The 13 managed keys are the sharpest case: they are absent from `docker/`, from both env templates, and from every maintained doc (verified by `git grep` over `docker docs .env.example`), so nobody is told they exist and no shipped topology can set them. [observation]

### 5.2 User-facing settings whose values disagree with each other

[observation] These are incompatibilities between two *documented/validated* values, not hypotheticals:

| Pair | Values | What fails |
| --- | --- | --- |
| `ingestion.batch.max_members` vs `persistence.ingestion.expected_members.ceiling` / `member_ordinal.ceiling` | 64 vs 64/63 | The setting cannot express 65+ even if the DTO were relaxed; §3 |
| `MANAGED_BATCH__MAX_MEMBER_COMPRESSED_BYTES` vs `UPLOAD__MAX_FILE_SIZE_MB` | 100 MiB vs 100 MiB; effective `min()` | Raising only the managed key does nothing (`services/ingestion_batch_service.py:431-443`, 211 F9); B07's 16 MiB is below both, so it is unaffected |
| `MANAGED_BATCH__MAX_MEMBER_EXPANDED_BYTES` (validated up to 1 GiB) vs `infra.worker.container_memory_bytes` (512 MiB) | 1 GiB vs 512 MiB | A coherent setting accepted at startup can OOM the worker before the app bound fires. No validator compares the two; B07 avoids it only because it raises worker memory to 5 GiB (`b07:47-48`) with a 256 MiB member bound (`b07:28`) |
| `infra.worker.tmpfs_tmp_bytes` vs `UPLOAD__MAX_FILE_SIZE_MB` | 128 MiB vs 100 MiB | The comment claims the tmpfs exceeds the largest accepted upload (`docker-compose.yml:329-331`), but nothing derives it. Raising the upload ceiling above ~128 MiB silently breaks the worker's temp path |
| `infra.nginx.client_max_body_size` vs `UPLOAD__MAX_FILE_SIZE_MB` | 512 MiB vs 100 MiB | Correct today and deliberately above; if an operator raises the upload ceiling past 512 MiB the edge rejects first, breaking the stated rule that "the application is authoritative" (`nginx.conf.template:38-47`) |
| `infra.postgres.max_connections` vs `infra.db.pool_reachable_connections` | 100 (PostgreSQL default, unconfigured) vs 125 reachable / 210 ceiling | Architecture already states "125 > 100 is the finding" (`architecture.md:492-504`); Compose sets no `max_connections`, and nothing validates `pool_size × workers` against the server |
| `infra.db.container_memory_swap_bytes` vs `infra.db.container_memory_bytes` | 2 GiB vs 1 GiB | Valid, but only the pair is checked by Compose at create time; a B07-style edit that sets memory above swap fails at container create, not at config review (`docker-capacity.md:85-90`) |

### 5.3 Settings that should stay internal / non-configurable

[proposal] Keep as internal (with the named owner), and do **not** forward:

- `loader.max_file_size_bytes` = 1 GiB (implementation bound; 211/206), `loader.size_probe_chunk_bytes`, `upload.stream_chunk_bytes`, `upload.mime.*` (protocol).
- `auth.password.max_length_bytes` = 72 (bcrypt), `auth.password.bcrypt_rounds`, `auth.login.*` rate limits (security constants; a deployment-tunable login window is a downgrade, not a feature).
- `api.query.request.max_bytes` = 1 MiB, `api.client_error.body_max_bytes`, `api.filters.*`, `api.pagination.max_limit` / `default_limit`, `ingestion.member.filename_max_length` (shape/protocol; plan 79: static schema ceilings are not deployment policy).
- `storage.*`, `queue.managed.delivery_grace_seconds`, `queue.reconciler.*`, `queue.rq.default_job_timeout_seconds` (the 180 s library default should become a named project constant, 211 F11 — not env).
- The DB CHECK expressions themselves (§4).
- `infra.app.container_memory_bytes` / `_cpus` / reservations and `infra.redis.*`: fixed literals are acceptable; they are not operator knobs today and no test or doc promises otherwise.

Forward only where an operator has a real need and the units are stated: the 13 managed policy keys, `DATA__*`, DB pool settings, JWT TTLs, housekeeping windows, Redis socket bounds, `UPLOAD__ALLOWED_EXTENSIONS`, `EMAIL__BLOCKED_DOMAINS`. Unit inconsistency to document (not rename, because renaming breaks deployments): `DATABASE__LOCK_TIMEOUT_MS` is milliseconds while `DATABASE__POOL_TIMEOUT`, `…POOL_RECYCLE`, `DATA__MANAGED_QUERY_TIMEOUT_SECONDS` and the managed timings are seconds. [proposal]

---

## 6. Findings (full field set)

Severity order. Each finding states concept/units, exact location, default, effective value, authority, consumers, duplication, scope, sensitivity, precedence path, restart semantics, min/max provenance, existing tests, smallest recommendation, compatibility/rollout risk and a falsifiable acceptance check.

---

### D1 — The deployment cannot express a 500-member batch: four layers cap at 64 and the settings layer refuses first

- **Concept / units:** `ingestion.batch.max_members`, integer members; `persistence.ingestion.expected_members.ceiling`, `persistence.ingestion.member_ordinal.ceiling`.
- **Locations:** `src/mkobi/config.py:610`; `src/mkobi/models/ingestion_batch.py:459`, `:65`; `src/mkobi/db/models/ingestion_batch.py:88`, `:153`; `alembic/versions/000000000002_add_ingestion_batches.py:75-77`, `:152-154`; Compose projection `docker/docker-compose.yml:196`, `:310`.
- **Default / effective:** 64. Rendered dev 64/64, prod 64/64, B07 35/35, test absent→64. `MANAGED_BATCH__MAX_MEMBERS=500` renders 500/500 and both processes then refuse at `Settings()`.
- **Authority:** the setting is intended authority but is a cap (`le=64`); the DB duplicates it as an invariant.
- **Consumers:** service/repo/worker guards (211 §4.1), DTOs, ORM, browser (212).
- **Duplication/conflict:** 5 copies of 64 + 1 of 63 + browser mirror.
- **Scope:** batch, per deployment.
- **Sensitivity:** public refusal (`maxItems` in OpenAPI); not sensitive.
- **Precedence/propagation:** shell > `--env-file` > `${:-64}` > B07 literal; then process env > app.yaml (no key) > code default.
- **Restart:** container recreate for an env change; image rebuild for the removed code caps; migration for the DB.
- **Min/max provenance:** `ge=1` is a domain rule; `le=64` has no recorded rationale (211 F1).
- **Existing tests:** `tests/test_config.py:2696` pins 64; `tests/test_managed_import_env.py:382-387` asserts `MAX_MEMBERS=80` is refused — that test **must** change with the implementation; `tests/dashboard_packages/test_batch_api.py:104-131` lowers the limit.
- **Smallest recommendation (213 scope only):** [proposal] in the forward revision described in §4, drop the two upper-bound CHECKs (`expected_members BETWEEN 1 AND 64`, `ordinal BETWEEN 0 AND 63`) and keep positivity, uniqueness and the FK. The settings/DTO half — `ingestion.batch.max_members`, `ingestion.batch.request.max_members`, `ingestion.admission.max_members` — is 211's to decide in its §4.4; this audit does not re-decide it.
- **Compatibility/rollout risk:** migration is forward-compatible because all existing rows are ≤64; the old-image rollback risk once >64 rows exist is real (§4.5 step 5).
- **Acceptance check:** with `MANAGED_BATCH__MAX_MEMBERS=500`, POST 500 tiny members → 201 and the row count/ordinals persist; 501 → 422 problem+json with no durable row; `docker compose config` shows 500 in both services; the 35-member B07 path is unchanged.

---

### D2 — A `>64` env value is a crash loop, not a clear startup refusal at the deployment layer

- **Concept / units:** same as D1; operator error surface.
- **Locations:** `docker/docker-compose.yml:196`, `:310`; `restart: unless-stopped` `:208`, `:323`; `src/mkobi/config.py:610`; `src/mkobi/app.py:52`.
- **Default / effective:** default 64 starts; 65/500 renders and then exits during `get_config()`.
- **Authority:** Settings; Compose only interpolates.
- **Consumers:** app and worker containers; healthchecks (`/health`, worker registry probe) never pass.
- **Duplication/conflict:** the Compose default (`64`) and the validator (`le=64`) agree today, but the validator is the hidden constraint — the operator sees a Compose file that *looks* like it accepts any integer.
- **Scope:** deployment.
- **Sensitivity:** internal logs; the traceback names the field, not a secret.
- **Precedence:** §2 chain.
- **Restart:** recreate; the container then restarts forever.
- **Min/max provenance:** `le=64` only in code.
- **Existing tests:** none exercises an invalid value through Compose; `test_managed_import_env.py:382-387` exercises it through `Settings` only.
- **Smallest recommendation:** [proposal] (a) make the bound honest (§4/D1) and (b) add a rendered-config preflight that builds `Settings` from **both** rendered service environments (the pattern already in `test_managed_import_env.py:174-209`) so an unrepresentable value fails in the gate, not in production.
- **Compatibility risk:** none; the check is read-only.
- **Acceptance check:** an env file with `…=100000` fails the gate with a message naming the concept; the stack never enters `restart` churn.

---

### D3 — Operator documentation states a "hard cap 64" that the approved direction removes

- **Concept:** `ingestion.batch.max_members` documentation.
- **Locations:** `.env.production:57` ("members 64 (hard cap 64)"); `.env.example:71`; `docs/11-guides/docker-capacity.md:52` ("Hard application cap: **64**") and `:211` ("Members are capped at 64"); `docs/07-frontend/upload-ui.md:238` ("At most **64** members"); `docs/07-frontend/architecture.md:270` ("≤64 members"); `docs/11-guides/docker-capacity.md:192` (approved example 35).
- **Default / effective:** accurate today, wrong the moment §4 lands.
- **Authority:** `src/mkobi/config.py:610`; the docs restate a code cap.
- **Consumers:** operators reading the templates and the capacity guide.
- **Duplication/conflict:** five prose copies of the same 64.
- **Scope:** documentation.
- **Sensitivity:** none.
- **Precedence:** n/a (documentation).
- **Restart:** none.
- **Min/max provenance:** the docs copy `le=64`; the frozen example copies B07's 35 (legitimate as an example).
- **Existing tests:** `test_managed_import_env.py:420-427` asserts the templates keep the capacity entries commented; nothing asserts the prose.
- **Smallest recommendation:** [proposal] in the same change that raises the bound, replace "hard cap" with the new finite bound and its rationale, and keep the 35 example explicitly labelled as a frozen measured example.
- **Compatibility risk:** none.
- **Acceptance check:** no maintained doc says "hard cap 64"; the example remains 35 and still passes the template-parse test.

---

### D4 — 13 managed-batch keys and 22 documented keys have no Compose projection

- **Concept:** the projection set for `ingestion.*`, `data.*`, `database.pool.*`, JWT TTLs, housekeeping, Redis bounds, upload vocabulary.
- **Locations:** `docker/docker-compose.yml:176-204` (app) and `:290-318` (worker) — exactly nine managed keys; `docs/06-backend/configuration.md:104-125` documents keys the deployment never forwards.
- **Default / effective:** code defaults, always, in the shipped topology.
- **Authority:** the pydantic field claims ENV support; the deployment does not deliver it.
- **Consumers:** API and worker settings objects.
- **Duplication/conflict:** settings surface (81 keys) vs forwarded surface (37 distinct names).
- **Scope:** deployment/global.
- **Sensitivity:** internal.
- **Precedence:** a key not in `environment:` has no route into the container; no `env_file:` exists.
- **Restart:** container recreate would apply it — if it were forwarded.
- **Min/max provenance:** defaults in `config.py`; nothing in Compose.
- **Existing tests:** `test_managed_import_env.py` proves the nine; no test enumerates the rest (this is the gap 211 F18 names and 213 owns).
- **Smallest recommendation:** [proposal] forward the operator-meaningful groups in §5.3 with units; for the rest, add an explicit "not forwarded" register with a reason (derived, security-fixed, or served by the edge), and generate the comparison rather than hand-maintaining two lists.
- **Compatibility risk:** adding keys changes the rendered file; the B07 overlay and manifest hashes are pinned by `test_managed_import_env.py:46-47` but those two files are **not** edited, so the hashes stay valid.
- **Acceptance check:** for every ENV-capable non-secret field, either both service blocks carry the key with a default equal to the owner default, or the field appears in the register; the check fails when a new field is added without a decision.

---

### D5 — Database constraints duplicate deployment policy, so the schema must move with the setting

- **Concept:** `persistence.ingestion.expected_members.ceiling`, `persistence.ingestion.member_ordinal.ceiling` vs `ingestion.batch.max_members`.
- **Locations:** `alembic/versions/000000000002_add_ingestion_batches.py:75-77`, `:152-154`; `src/mkobi/db/models/ingestion_batch.py:87-89`, `:153`.
- **Default / effective:** 64 / 63 applied to every installed database, including new ones.
- **Authority:** migration text; the ORM mirrors it.
- **Consumers:** every insert; `alembic check` (indirectly, see D6).
- **Duplication/conflict:** yes — the plan-79 confirmed problem, still present at `0182982`.
- **Scope:** database, all installations.
- **Sensitivity:** internal.
- **Precedence:** DB rejects after the DTO; unreachable while Settings caps.
- **Restart:** migration.
- **Min/max provenance:** `BETWEEN 1 AND 64` / `0 AND 63`; no recorded rationale beyond the policy.
- **Existing tests:** no test reads the CHECK text; `tests/test_migration_index_policy.py` covers the other migration policy only.
- **Smallest recommendation:** [proposal] §4 — forward revision to `>= 1` / `>= 0`, keep uniqueness/FK, mirror in ORM.
- **Compatibility risk:** all existing data is ≤64, so validation cannot fail on upgrade; downgrade refuses >64.
- **Acceptance check:** `pg_get_constraintdef` on a migrated database returns only the lower-bound predicates; inserting `expected_members=65` succeeds while `0` and `-1` fail.

---

### D6 — `alembic check` cannot detect a CHECK-constraint drift, so the ORM/migration pair needs its own guard

- **Concept:** migration/ORM synchronization for the member constraints.
- **Location:** `.venv/Lib/site-packages/alembic/autogenerate/compare/` (Alembic 1.18.4) has no check-constraint comparator — the only `check_constraints` tokens are in `util.py:30,38` (rewriter/reflection helpers), not in a diff module.
- **Default / effective:** `Makefile.ps1:1163-1165` runs `alembic check`; it will report "no new upgrade operations" even if the ORM and the DB disagree about a CHECK.
- **Authority:** Alembic's comparison surface.
- **Consumers:** the `check` gate.
- **Duplication/conflict:** the ORM is a second, unverified copy of the DB invariant.
- **Scope:** tooling/database.
- **Sensitivity:** internal.
- **Precedence:** n/a.
- **Restart:** none.
- **Min/max provenance:** n/a.
- **Existing tests:** `deployment.md:502` already documents two other blind spots (server defaults, enum labels); CHECK is a third, undocumented one.
- **Smallest recommendation:** [proposal] add a DB-backed test (the suite already has a real PostgreSQL lane) that reads `pg_get_constraintdef` for the two constraints and compares with `IngestionBatch.__table__.constraints`; keep `alembic check` as-is. Document CHECK among the `migration-check` blind spots.
- **Compatibility risk:** none.
- **Acceptance check:** the new test fails if the ORM keeps `BETWEEN 1 AND 64` while the DB has `>= 1`, and vice versa.

---

### D7 — PostgreSQL `max_connections` is unconfigured and not validated against the pool arithmetic

- **Concept:** `infra.postgres.max_connections` (unknown owner) vs `infra.db.pool_reachable_connections` (125) and `database.pool.*` (211).
- **Locations:** no key in `docker/docker-compose.yml` (`git grep max_connections -- docker` → none); arithmetic `docs/06-backend/architecture.md:427-504`; `infra.app.uvicorn_workers` 4 at `docker/Dockerfile:254`.
- **Default / effective:** PostgreSQL 18 ships 100; the deployment's reachable estimate is 125 (4 × (10+20) + 4 + 1), the unconstrained ceiling 210.
- **Authority:** `DatabaseSettings` for the pool; nobody for the server.
- **Consumers:** every request and the worker.
- **Duplication/conflict:** two independent caps, no validator.
- **Scope:** deployment.
- **Sensitivity:** internal.
- **Precedence:** server-side value wins at connect time; the app sees `too many clients` under load.
- **Restart:** server restart if the parameter is ever set (it is not).
- **Min/max provenance:** neither side has a bound; the pool fields have `le=500`, the server none.
- **Existing tests:** none. `architecture.md:516` provides the read-only verification query.
- **Smallest recommendation:** [proposal] record the server ceiling as an explicit deployment preflight input; either forward `max_connections` through a `command:`/`-c` for the db service or document the required host value, and add a coherence check `pool_size + max_overflow` × workers + starter pools ≤ ceiling with an explicit override for a deliberately larger server.
- **Compatibility risk:** raising `max_connections` raises PostgreSQL memory; keep the check advisory with a documented exception.
- **Acceptance check:** the preflight reports the server value and the pool arithmetic and fails (or warns with a recorded exception) when the estimate exceeds it.

---

### D8 — A validated expanded-size bound can exceed the worker's memory limit

- **Concept:** `ingestion.member.max_expanded_bytes` (max 1 GiB by 206) vs `infra.worker.container_memory_bytes` (512 MiB).
- **Locations:** `docker/docker-compose.yml:369`, `:374`; 211 §8.1 (`max_member_expanded_bytes` carries the loader ceiling) and 206's alignment; B07 avoids it with 5 GiB worker memory (`b07:47-48`) and a 256 MiB member bound (`b07:28`).
- **Default / effective:** 100 MiB member / 512 MiB worker today (safe); any coherent setting up to 1 GiB with the default worker memory is accepted at startup and can OOM during preparation.
- **Authority:** two settings, two owners, no relation.
- **Consumers:** worker preparation, loader.
- **Duplication/conflict:** a validated upper bound with no corresponding resource bound.
- **Scope:** deployment.
- **Sensitivity:** internal.
- **Precedence:** both from env; Compose resources are create-time.
- **Restart:** recreate the worker for memory; process for the setting.
- **Min/max provenance:** 1 GiB from the loader (`models.data.CsvLoaderLimit`), 512 MiB from Compose.
- **Existing tests:** `test_managed_import_env.py:429` ("shipped capacity values fit the loader ceiling") checks the loader, not memory.
- **Smallest recommendation:** [proposal] validate at deployment preflight, not at `Settings` (the backend must not read Docker): `max_member_expanded_bytes` (and `max_total_expanded_bytes`) must have a documented relationship to `WORKER_MEMORY_BYTES`, with an explicit allowed ratio or a stated exception (B07 is the existing measured exception).
- **Compatibility risk:** none for default/B07; the check must permit B07's pair.
- **Acceptance check:** the preflight flags `member=1 GiB, worker=512 MiB` and accepts both the default pair and the B07 pair.

---

### D9 — The worker tmpfs is a hidden ceiling on the upload size

- **Concept:** `infra.worker.tmpfs_tmp_bytes` vs `upload.max_file_size_mb`.
- **Location:** `docker/docker-compose.yml:333-334`; comment claims it "exceeds UPLOAD__MAX_FILE_SIZE_MB (100 MiB default)"; dev override repeats `:287-288`.
- **Default / effective:** 128 MiB / 100 MiB. Raising `UPLOAD__MAX_FILE_SIZE_MB` to 200 changes the app limit but not the tmpfs.
- **Authority:** Compose for the tmpfs; `UploadSettings` for the upload size.
- **Consumers:** worker temporary copies.
- **Duplication/conflict:** a copied relationship in a comment; nothing derives or checks it.
- **Scope:** deployment.
- **Sensitivity:** internal.
- **Precedence:** both create-time.
- **Restart:** recreate.
- **Min/max provenance:** a fixed literal; the relationship is prose.
- **Existing tests:** none.
- **Smallest recommendation:** [proposal] derive or check the tmpfs size from the effective upload ceiling in preflight, or make it a documented operator pair with a project default of at least `upload + margin`.
- **Compatibility risk:** none; the default stays valid.
- **Acceptance check:** the preflight fails when `UPLOAD__MAX_FILE_SIZE_MB` × 1 MiB exceeds the tmpfs size.

---

### D10 — The edge body ceiling is a second, unvalidated upload bound

- **Concept:** `infra.nginx.client_max_body_size`.
- **Locations:** `docker/docker-compose.yml:413`; `docker/nginx/nginx.conf.template:38-47`; `docker/nginx/entrypoint-render.sh:16`; B07 pins `512m` again at `b07:81`.
- **Default / effective:** 512 MiB, rendered at container start into `/tmp/nginx.conf`.
- **Authority:** deployment (edge), with the application declared authoritative.
- **Consumers:** every proxied request, including `POST /ingestion-batches`.
- **Duplication/conflict:** the app's 100 MiB upload bound and the JSON request bodies have no relationship to 512 MiB.
- **Scope:** deployment.
- **Sensitivity:** transport.
- **Precedence:** edge interpolation → template render → nginx; the app bound then applies.
- **Restart:** recreate (render runs at start).
- **Min/max provenance:** chosen above the app ceiling; no validator.
- **Existing tests:** 211 §6 records that the app has no early body bound; `tests/test_client_errors.py:144` tests the one existing early guard.
- **Smallest recommendation:** [proposal] keep the edge as defence in depth, add the preflight relation `edge >= effective member/upload ceiling`, and add the early app-side Content-Length bound 211 §6 proposes so the edge is not the only bound.
- **Compatibility risk:** must be derived, or it recreates the "hidden ceiling" defect at the edge.
- **Acceptance check:** with a managed member bound of 16 MiB the render shows an edge value above it; the preflight fails when the edge is below the effective member ceiling.

---

### D11 — The admission window cannot be set in the shipped topology and is not advertised

- **Concept:** `ingestion.admission.timeout_seconds`.
- **Locations:** `src/mkobi/config.py:621`; persisted at `src/mkobi/db/repositories/ingestion_batch_repo.py:78-79`; client `budgetMs: 110_000` at `frontend/src/features/upload/model/useManagedBatchController.ts:226`; **no** Compose key and **no** doc mention (`git grep` over `docker docs .env.example` → none).
- **Default / effective:** server 120 s (code default, unchangeable in Compose); client 110 s compiled.
- **Authority:** server for an existing batch; the client for persistence of effort.
- **Consumers:** upload/finalize, the browser.
- **Duplication/conflict:** 120 vs 110, no channel (211 F5, 212).
- **Scope:** batch/request.
- **Sensitivity:** public timing.
- **Precedence:** code default only.
- **Restart:** process restart if it could be set; now just rebuild.
- **Min/max provenance:** `gt=0`; `admission ≤ lifetime` (211 §8.1).
- **Existing tests:** `tests/dashboard_packages/test_batch_api.py:459-500` covers the observation window, not admissions.
- **Smallest recommendation:** [proposal] forward the key (part of D4) and advertise the effective window through the capability read (211 §5.4); then 212 derives its budget.
- **Compatibility risk:** old bundles keep 110 s.
- **Acceptance check:** with `ADMISSION_TIMEOUT_SECONDS=600` rendered and forwarded, the capability read reports 600 and the client does not abandon at 110 s.

---

### D12 — `job_timeout` 2400 s is B07-only; the shipped default remains 900 and the relationship to lifetime is unvalidated

- **Concept:** `ingestion.job.timeout_seconds`.
- **Locations:** `docker/docker-compose.yml:204`, `:318`; `b07:41`, `:72`; `src/mkobi/config.py:620`; observation window `src/mkobi/services/ingestion_batch_service.py:326-329`.
- **Default / effective:** 900 default; 2400 in the B07 overlay; rendered `2400` for both services under the overlay.
- **Authority:** `ManagedBatchSettings`; the overlay pins.
- **Consumers:** worker deadline, RQ delivery (`+60`), observation hint (`+300`), reconciler.
- **Duplication/conflict:** 1800 in the frozen manifest (historical sizing) vs 2400 in the overlay (operating amendment) vs 900 in code; the three are deliberately distinct and documented (`deployment.md:329-344`).
- **Scope:** batch.
- **Sensitivity:** public hint.
- **Precedence:** as §2; overlay wins.
- **Restart:** recreate.
- **Min/max provenance:** `gt=0` only; `job_timeout < lifetime` **not** validated (211 F7).
- **Existing tests:** `test_managed_import_env.py:104` uses 1800 as a custom value; `test_batch_publication.py` covers deadlines.
- **Smallest recommendation:** [proposal] add `job_timeout < lifetime` (211 F7); keep 900/2400/1800 distinct; make the 2460/2520/2700 derivation come from code constants rather than prose (`queue.managed.delivery_grace_seconds` is already 60, 211).
- **Compatibility risk:** any ceiling must exceed 2400.
- **Acceptance check:** `ManagedBatchSettings(job_timeout_seconds=100_000, lifetime_seconds=86_400)` is refused; the B07 render still yields 2400/2460-derived values.

---

### D13 — The `app_data` 50 GB budget is declared and unenforced

- **Concept:** `infra.app_data.budget_bytes`; `infra.app_data.minimum_free_bytes`.
- **Locations:** `docs/10-deployment/deployment.md:625-673`; manifest `29-theiss-b07-approved-bounds.json:60-65`.
- **Default / effective:** 53,687,091,200 bytes declared; no code admits against it (`git grep disk_usage|statvfs|free_space|budget_bytes` in `src/mkobi` per the doc → none).
- **Authority:** documentation/ruling DP-10-7.
- **Consumers:** operators; the future FAB-5 check.
- **Duplication/conflict:** none; a declared policy with no enforcement.
- **Scope:** deployment.
- **Sensitivity:** internal.
- **Precedence:** n/a.
- **Restart:** none.
- **Min/max provenance:** a product ruling, not a measurement.
- **Existing tests:** none.
- **Smallest recommendation:** [proposal] keep the 4 GiB live-run preflight as an operator step (documented), and record the 50 GB figure as a declared budget in the inventory (done) rather than a limit the system enforces; do not build a second admission mechanism here.
- **Compatibility risk:** none.
- **Acceptance check:** a preflight reports free space and names the 4 GiB precondition without claiming the 50 GB budget is enforced.

---

### D14 — There is no hosted CI; the only gate is `Makefile.ps1 check`, which omits the pytest suite and every config/ENV/OpenAPI check

- **Concept:** `infra.ci.hosted_pipeline`, `infra.ci.gate_members`, `infra.ci.api_inventory_generation`.
- **Locations:** `Makefile.ps1:1117-1137`; `:1114-1116`; `.github/` absent at `0182982`.
- **Default / effective:** five gate members, no pipeline, no config drift check, no ENV parity check, no TypeScript generation check.
- **Authority:** the script.
- **Consumers:** contributors.
- **Duplication/conflict:** `docs/11-guides/docker.md:914-917` says scanning is unwired; the working tree adds `scan` outside `check`.
- **Scope:** repository.
- **Sensitivity:** none.
- **Precedence:** n/a.
- **Restart:** none.
- **Min/max provenance:** n/a.
- **Existing tests:** `tests/test_config.py` asserts Makefile/compose wiring; `tests/test_managed_import_env.py` is host-native and skips without Docker.
- **Smallest recommendation:** [proposal] §7 — add one `config-check` target to `check`, generate the inventory, and assert ENV parity; coordinate membership with 210.
- **Compatibility risk:** `check` gets slower; the full suite stays out.
- **Acceptance check:** deleting one forwarded key or one inventory row makes `.\Makefile.ps1 check` fail with a message naming the concept.

---

### D15 — Root documentation is stale and contradicts the tree (README, `docker.md` internals, deployment file list)

- **Concept:** documentation drift, not a setting.
- **Locations:** `README.md:3-60` is Russian (AGENTS rule 1 requires English) and describes `nginx/`, root `docker-compose.yml` and root `Dockerfile` that do not exist; `docs/11-guides/docker.md:919-924` says the dev override sets `read_only: false` on **both** `app` and `rq-worker`, while `docker/docker-compose.override.yml:286` keeps the worker read-only on purpose; `:958-960` lists `nginx/nginx.conf` (actual: `docker/nginx/nginx.conf.template`) and omits `shared/app-role-grants.sql`.
- **Default / effective:** prose vs tree.
- **Authority:** the tree.
- **Consumers:** operators and agents.
- **Duplication/conflict:** yes.
- **Scope:** documentation.
- **Sensitivity:** none.
- **Precedence:** n/a.
- **Restart:** none.
- **Min/max provenance:** n/a.
- **Existing tests:** `tests/test_agent_entry_documentation.py` checks AGENTS/`.ai/context` paths only.
- **Smallest recommendation:** [proposal] a documentation-only task: translate/strip the README to the real layout, correct the two `docker.md` statements, and add the grants file to the file map. Not this audit.
- **Compatibility risk:** none.
- **Acceptance check:** every path named in the three passages exists; no maintained doc claims the worker is writable in dev.

---

### D16 — Two names carry one role's password, and nothing validates the role/user pairing

- **Concept:** `infra.db.superuser_password`, `infra.app.role_password`, `infra.compose.required_env_names`, `database.user`.
- **Locations:** `docker/docker-compose.yml:27` (`POSTGRES_PASSWORD=${DATABASE__PASSWORD:?}`), `:154` (`DATABASE__PASSWORD=${MKOBI_APP_PASSWORD:?}`), `:87` (`DATABASE__USER: postgres` for migrate), `:153` (`mkobi_app` for app); docs `deployment.md:132-139`, `configuration.md:305-311`.
- **Default / effective:** two secrets, two roles, one shared variable name on the runtime side.
- **Authority:** the compose mapping.
- **Consumers:** db init, migrate, app, worker.
- **Duplication/conflict:** a deliberate but trap-shaped mapping; no assertion that `app` never runs as `postgres` or that `migrate` never runs as `mkobi_app`.
- **Scope:** deployment.
- **Sensitivity:** secret (values redacted; none read).
- **Precedence:** `environment:` literals beat every env file.
- **Restart:** recreate.
- **Min/max provenance:** strength guards in `Settings` (production/staging).
- **Existing tests:** `tests/test_config.py` asserts the compose wiring in general terms (per compose mounts `docker-compose.test.yml:183-186`).
- **Smallest recommendation:** [proposal] add a rendered-config assertion that `app`/`rq-worker` use `mkobi_app` and `migrate`/`db` use `postgres`, and that the two password variables are distinct inputs. Keep the names; renaming is a breaking operator change.
- **Compatibility risk:** none for the assertion.
- **Acceptance check:** the assertion fails if `app` is given `DATABASE__USER: postgres`.

---

## 7. Preflight and CI proposals (no implementation)

### 7.1 Read-only deployment preflight

[proposal] One `Makefile.ps1` target (working name `config-check`), no new service, no registry:

1. **Inventory regeneration diff** — generate the inventory CSV from `Settings.model_fields`, `model_json_schema()` and a small static table for non-Settings constants; `--check` fails on a diff. This is the `api-inventory` pattern applied to configuration (`Makefile.ps1:364-380` is the working precedent), and it needs no live values.
2. **ENV parity** — render base, base+dev, base+test and base+B07 with synthetic required variables (`test_managed_import_env.py:174-209` already does this) and assert, for every non-secret ENV-capable field: both service blocks carry it, the default equals the owner default, or the field is in the "not forwarded" register with a reason.
3. **Cross-service agreement** — for the policy fields, assert `app == rq-worker` in every render; this is the only local proof that the API and the worker read the same values.
4. **Resource consistency** — for `db`/`rq-worker`: `mem_limit == deploy.resources.limits.memory`, `memswap >= mem`, reservation ≤ limit; for `app`/`redis`/`nginx`, assert the fixed literals are unchanged and reservations ≤ limits (extends the existing `test_managed_import_env.py` resource case to the services that its invariant deliberately excluded).
5. **Schema/policy compatibility** — after `alembic upgrade head`, read `pg_get_constraintdef` for the two member constraints and compare with the resolved `max_members` and with the persisted `expected_members` integrity rule (positivity today; no upper bound after §4). Take the expected value from the resolved setting (`ManagedBatchSettings.max_members`), not from a DTO constant: request DTOs carry no member-count maximum, and admission is enforced at `services/ingestion_batch_service.py:339` against the resolved setting. This is the check that would have caught D1/D5 before shipping. What it does not prove is request-shape agreement with a client, which source text cannot establish.
6. **Edge and worker derived bounds** — D8/D9/D10 relations from §5.2.
7. **Timeout/lease relations** — evaluate the `coherent_limits` relations plus `job_timeout < lifetime` and the advertised window (`job_timeout + 300`, `OBSERVATION_SETTLEMENT_ALLOWANCE_SECONDS`) from the effective settings, not from prose.

**Local versus rendered versus runtime, stated plainly** [proposal]:

- local startup proves settings validity, coherence, and (with the new query) DB representability for **that** process/database;
- rendered Compose proves what both services *will* receive and that resources are internally consistent — it does not prove the kernel applied them;
- runtime evidence (`docker inspect`, a read of `Settings().managed_batch` in each container, `SHOW max_connections`) is the only proof of the deployed truth, and it remains operator-run;
- copied source text proves none of the cross-service claims.

### 7.2 Small, justified gate additions (mapped to 207–210)

| Check | Where | Owner boundary |
| --- | --- | --- |
| Generated config inventory + `--check` | new target added to `check` | 213 proposes; **210 owns `check` membership** |
| ENV parity + rendered capacity diff | host-native pytest, invoked by the target | 213 proposes; do not duplicate 208's scanner |
| OpenAPI → TypeScript generation and diff | new generator + `--check` | 211 §10.2 defines the scope; 212 consumes; 210 wires |
| Route inventory drift | existing `api-inventory -Check` | unchanged; reuse as the pattern |
| Scoped hardcoding guard | a test keyed on concept ids (not a numeric ban) | 213 proposes; exceptions: frozen B07 overlay/manifest, original migration, fixtures, docs examples |
| Dependency/image scanning | `scan` target + `.ai/tools/run_dependency_scan.py` | **208/210 own; do not touch or re-implement** |
| Release/CI gate wiring, Renovate | task 210 / 209 | out of scope |

Sequencing note: `Makefile.ps1` is already modified in the working tree by the dependency batch. Any `check` change must be made once, by 210, after the config target exists — otherwise the two batches will conflict in the same function.

### 7.3 Tests that override settings across services and docs (existing evidence to extend)

[observation] `tests/test_managed_import_env.py` is the only cross-service rendered parity test (9 managed keys + 6 resource variables; asserts `app == rq-worker`, base == base+dev, isolation, resource identity, frozen hashes; `:382-387` asserts `MAX_MEMBERS=80` is refused). `tests/test_config.py` covers settings precedence and the compose/Makefile wiring. `tests/dashboard_packages/test_batch_api.py` lowers `max_members` and asserts a problem+json refusal with no durable row. `tests/dashboard_packages/test_batch_preparation.py` exercises every budget. `tests/test_migration_index_policy.py` reads a maintained doc as a source contract — the pattern to copy for the capacity guide. 211's inventory owns the complete list; this task adds no test.

---

## 8. Non-blocking observations (reported, not fixed)

1. `Continue` (root) is a 0-byte tracked file; it is accounted for as `reviewed_no_policy`. Per the dead-code policy the recommendation is "investigate purpose", never "delete". [observation]
2. `.ai/research` and `.ai/researches` both exist; both are historical and excluded. [observation]
3. The B07 manifest records `compose_project: "mkobi-b07"` (`.ai/plans/codex/29-theiss-b07-approved-bounds.json:16`) while the documented invocation and the rest of the guide use `-p mkobi` (`deployment.md:321`). The overlay declares no `name:`, so the project is invocation-dependent; recording the difference avoids a future false "same project" claim. [observation]
4. `data/seed_test_media_dash.py:15-23` uses `print()` (AGENTS rule 12). It is a developer CLI wrapper; report only. [observation]
5. `docker/.env.example` and `docker/.env.development` are byte-identical except for two comment lines and neither contains the capacity block that `.env.example` and `docker/.env.production` carry — a template drift that the existing template test does not check (it parses the root and production templates only, `test_managed_import_env.py:420-427`). [observation]
6. `docker/docker-compose.yml:412-413` renders the edge ceiling from `${NGINX_CLIENT_MAX_BODY_SIZE:-512m}` while `docker/.env.production` does not mention the name at all; an operator cannot discover it from the template. [observation]

---

## 9. Confidence, limits, and things deliberately not done

- **HIGH** for every `path:line` claim, both rendered values, the ledger count, the composed precedence and the classification of each concept.
- **MEDIUM** for the operational consequence of D8 (worker OOM): the two bounds are read and unreconciled; no such configuration was executed.
- **MEDIUM/LOW** for live-deployment statements: no container was run. Rendered values are evidence of what Compose *would* pass, not of what a running stack *has*.
- **Not done:** no `docker up/down/build/pull`, no database connection or write, no `.env`/secret read, no import of the application under a real `.env`, no edits to `src/`, `tests/`, `frontend/`, `alembic/`, `docker/`, `docs/`, `Makefile.ps1` or any tracked file, no staging/revert/commit, and the task file was not moved to `done/`.
- `frontend/` line anchors (`managedBatchState.ts:40`, `useManagedBatchController.ts:226`) are cited from 211 §4.1/§5.1 and the verified batch triage, not re-read here; `frontend/` belongs to 212.
- **Deliverables created:** only the three files named at the top, plus scratch in `.ai/tmp/213/` (`synthetic*.env`, `rendered-*.json` with synthetic credentials, probe scripts, builder scripts). None is tracked; `.gitignore:259` ignores `.ai/tmp/*`.

---

## 10. Handback

`AUDIT_COMPLETE`.

- Ledger: `.ai/research/configuration/213-deployment-file-ledger.csv` — **688** rows (78 with policy, 27 without, 583 excluded with reasons).
- Inventory: `.ai/research/configuration/213-deployment-configuration-inventory.csv` — **80** concepts (infrastructure 52, internal_constant 14, derived 12, secret 2).
- Report: this file.
- Verified at `018298216f4f6ae0d8c04792b182c47ae0e5b5ce`; this report is carried at commit `b26a8296`, by which point the dependency-scan batch had been committed (`Makefile.ps1` clean; `run_dependency_scan.py` and `test_dependency_scan.py` tracked). None of those paths was read as evidence for a policy claim and none changed this denominator.
- `max_members` effective value: **64** in dev and in production by default (base default survives the dev map merge), **35** whenever the frozen B07 overlay is last, the test stack and host-native runs fall back to 64; any operator value 1–64 is honoured, and `>64` is refused at `Settings()` before the DTO or DB is reached.
- Concepts coined under `infra.*`: `infra.configuration.policy_standard`, `infra.ci.hosted_pipeline`, `infra.ci.gate_members`, `infra.ci.api_inventory_generation`, `infra.ci.tools_service`, `infra.compose.project_name`, `infra.compose.env_file`, `infra.compose.image_tag`, `infra.compose.migrate_service`, `infra.compose.required_env_names`, `infra.compose.managed_batch.<field>` (9 projections), `infra.compose.upload_max_file_size_mb`, `infra.build.uv_version`, `infra.build.debian_mirror`, `infra.build.python_requires`, `infra.build.context_secret_exclusion`, `infra.quality.coverage_fail_under`, `infra.private.env_files_ignored`, `infra.migration.script_location`, `infra.migration.advisory_lock`, `infra.migration.revision_head`, `infra.migration.index_build_policy`, `infra.db.*`, `infra.test.*`, `infra.app.*`, `infra.worker.*`, `infra.redis.*`, `infra.nginx.*`, `infra.uvicorn.forwarded_allow_ips`, `infra.app_data.*`, `infra.database.app_role`, `infra.postgres.max_connections`, `infra.db.pool_reachable_connections`.
- Top findings: D1 (`config.py:610` + `models/ingestion_batch.py:459` + `db/models/ingestion_batch.py:88,153` + `000000000002:75-77,152-154`), D2 (`docker-compose.yml:196,310` + `le=64`), D4 (13 managed + 22 documented keys absent from Compose), D5/D6 (DB duplicate; `alembic check` cannot see CHECKs), D7 (unconfigured `max_connections` vs 125 reachable), D8/D9/D10 (memory/tmpfs/edge hidden bounds), D14 (no hosted CI; `check` omits pytest and every config drift check).
- Blockers: none. Two premises are **not** verifiable read-only and are marked accordingly: the deployed PostgreSQL `max_connections` (no server access) and whether a live stack's kernel limits match the rendered ones (no container run).
