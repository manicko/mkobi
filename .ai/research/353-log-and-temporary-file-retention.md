# Task 353 — Log sinks and temporary-file retention: measured inventory and cumulative budget

**Task:** `.ai/tasks/todo/353-audit-log-and-temporary-file-retention.yaml` (research gate, plan 93 finding `THF-10`, milestone `TRR-02`)
**Executor:** Researcher (DeepSeek V4.1 Flash) · **Verification owner:** Codex (361)
**HEAD:** `d4ea8b2f` (`docs(evidence): record the 347/356 batch validation (TRR-02)`), worktree `C:\py_dev\mkobi\.worktrees\kind-meadow`, tree clean
**Date:** 2026-12-10
**Consumers:** 354 (implementation), 361 (independent verification)
**Read-only:** no source, test, task, plan, product document or compose file was modified. Nothing was committed. Scratch (if any) belongs under `.ai/tmp/353/`; no other file was written.

> **Verdict: `go-with-changes`**
> The requirement is implementable without a new sink, table, lock or sweeper, and without touching the existing residence guarantees — but **not** with the file set 354 currently names and **not** by inventing a new byte figure. Three findings are binding: (1) the ruled `50 GiB` artefact-and-log budget already exists as a *declared, unenforced* number (`DP-10-7` / `DP-11-H`) and is the only defensible aggregate default; (2) the bound is an **admission + eligible-reclamation** bound, made strict by a shared lock-protected byte counter plus a reservation derived from committed `PREPARING` rows, with one named transient (`W × max_intermediate_bytes`) for preparation that crashed before its charge; (3) the largest unbounded sink in the shipped topology is **not** in the repository at all — container stdout has no `logging:` declaration in any of the five compose files, so retention is a daemon-wide default (`json-file` = unlimited). 354 must add the compose bound, the enforcement primitive and its three preflight call sites it currently omits (§7).

---

## 0. Summary

Six independently verifiable facts define the problem at `d4ea8b2f`:

1. **The app's own sinks are bounded; the container's are not.** The optional `RotatingFileHandler` rotates at `10 MiB × 5` and is set by **no** compose service (352 removed it). Managed staging is reclaimed at terminal+`COMPLETED` by the reconciler. But **none of the five compose files declares `logging:`**, so every service's stdout — including the `managed_batch_stage` records 352 shipped — is retained by the daemon's logging driver, which is outside the repository's control (`json-file` default `max-size=-1`, i.e. unlimited; this host runs `local`, default `20 MiB × 5 = 100 MB` per container).
2. **Retention is age-bounded; nothing bounds the total.** `docs/03-processing/file-cleanup.md` states this explicitly and defers the ceiling to plan 10 `C06-04`; `docs/10-deployment/deployment.md` states the `50 GiB` figure is "declared, not enforced: no code sums `app_data` against it". THF-10 is the ruling that closes that gap on the app side.
3. **The evictable set is almost empty by construction.** A managed namespace is only reachable after `terminal + cleanup_status COMPLETED + lease grace + per-batch namespace lock` — which is exactly when the reconciler already deletes it. A legacy file has **no** liveness proof at all (`cleanup_stale_temp_files` cannot tell a live upload from an abandoned one), so its age threshold is its only protection. Therefore an aggregate bound cannot free space faster than those two mechanisms already do; it can only refuse work and force an **already eligible** sweep to run.
4. **Two physical stores, two owners.** `app_data` = retained artefacts + optional file log (this report's budget). `postgres_data` = operational history (`processing_logs` 90 days, `ingestion_batches`/members forever). `redis_data`, tmpfs mounts and the daemon log store are three further external stores (§2.3).
5. **Measurement is already possible and cheap enough, and the bound can be strict.** Enforcement reads a single shared byte counter kept beside the existing volume lock (`<UPLOAD__TEMP_DIR>/.staged_bytes`, charged by every writer that already holds that lock) plus a reservation derived from durable state (`PREPARING` batch rows × the per-batch attempt ceiling). A bounded `os.scandir` walk is the **correcting authority** at startup and on every reconciler tick; it is never on the admission path. The refusal, the lock and the retryable problem all exist (`utils/staging_capacity.py`). Nothing has to be invented for backpressure — only wired, and no new table, sink or sweeper is needed.
6. **Local measurement at this revision:** the host platformdirs staging root is **empty (0 files)**; the dev Docker `app_data` volume is **16 384 bytes** (three empty directories); there are **no server-side export files** (exports are browser-side). The 50 GiB default is therefore headroom, not a measured need — see §5.

Recommendation: **enforce the ruled 50 GiB as one configurable combined budget over the managed staging + optional file-log roots**, decided in the existing preflight under the existing volume lock against a **shared, lock-protected byte counter plus a durable preparation reservation**, with the existing retryable refusal, oldest-first **eligible-only** reclamation, one named transient (`W × max_intermediate_bytes`) and the accounting published on the existing `capacity` sub-record. Rejected alternatives in §6.

---

## 1. Scope and method

Read in full at `d4ea8b2f`: `src/mkobi/core/logging_config.py`, `src/mkobi/services/file_cleanup.py`, `src/mkobi/utils/batch_staging.py`, `src/mkobi/utils/staging_capacity.py`, `src/mkobi/api/multipart_spool_slots.py`, `src/mkobi/core/request_body_admission.py`, `src/mkobi/config.py` (upload/managed-batch/logging/cleanup groups), `src/mkobi/db/starter.py` (`startup`, `cleanup_old_logs`), `src/mkobi/services/ingestion_batch_reconciliation.py`, `src/mkobi/workers/data_worker.py` (sweep loop), `src/mkobi/app.py` (health projection), `src/mkobi/db/repositories/ingestion_batch_repo.py` (`cleanup_candidates`, `claim_cleanup`), `src/mkobi/db/models/processing_logs.py`, `src/mkobi/db/models/access.py`, `docker/docker-compose.yml`, `docker-compose.override.yml`, `docker-compose.b07.override.yml`, `Dockerfile` (`mkdir /app/data/...`), `docs/03-processing/file-cleanup.md`, `docs/06-backend/logging.md`, `docs/06-backend/configuration.md`, `docs/06-backend/configuration-management-standard.md`, `docs/10-deployment/deployment.md`, `docs/05-health/health-api.md`, `tests/conftest.py`.

External sources were used only for two protocol facts, both quoted in §10: Docker's `local` and `json-file` driver defaults, and Python's `tempfile` unlink semantics.

Where a volume could be measured it was measured (§8). Where it could not (container stdout store, production volumes), the ceiling is derived from code or from the driver's documented default and **labelled as derived**.

---

## 2. Measured inventory of repository-managed log and temporary sinks

### 2.1 The sink table

| # | Sink | Root / owner | Active artefacts | Lifetime | Current volume at `d4ea8b2f` | Current bound | Collection | Cleanup |
|---|---|---|---|---|---|---|---|---|
| S1 | API stdout | process stdout → container log store; `core/logging_config.py` (`console` handler, `STDOUT_STREAM`) | One JSON object per record; includes every `managed_batch_stage` event (352) and `uvicorn.access` | Container lifetime; the store outlives restarts until rotated/removed | **Derived** (unmeasured): `local` driver default `20 MiB × 5` = **100 MB/container** when the daemon uses `local` (this host); `json-file` default `max-size=-1` = **unlimited** on a stock daemon | **None in the repository** — no `logging:` in any compose file | Docker daemon | Daemon |
| S2 | RQ-worker stdout | same, `rq_worker_wrapper.setup_logging` | Same shape, plus RQ/worker records | as S1 | as S1 | as S1 | Docker daemon | Daemon |
| S3 | `migrate` stdout/stderr | `alembic/env.py` opt-in `MKOBI_MIGRATE_STRUCTURED_LOGGING`, stderr JSON, `service="migrate"`; **no file handler** (`setup_migrator_logging` passes `log_file=None`) | One record per migration event; one-shot container | Until the container is removed (`restart: "no"`) | Small; bounded by migration count | as S1 | Docker daemon | Daemon |
| S4 | `queue-metrics` stdout | `mkobi.queue_exporter`, `service="mkobi"` | One line per scrape/health | Container lifetime | as S1 | as S1 | Docker daemon | Daemon |
| S5 | `nginx` access/error | nginx `access_log`/`error_log` to `/dev/stdout`,`/dev/stderr`; `read_only: true`, no `/var/log/nginx` tmpfs | Access + error lines | Container lifetime | as S1 | as S1 | Docker daemon | Daemon |
| S6 | `db` / `redis` stdout | stock images | Postgres/Redis startup and operator records | Container lifetime | as S1 | as S1 | Docker daemon | Daemon |
| S7 | Optional rotating file log | operator-set `LOGGING__LOG_FILE`; `logging.handlers.RotatingFileHandler`; must live on a writable path (only `/app/data` in production) | JSON lines (or plain) per record | `10 MiB × (5+1)` per writer | **0 by default** — no service sets the key (`docker-compose.yml:232-236`, `docker-compose.override.yml:201,291-294`) | 10 MiB/file, 5 backups (hardcoded in `build_logging_config`) | Handler | Rotation |
| S8 | Managed staging — originals | `<UPLOAD__TEMP_DIR>/batches/<uuid>/originals/<member_id>.<ext>` (`BatchStaging.root`, `models/ingestion_batch.py:263`) on `app_data` | Compressed admitted member files | Admission → durable cleanup `COMPLETED` | **0** (dev volume empty) | Per member 100 MiB; per batch `max_total_compressed_bytes` 512 MiB | Reconciler `cleanup` | `cleanup_pass` whole-namespace, idempotent |
| S9 | Managed staging — generations | `<root>/generations/<gen>/<token>/<uuid>.parquet` (`package_batch.py:557`, `generation_reference`) | Per-attempt aggregate parquet parts, chunked | Same as S8; **accumulates per attempt** (no per-attempt deletion found) | **0** | `max_intermediate_bytes` 128 MiB per attempt; `max_attempts` 3 ⇒ ≤ 384 MiB residual | Reconciler `cleanup` | as S8 |
| S10 | Batch lock metadata | `<root>/batch_locks/<uuid>.lock` + `batch_locks/stripes/NN.lock` | 1-byte files | Per-batch until retirement; stripes **permanent** | 0 dirs yet; bounded by design | `LOCATOR_STRIPE_COUNT` = 64 permanent files; per-batch ≤ 1 file | n/a | `retire_lock` + bounded historical pass |
| S11 | Volume lock file | `<root>/.staging_volume.lock` | 1 byte | Permanent | 1 byte (absent until first admission) | 1 file | n/a | never removed (documented) |
| S12 | Legacy staging | `<UPLOAD__TEMP_DIR>/users/<user_uuid>/upload_<uuid4>.csv[.gz]` and flat `<UPLOAD__TEMP_DIR>/*.csv*` (`api/routes/upload.py:289`, `services/file_processing.py:333`) | Accepted/streaming CSV uploads | Terminal job unlink; else age sweep | **0** (host root empty; dev volume empty) | Per file `UPLOAD__MAX_FILE_SIZE_MB` 100 MiB; **no cumulative bound** | `cleanup_stale_temp_files` (fs walk) | Age (`STALE_FILE_THRESHOLD_HOURS` 24 h) |
| S13 | Parser spool | `/run/mkobi-upload-spool` tmpfs, `TMPDIR` (app only); B07 overlay redirects to `/app/data/tmp_uploads` | Starlette `SpooledTemporaryFile` parts > 1 MiB | Request lifetime; POSIX unlink-on-create (see below) | **0** at rest | tmpfs `256 MiB`; declared `UPLOAD__SPOOL_CAPACITY_BYTES` 256 MiB; 2 slots × 101 MiB = 202 MiB required | n/a | Kernel/tmpfs; process exit |
| S14 | Worker `/tmp` | `rq-worker` tmpfs `rw,size=128m` | Nothing the code creates (`tempfile` has **no** call site in `src/`); Python/Polars scratch | Container restart | 0 | 128 MiB tmpfs | n/a | tmpfs reset |
| S15 | `queue-metrics` `/tmp` | tmpfs `rw,size=16m`; `UPLOAD__TEMP_DIR=/tmp/mkobi-queue-metrics` because `Settings` creates the dir | Empty directory only | Container restart | 0 | 16 MiB tmpfs | n/a | tmpfs reset |
| S16 | Server-side exports | **none** | — | — | 0 | n/a | n/a | n/a |
| S17 | Processing history | `processing_logs` on `postgres_data` | Rows (`message`/`detail` ≤ 1000 chars) | 90 days (`LOGS_RETENTION_DAYS`) | Not measured (DB volume, out of scope) | 90-day window; **purge runs only at process startup** (`starter.py:298`) | SQL | `DatabaseStarter.cleanup_old_logs` |
| S18 | Managed batch history | `ingestion_batches` + `ingestion_batch_members` on `postgres_data` | One batch row + N member rows per batch | **Forever** — `cleanup_candidates` reclaims files only; no row delete exists | Not measured | **None** | n/a | none |
| S19 | Brokered job records | `redis_data` | RQ job hashes, registries, lease | Library TTLs (`result_ttl`/`failure_ttl` are not passed by `core/task_queue.py`) | Not measured | Library defaults (MEDIUM confidence) | n/a | Redis TTL / eviction |
| S20 | `/app/data/uploads`, `/app/data/logs` | created by `docker/Dockerfile:154,176,218` | **Nothing** — no code writes them | — | 0 (present, empty) | none | n/a | n/a |
| S21 | Staged-byte counter (new, 354) | `<UPLOAD__TEMP_DIR>/.staged_bytes`, owned by `utils/staging_capacity.py` | One decimal line (≤ 32 B) holding the charged retained bytes | Process lifetime; rewritten atomically under the volume lock | absent today; 0 once created | 32 B | `volume_lock` read/write | rewritten from the filesystem at startup and on every tick |

### 2.2 Detail that changes the design

**S1–S6 — the real unbounded sink is the container log store.** `grep` over `docker/` finds `logging` only in comments; there is no `logging:` key, no `max-size`, no `max-file` in `docker-compose.yml`, `.override.yml`, `.b07.override.yml`, `.test.yml` or `.parity.yml`. The `docker inspect` of a running service reports `{"Type":"local","Config":{}}` — i.e. the daemon default with **no per-container options**. Docker documents `local` as `20m × 5 = 100 MB` per container and `json-file` as `max-size=-1` (unlimited) with `max-file=1` (§10). So the retained volume of S1–S6 is a property of the host, not of this repository, and on a stock daemon it is unbounded. The `managed_batch_stage` volume 352 shipped is small per batch (≤ 16 records + ≤ N `member_uploaded` for an 11-file batch; `docs/06-backend/logging.md:256-272`), so the risk is *time*, not per-event size.

**S7 — the file handler is sound per writer and unsafe per file.** `build_logging_config` hardcodes `maxBytes = 10*1024*1024` and `backupCount = 5`, attaches the redaction filter, and `setup_logging` creates the parent directory. Two hazards remain, both already documented (`docs/06-backend/logging.md:287-298`): (a) **same-file multi-process** — `app` and `rq-worker` writing one path interleave rotations and can lose records or grow past the nominal ceiling; (b) `migrate` deliberately never installs a handler, so a migration run contributes nothing to the file and nothing to its rotation. The setting is unset everywhere today, so the default ceiling is **0**.

**S8–S10 — managed staging is already correctly owned.** `cleanup_pass` walks exactly `originals/` (depth 1 files) and `generations/<digit>/<uuid>/<file>` and **refuses any other shape** with `VALIDATION_ERROR`; it is bounded by `cleanup_entries_per_pass` (200) and `cleanup_pass_seconds` (5), and it runs under the per-batch `namespace_lock` with a lease-renewal `check_live()` before every unlink. That is the only sanctioned deleter of a namespace and must stay so.

**S11 — the volume lock file is deliberately permanent** and is the anchor of the cross-process capacity decision; it must never be considered reclaimable.

**S12 — legacy staging has no liveness proof.** The file sweep globs `*.csv*` once per base, uses `st_mtime`, and never reads `processing_logs`; §"What the Sweep Cannot Reach" of `docs/03-processing/file-cleanup.md` says so plainly. Consequence for this design: **no byte pressure may shorten `STALE_FILE_THRESHOLD_HOURS`.**

**S13 — the spool is self-clearing on POSIX.** Starlette uses `SpooledTemporaryFile(max_size=1 MiB)` (verified in the installed `starlette/formparsers.py:147,230`), which rolls over to `tempfile.TemporaryFile`. Python documents that "under Unix, the directory entry for the file is either not created at all or is removed immediately after the file is created" (§10). So a spooled part is **not** a named leftover on Linux and is released on process exit; on Windows (`NamedTemporaryFile` alias) a hard kill can leave a named file in `%TEMP%`. Two consequences: (i) a directory walk cannot see in-flight spool bytes — the free-space probe can; (ii) under the **B07 overlay** `TMPDIR=/app/data/tmp_uploads` on the disk-backed volume, spool bytes are real `app_data` occupancy but remain invisible to both the `*.csv*` sweep (wrong name) and the `staged_bytes` walk (no directory entry). The `202 MiB` parser envelope is therefore covered by the **reserve**, not the budget, and the arithmetic in §4.3 must say so.

**S14/S15 — the tmpfs mounts hold no application artefacts.** No `tempfile`, `mkdtemp` or `TemporaryDirectory` call exists in `src/`; the worker `/tmp` exists so `gettempdir()` has a writable candidate under `read_only`, and `queue-metrics` `/tmp` only because `UploadSettings.__init__` materialises `UPLOAD__TEMP_DIR`.

**S16 — exports are client-side.** No `savefig`, `to_excel`, `BytesIO`-to-file or export route exists under `src/mkobi/api`; the SPA builds PDF/PNG in the browser (`frontend/src/pdfmake.d.ts`, `features/dashboards/inspection/pdf/**`), whose tests write only to their own temp directories. There is **no server-side export sink** to bound.

**S17 — the 90-day purge is startup-only.** `DatabaseStarter.cleanup_old_logs` runs once from `startup()`; a process that lives for months never purges. The indexes `idx_processing_logs_status_finished_at` and `idx_processing_logs_status_started_at` exist, so the predicate is index-assisted, but the statement is unchunked.

**S18 — batch history is unbounded and out of scope here.** `cleanup_candidates` selects terminal rows whose `cleanup_status != COMPLETED` and `finish_cleanup` only writes `cleanup_status`; no `DELETE` on `ingestion_batches`/`ingestion_batch_members` exists anywhere. This is DB-volume growth, not an artefact/log growth, and 354's out-of-scope line ("No pruning outside the approved managed roots") forbids touching it. Named here as an unanswered owner question (§7.6), not as 354 work.

**S20 — two vestigial directories.** `Dockerfile` creates `/app/data/uploads` and `/app/data/logs`; no code writes either (legacy uploads go to `tmp_uploads`; the file handler is unset). They hold 0 bytes and only confuse an operator inspecting the volume. Safe to remove from the image; not required by 354.

**S21 — a 32-byte counter, not a ledger.** The counter is bookkeeping for the aggregate bound, kept in the root the volume lock already protects. Its name must not match the `*.csv*` sweep and it must be skipped explicitly by the accounting walk (which already skips `batch_locks/` and `.staging_volume.lock`). A missing, torn or unparsable value is never a failure: the reader discards it and re-measures the roots under the same lock, then rewrites it.

### 2.3 External sinks and host resources outside the app's direct control

| External sink | Owner | Why the app cannot bound it | Where it is documented |
|---|---|---|---|
| Container stdout/stderr store for `app`, `rq-worker`, `migrate`, `queue-metrics`, `nginx`, `db`, `redis` | Docker daemon (`daemon.json` / Desktop settings) | No `logging:` in any compose file; the daemon default decides retention | This report §2.1; needs `docker/docker-compose.yml` change (§7) |
| Physical backing store of `app_data`, `postgres_data`, `redis_data` | host filesystem / Docker Desktop VM | Only the reserve is enforced against free space; the volume size is plan 10 `C06-04` | `docs/10-deployment/deployment.md:835-850,1213-1281` |
| Kernel tmpfs memory (`spool 256 MiB`, worker `/tmp 128 MiB`, `queue-metrics /tmp 16 MiB`, nginx `/tmp`, `/var/cache/nginx`, `/var/run`) | kernel, charged to the container cgroup | The app checks the *declared* capacity, never the mount's `size=` | `docs/10-deployment/deployment.md:852-899` |
| PostgreSQL WAL, autovacuum, toast growth | `db` container | Application retention touches rows only | Schema/WAL docs; not THF-10 |
| Redis persistence (RDB/AOF) | `redis` container | RQ TTLs, not the app | `docs/11-guides/*` |
| Host dev staging root `%LOCALAPPDATA%\ZOO\mkobi\tmp_uploads` | Windows host (platformdirs default) | Only used when running outside Compose | `config.py:1051` |
| nginx edge body allowance (`512m`) | `nginx` service | Pre-parse ceiling is plan 10's | `deployment.md:891-899` |

---

## 3. Deployment matrix

| Form | Services writing files / stdout | `logging:` declared? | Spool | Worker `/tmp` | `app_data` policy | Budget relevance |
|---|---|---|---|---|---|---|
| Base production (`docker-compose.yml`, profile `production`) | `migrate`, `app`, `rq-worker`, `queue-metrics`, `nginx`, `db`, `redis` | **No** | tmpfs 256 MiB at `/run/mkobi-upload-spool`, `TMPDIR` there | tmpfs 128 MiB | 50 GiB **declared**, not enforced; reserve 4 GiB enforced | The budget's primary target |
| Dev override (`docker-compose.override.yml`) | `app` (`read_only: false`), `rq-worker`, `migrate`, plus `frontend`, `tools`, `redis`, `db` | **No** | inherited (tmpfs) | tmpfs 128 MiB | same volume | `LOGGING__LOG_FILE=""` explicitly (strips to `LOGGING__LOG`, skipped) ⇒ no file log |
| B07 overlay (`docker-compose.b07.override.yml`) | `app`, `rq-worker` (+ inherited) | **No** | `TMPDIR=/app/data/tmp_uploads` **on the disk volume**; declared capacity 50 GiB | inherited 128 MiB | same volume | Per-batch ceiling grows to 6.375 GiB, preparation reservation to 6 GiB (§4.3) |
| Test (`docker-compose.test.yml`) | `test-app`, `test-migrate` | No | n/a | n/a | run-scoped temp root on the test volume | conftest sets the reserve to `0`; the budget must be settable to `0` the same way |
| Parity (`docker-compose.parity.yml`) | test cluster on tmpfs | No | n/a | n/a | n/a | test lane only |

Every form inherits the daemon's log driver because none overrides it; adding `logging:` to the **base** covers `migrate`, `app`, `rq-worker`, `queue-metrics`, `nginx`, `db`, `redis`; the dev `frontend` service is defined only in the override and needs its own block.

---

## 4. Cumulative accounting design

### 4.1 Scope and precedence

One combined budget covers the **retained bytes the application itself writes to the shared artefact volume**, and nothing else:

**Inside the enforced budget (all under `<UPLOAD__TEMP_DIR>`, i.e. `app_data` in the shipped topology):**

1. `batches/` — S8 + S9, counted through the shared byte counter and corrected by the recursive walk (originals, generations).
2. `users/<uuid>/*.csv*` and flat `<UPLOAD__TEMP_DIR>/*.csv*` — S12.
3. The optional rotating file-log **family** — S7 — **only when its resolved path is inside that root**. In the shipped topology `/app/data` is the only writable path, so this is the normal case; a file log mounted anywhere else is an *external* sink with its own rotation ceiling and is explicitly **not** counted (it is not the `L` term of §4.5).

**Outside the budget, as separate hard bounds or external stores:**

| Outside | Reason | Its own bound |
|---|---|---|
| Parser spool (S13) | memory-backed in base; unnamed on POSIX; bounded by slots | 256 MiB tmpfs + 2 slots × 101 MiB declared |
| Worker `/tmp`, `queue-metrics` `/tmp` (S14/S15) | memory-backed, no app artefacts | 128 MiB / 16 MiB tmpfs |
| `processing_logs`, `ingestion_batches` (S17/S18) | **different volume** (`postgres_data`) and a different lifecycle (rows, not files) | 90 days / none |
| `redis_data` (S19) | broker, library TTLs | RQ defaults |
| Container stdout (S1–S6) | daemon-owned | compose `logging:` after 354 |
| `batch_locks/` (S10/S11) | 64 permanent stripes + ≤ 1 byte per batch; reclaiming them is a lock-lifecycle decision, not a storage decision | design-bounded |

**Why the DB is not `app_data`:** `processing_logs` lives in `postgres_data` (`/var/lib/postgresql`), not under `/app/data`. A file-walk budget over `app_data` can never see it, and `LOGS_RETENTION_DAYS` is the correct and only lever there. Conflating the two would either double-count or promise a bound on a store the sweep cannot reach. `ingestion_batches` is in the same store and is retained by design (S18).

### 4.2 Typed settings

Following `docs/06-backend/configuration-management-standard.md`: operational configuration with ENV, finite defaults and validated ranges; derived values beside their inputs; no secret exposure; no competing policy literal.

| ENV key | Field | Unit | Default | Valid range / validation | Restart | Consumers |
|---|---|---|---|---|---|---|
| `UPLOAD__DATA_VOLUME_BUDGET_BYTES` | `upload.data_volume_budget_bytes` | bytes | `53687091200` (50 GiB — the ruled `DP-10-7` / `DP-11-H` figure, `deployment.md:1213-1281`) | `ge=0`; `0` disables the budget and leaves the free-space reserve; **`> 0` in production and staging**, extending `Settings.validate_guarded_data_volume_reserve` (`config.py:2499-2522`) with the same tier predicate; when positive, **`>= upload.per_batch_ceiling_bytes`** (one active batch must fit, else the bound deadlocks against its own protection) — exact expression and refusal message in §4.3 | service | `utils/staging_capacity.py`, `services/file_cleanup.py`, `services/ingestion_batch_reconciliation.py` |
| `LOGGING__FILE_MAX_BYTES` | `logging.file_max_bytes` | bytes | `10485760` (today's literal) | `>= 1048576` | service | `core/logging_config.py` |
| `LOGGING__FILE_BACKUP_COUNT` | `logging.file_backup_count` | files | `5` (today's literal) | `1..50` | service | `core/logging_config.py` |

**Derived (no override):**

- `logging.file_retention_bytes = file_max_bytes × (file_backup_count + 1)` → **62 914 560 B (60 MiB)** at the defaults. Published in the catalog's `derived` section, not as a field.
- `upload.per_batch_ceiling_bytes = managed_batch.max_total_compressed_bytes + managed_batch.max_attempts × managed_batch.max_intermediate_bytes` → **939 524 096 B (896 MiB)** at the defaults, **≈ 6.85 GB (6.375 GiB)** under B07. Used by the budget validator and by the preparation reservation; never a second hand-typed ceiling.
- `upload.budget_enabled = data_volume_budget_bytes > 0`.

**Internal technical constants (no ENV; module-owned, documented rationale):**

| Constant | Owner | Value | Rationale |
|---|---|---|---|
| `STAGED_COUNTER_FILE_NAME` | `utils/staging_capacity.py` | `".staged_bytes"` | The shared counter's name. It must not match `*.csv*`, and the accounting walk skips it explicitly, exactly as it skips `.staging_volume.lock`. |
| `EVICTION_LOW_WATERMARK_FRACTION` | `services/file_cleanup.py` | `0.10` | Hysteresis: once over budget, reclaim until `usage <= budget × (1 − 0.10)`, so consecutive ticks do not thrash. |
| `PROCESSING_LOG_RETENTION_INTERVAL_SECONDS` | `workers/data_worker.py` | `86400` | The 90-day purge is moved onto the tick but must not run every 5 minutes against a growing table. |

**Deliberately not settings:** the 10 MiB/5 shape stays the *default* (no behavioural change for an operator who sets nothing); the spool sizes, tmpfs sizes, reserve, `STALE_FILE_THRESHOLD_HOURS` and `LOGS_RETENTION_DAYS` keep their current owners and meanings; the compose log-driver figures are deployment constants (§7.4), not Python settings.

**Precedence, stated once:** `data_volume_budget_bytes` bounds *retained* bytes; `data_volume_reserve_bytes` bounds *remaining free space*; each is checked independently, and a write must satisfy both. Neither may re-interpret the other. `0` on either disables only that one.

### 4.3 The arithmetic that makes the aggregate defensible

**The per-batch ceiling is additive over attempts, because generations accumulate.** `generation_reference` writes into `generations/<generation>/<token>/` and nothing deletes a generation directory when an execution is superseded: `claim_execution` and `revoke_and_redeliver` reset member rows and invalidate prepared outputs, but the parquet parts stay on disk until the terminal `cleanup_pass`. A batch that exhausts `max_attempts` therefore holds up to `max_attempts` attempt footprints at once. The ceiling must include all of them.

**The validator expression (exact):**

```
upload.per_batch_ceiling_bytes =
      managed_batch.max_total_compressed_bytes
    + managed_batch.max_attempts * managed_batch.max_intermediate_bytes

Settings.validate_upload_budget_covers_one_batch:
    if upload.data_volume_budget_bytes == 0: return            # disabled
    if upload.data_volume_budget_bytes < upload.per_batch_ceiling_bytes:
        raise ValueError(
            "UPLOAD__DATA_VOLUME_BUDGET_BYTES must be at least "
            f"{per_batch_ceiling} bytes or 0 to disable the budget: a single "
            "managed batch can retain "
            f"{max_total_compressed_bytes} bytes of originals plus "
            f"{max_attempts} attempts x {max_intermediate_bytes} bytes of "
            f"intermediate generations, but the configured budget is "
            f"{data_volume_budget_bytes} bytes"
        )
```

At the defaults that is `536 870 912 + 3 × 134 217 728 = 939 524 096 B (896 MiB)`, so the default budget of `53 687 091 200 B (50 GiB)` clears it by a factor of **57.1**. Under B07 it is `402 653 184 + 3 × 2 147 483 648 = 6 845 104 128 B (6.375 GiB)`, so the same 50 GiB default still clears it by a factor of **7.8**. In `ENV=test` the field is `0` and the validator returns before any arithmetic, so `0` stays valid; the guarded-tier check is the only rule that rejects `0`, and it applies to production and staging only.

Per-sink ceilings, all derived from configured limits (not measured, and labelled as such):

| Term | Formula | Default | B07 |
|---|---|---|---|
| One managed batch — originals | `max_total_compressed_bytes` | 512 MiB | 384 MiB |
| One managed batch — generations | `max_attempts × max_intermediate_bytes` (a generation directory is not removed per attempt; `claim_execution` resets rows, not files) | 3 × 128 MiB = 384 MiB | 3 × 2 GiB = 6 GiB |
| **One managed batch, worst case (`per_batch_ceiling_bytes`)** | sum | **896 MiB** | **6.375 GiB** |
| Preparation reservation (`C_attempt`) | `max_attempts × max_intermediate_bytes` — the only growth not charged under the volume lock | 384 MiB | 6 GiB |
| File-log family (`L`) | `10 MiB × 6` | 60 MiB | 60 MiB |
| Legacy file | `UPLOAD__MAX_FILE_SIZE_MB` | 100 MiB | 100 MiB |
| Transient spool envelope | `spool_parser_slots × (100 MiB + 1 MiB)` | 202 MiB | 202 MiB (on `app_data` under B07) |

The published relations:

1. **Concurrent max-size managed batches inside the budget** = `⌊(B − L) / per_batch_ceiling⌋`. Default: `⌊(50 GiB − 60 MiB) / 896 MiB⌋ = 57`. B07: `⌊(50 GiB − 60 MiB) / 6.375 GiB⌋ = 7`.
2. **Retained legacy files inside the budget** = `⌊(B − L) / 100 MiB⌋ = 511` (default). This is the sentence that replaces "no cumulative ceiling exists": the previous bound was "24 h × accept rate", which is unbounded in both factors; it is now "≤ 511 retained legacy files, oldest reclaimed first, and the 512th refused".
3. **Volume sizing** = `B + reserve + spool envelope` = `50 GiB + 4 GiB + 202 MiB ≈ 54.2 GiB`; the ruled 50 GiB is the *retained* term and the operator must size the volume above this sum. Stating the sum is what stops "50 GiB budget" from being read as "50 GiB volume".
4. **One active batch always fits, by construction.** The validator forces `B >= per_batch_ceiling_bytes = 896 MiB`, and the preparation reservation for that single batch is `C_attempt = 384 MiB <= B`; the admission decision can therefore never deadlock against the protection it is asked to honour.
5. **The spool is not a budget term but is part of disk use**: because S13 bytes may have no directory entry, the charged counter cannot see them; they are covered by the reserve, and the sum in (3) adds the envelope explicitly so no reader concludes the budget alone bounds the disk.
6. **The invariant the three preflight sites enforce** (argued in §4.5): `counter + R × C_attempt + L + required <= B`, where `R` is the number of `PREPARING` batch rows. Outside it there is exactly one transient, `W × max_intermediate_bytes` (§4.5), which the 4 GiB reserve absorbs and the next measurement closes.

### 4.4 Eviction order and the exact inactivity proof

Oldest-first, and only over the set each mechanism can already prove:

| Order | Candidate | Proof required before unlink | Where the proof lives |
|---|---|---|---|
| 1 | Legacy `*.csv*` (flat base, then `users/<uuid>`) **older than `STALE_FILE_THRESHOLD_HOURS`**, oldest `st_mtime` first | Age only. **No other proof exists** — the sweep never reads `processing_logs` and cannot tell a live file from an abandoned one. | `_sweep_directory` (`st_mtime > cutoff`) |
| 2 | Managed namespace (`batches/<uuid>/…`) | `status ∈ TERMINAL` **and** `cleanup_status = COMPLETED` **and** (retirement only) `lease_deadline IS NULL OR <= now` **and** the per-batch `namespace_lock` acquired; the delete itself runs inside that lock with a lease-renewal `check_live()` before each unlink | `repo.claim_cleanup` → `_lock_proof` → `staging.namespace_lock()` → `cleanup_pass(check_live)` → `_finish` |
| 3 | Nothing else | — | — |

Guarantees 354 must not weaken:

- **Never** an active upload: a legacy file inside the threshold is untouchable, whatever the pressure.
- **Never** an accepted row's artefact: an accepted `queued`/`processing` file younger than the threshold keeps its protection; the budget adds **no** new deletion path for it.
- **Never** an applied/published generation: publication writes committed aggregates; nothing in this design deletes from the DB, and the on-disk generations live only inside a batch namespace that order 2 may remove solely after the terminal+`COMPLETED` proof.
- **Never** the volume lock file, a locator stripe, or a per-batch mutex under storage pressure (S10/S11 are a lock-lifecycle decision, not a storage one).

Because order 2 is already executed by the reconciler at terminal settlement, the practical effect of a budget breach is: (i) the reconciler's cleanup page is prioritised (it is already ordered by `updated_at, id`), and (ii) the legacy sweep — when over budget — sorts candidates by `st_mtime` ascending and stops at the low watermark instead of deleting an arbitrary glob order. **A budget breach cannot manufacture a reclaimable byte that the existing proofs do not already expose.**

### 4.5 Admission and backpressure — the concurrent-bound contract

The enforced invariant at every one of the three preflight sites, evaluated **inside the existing cross-process `volume_lock`**:

```
counter + R * C_attempt + L + required <= B
```

| Symbol | Meaning | Source | Cost |
|---|---|---|---|
| `counter` | Bytes already written into the enforced roots, **shared by every process** | `<UPLOAD__TEMP_DIR>/.staged_bytes`, read under the volume lock | one ≤ 32-byte file read, O(1) |
| `R` | Number of batches whose preparation may still be writing | `SELECT count(*) FROM ingestion_batches WHERE status = 'preparing'` — one indexed row count (`ix_ingestion_recovery` leads with `status`), inside the same lock | one statement, per admission decision |
| `C_attempt` | `max_attempts × max_intermediate_bytes` — the only per-batch growth that is **not** charged under the volume lock (see below) | `upload.per_batch_ceiling_bytes` derivation (§4.3) | O(1) |
| `L` | `logging.file_retention_bytes` when a file log is enabled, else `0` — reserved, never measured | derived setting | O(1) |
| `B` | `upload.data_volume_budget_bytes` | setting | O(1) |
| `required` | Bytes this write needs | call site, unchanged | O(1) |

**Why the counter, and not a cache or a walk, decides admission.** Two failure modes are closed here:

- **A per-process cache can be lower than reality**, because the other process writes too. The rule is therefore: **a stale or cached value may only refuse early; it may never admit.** The admit path always reads the *shared* counter, which every writer updates in the same critical section as its write. There is **no admitting cache**; the counter file is the state, not a copy of it.
- **The walk is too expensive to run per request** (a B07 batch can hold ~10⁵ parquet parts), so it is not on the admission path at all. It runs at three points only: process startup, every reconciler tick, and when the counter file is missing/corrupt. Those runs *replace* the counter with the measured truth, so deletions, crashes and any missed charge are corrected within one tick.

The same rule applies to the cheap early check the legacy route already performs before taking the lock (`api/routes/upload.py:158`): it may refuse, never admit. The authoritative decision is the one at `:187-188`, inside the lock, where the counter is re-read and charged.

**Charging rule (who writes the counter, and when).** A writer must add its bytes to the counter **inside the same `volume_lock` acquisition that authorises the write, before releasing the lock**:

| Writer | Function | Charge |
|---|---|---|
| Legacy upload block | `api/routes/upload.py:187-188` (`:158` is a refuse-only early check) | `charge_staged(len(block))` after `require_capacity`, in the same `async with async_volume_lock(...)` |
| Managed member block | `services/ingestion_batch_service.py::_write_admitted_member_block` (`:192-223`); `_preflight_member_capacity` (`:171-189`) reserves the member total first | same |
| Worker preparation | `workers/ingestion_batch_worker.py::prepare_owned` (`:808-846`), after `prepare_batch` returns and **before** the row leaves `PREPARING` | one `charge_staged(intermediate_bytes)` under a short `volume_lock` acquisition |

Because the decision and the charge are in one critical section, no second decider can interleave between them. A failed write charges nothing (the partial is removed, and the next measurement corrects any residue). A deletion never decrements the counter: it may only make the counter *high*, which refuses early, and the tick resets it.

**Why preparation is covered by a reservation and not by a charge.** `package_batch` streams parquet parts from the preparation thread with no volume lock (`_BoundedWriter` is an in-process byte budget only), so its bytes exist before any charge can be made. Two facts bound them: `claim_execution` commits `PREPARING` **before** the first preparation byte is written, and `_Budget` hard-stops the intermediate footprint at `max_intermediate_bytes` per attempt. Every batch that could be writing is therefore counted by `R`, and `R × C_attempt` covers all of their possible growth. Two workers cannot both pass: each reads the same committed `R` (its own claim included) and the same counter under the same lock.

**The one bounded transient, and its formula.** A preparation whose bytes are on disk but whose `charge_staged` has not yet run — or that was killed between the two — is covered by `R × C_attempt` while the row is still `PREPARING`. The window opens only if the row reaches a terminal state *before* the charge: the reconciler settles it and `cleanup_pass` then removes the namespace, but between settlement and the next measurement those bytes sit outside the counter and outside `R`. The contract is therefore:

```
total_retained <= B + W * max_intermediate_bytes
W = number of batches whose preparation bytes were written but not yet charged
    (W = 0 at every measurement: startup, each tick, each counter rebuild)
```

With the shipped single `rq-worker` replica, `W <= 1`, so the transient is at most **128 MiB** default / **2 GiB** B07 — absorbed by the 4 GiB reserve and closed at the next tick. A deployment with `n` worker replicas has `W <= n`; the plan documents that as the cost of horizontal worker scaling. **The non-crash path has `W = 0`, so `total_retained <= B` holds exactly between measurements** — the assertion the concurrent-writer test makes — while a separate case exercises the `W = 1` transient.

**Order inside the lock (replacing the old cache fast path):**

1. Measure `counter` (shared file). If it is missing or unparsable, run the authoritative bounded walk now and rewrite it (this is the startup / first-admission case).
2. Read `R` (durable count) and compute `L` from the derived setting.
3. If `counter + R × C_attempt + L + required > B`, run **one bounded eligible-reclamation pass** (legacy files past the threshold only, oldest `st_mtime` first; §4.4) and re-read the counter once.
4. Still short ⇒ refuse with the **existing** `staging_capacity.storage_unavailable_error(...)` → RFC 9457 `503 UPLOAD_STORAGE_UNAVAILABLE` + finite `Retry-After`, the same code, header and refusal counter as the free-space refusal.
5. Otherwise admit, write, **charge**, release.

The free-space reserve (`free − reserve >= required`) is unchanged and evaluated in the same critical section. A stale value is never used to admit; if `R` cannot be read (database fault), the guard falls back to the reserve alone, logs ERROR and increments `budget_probe_failures` — fail-open on the additive guard, never on the primary one.

Safe degraded behaviour: the write leaves **no partial, no accepted row and no accepted member** (the existing guarantee at every preflight site); the client retries after space is freed; a retry needs no manual repair.

**Acceptance wording for 354 and 361.** The deliverable must state the bound in exactly these two forms, never as "the observed total never exceeds the budget":

- **normal path (no crash between preparation and its charge):** `total_retained <= B`;
- **with one crashed preparation awaiting its charge:** `total_retained <= B + W × max_intermediate_bytes`, where `W` is the number of worker replicas that could hold an uncharged preparation (1 in the shipped topology), closed at the next measurement.

**Cost, stated.** Per admission decision: one 32-byte file read, one `count(*)` over an indexed status column, two multiplications, and — only on the refusal path — one bounded walk and one reclamation pass. Per charged write: one 32-byte atomic rewrite (`temp + os.replace`) inside a lock that is already held. No new process, no new table, no new sink, no new sweeper, and no per-request filesystem walk.

### 4.6 Cleanup failure, restart and the single sweeper

| Case | Design |
|---|---|
| Accounting after restart | The counter file survives a restart and is **rewritten from the filesystem** at startup before the first admission; a killed process therefore cannot leave a drifted value beyond one boot. A missing, torn or unparsable counter is discarded and re-measured under the volume lock (S21). The startup walk is time-bounded on the same budget the cleanup pass uses; an incomplete walk leaves the counter unchanged, records `budget_probe_failures`, and lets admission proceed on the free-space reserve alone until the first tick completes a full measurement (fail-open on the additive guard, never on the primary one). Nothing is derived from in-process memory that a restart could lose. |
| Cleanup failure | `CleanupResult.failed` already counts a real `OSError` (not `FileNotFoundError`), logs ERROR with a traceback and is published as `last_failed_count`. 354 keeps that contract: a failed unlink is retried next tick, the file keeps counting against the budget, and admission keeps refusing while over budget. No new counter. |
| Crash between preparation and its charge | The row stays `PREPARING` until the reconciler settles it, so `R × C_attempt` covers the bytes in the meantime; once settled, the transient is `W × max_intermediate_bytes` with `W <= 1` (§4.5) and closes at the next tick. The worker also charges immediately after `prepare_batch` returns, before the row leaves `PREPARING`, so the normal path never opens the window. |
| Counter drift from a missed charge | The next tick rewrites the counter from the filesystem. Drift can only be an under-count (a forgotten charge) or an over-count (a deletion), and the over-count direction only refuses early. |
| Crash leftovers | The reconciler already expires/redelivers a non-terminal batch and cleans at terminal; the bounded historical lock pass reclaims a mutex whose record is absent **and** whose namespace is absent. **Known gap (MEDIUM):** a `batches/<uuid>` directory whose row was lost (e.g. a DB restore older than `app_data`) is retained forever — the lock proof sees "record absent + namespace present" and answers `RETAINED`. 354 must not invent a namespace-absence heuristic; report it and let a later task own it (§7.6). |
| Two competing sweepers | **Not introduced.** The tick in `workers/data_worker.py::start_stale_processing_cleanup_task` stays the only periodic sweeper (lease-guarded, fail-open on Redis). `cleanup_stale_temp_files` gains *ordering and a stop watermark*, not a new root and not a new schedule. Managed namespaces stay exclusively under `IngestionBatchReconciler.cleanup`. The shared pieces are the **measurement function** (authoritative, startup + tick) and the **counter rewrite** — both read-only against the artefacts and idempotent. |
| Retry bound | Per tick: at most `cleanup_entries_per_pass` (200) entries and `cleanup_pass_seconds` (5) wall clock — unchanged. A breach that cannot be satisfied in one tick is satisfied across ticks, in oldest-first cursor order. |
| Concurrent sweepers (several replicas, Redis down) | Unchanged: `FileNotFoundError` ⇒ `already_gone`, and `sum(deleted)` equals files removed exactly once. The budget does not add a second deletion authority, so the existing count contract holds. Two sweepers may both rewrite the counter; both values are measured truths, and the later write wins — the counter is a snapshot, not a delta. |

### 4.7 Observability

Extend the **existing** `capacity` sub-record on `stale_processing_reconciler` (`app.py:631-680`; documented in `docs/05-health/health-api.md:254-265`) — no new component:

| Field | Meaning |
|---|---|
| `staged_bytes` | The shared counter's value (charged retained bytes), rewritten from the filesystem at startup and on every tick |
| `budget_bytes` | The configured `upload.data_volume_budget_bytes`; `0` = disabled |
| `budget_refusal_count` | Cumulative refusals raised by the budget check (kept apart from the free-space `refusal_count`) |
| `budget_reserved_bytes` | `R × C_attempt + L` at the last decision — the reservation the budget is holding for in-flight preparation and the log family |

Plus one cumulative field on the same component: `budget_probe_failures` (counter read, `R` read or measurement failure). Nothing here moves the overall `status` (the component never does), and `/health/detailed` is already admin-gated, so publishing the configured byte figure exposes no secret.

---

## 5. Measured volumes and derived ceilings

| Measurement | Command (see §8) | Result | Kind |
|---|---|---|---|
| Host platformdirs staging root `%LOCALAPPDATA%\ZOO\mkobi\tmp_uploads` | `Test-Path` + `Get-ChildItem \| Measure-Object` | exists, **0 files, 0 bytes** | measured |
| Dev Docker `app_data` volume (`mkobi-playful-tiger-6afbe07a_app_data`) | `docker run --rm --entrypoint sh -v …:/d … du -sb /d` | **16 384 bytes**; `/uploads`, `/logs`, `/tmp_uploads` all empty | measured |
| Repository `data/` | `Get-ChildItem -Recurse -File \| Measure-Object` | no `tmp_uploads`; no log files | measured |
| Server-side export files | grep over `src/mkobi` for `savefig\|to_excel\|BytesIO\|FileResponse` | none (only the SPA `index.html` `FileResponse`) | measured |
| Host C: headroom | `[System.IO.DriveInfo]'C'` | free **61 835 776 000 B ≈ 57.6 GiB** of 450 479 779 840 B | measured |
| Container log store, this host | `docker info --format '{{.LoggingDriver}}'`; `docker inspect … LogConfig` | driver `local`, `Config {}` ⇒ 100 MB/container default | measured driver + documented default |
| Container log store, stock daemon | Docker docs (§10) | `json-file` `max-size=-1`, `max-file=1` ⇒ **unlimited** | documented, not measured |
| One managed batch ceiling (default) | `max_total_compressed_bytes + max_attempts × max_intermediate_bytes` = 512 MiB + 3 × 128 MiB | **939 524 096 B (896 MiB)** | derived |
| One managed batch ceiling (B07) | 384 MiB + 3 × 2 GiB | **6 845 104 128 B (6.375 GiB)** | derived |
| Preparation reservation `C_attempt` | `max_attempts × max_intermediate_bytes` | 384 MiB (default) / 6 GiB (B07) | derived |
| File-log family ceiling | `10 MiB × 6` | 60 MiB per writer | derived |
| Bulk `processing_logs` size | — | **not measured** (production DB unavailable) | impossible here |

Note on the 50 GiB default: on this host, free space (57.6 GiB) is barely above it, so the budget would rarely bind before the 4 GiB reserve does. That is the intended layering, and the reason the budget must be disableable (`0`) in the hermetic tier exactly as the reserve is (`tests/conftest.py:218-221`).

---

## 6. Options compared

| Option | Race safety | Restart | Observability | Operator burden | Testability | Scope | Verdict |
|---|---|---|---|---|---|---|---|
| **(a) Centralized sweeping** — one sweeper computes a total and deletes the oldest files across all roots | **Poor.** It must prove liveness per artefact, i.e. a DB read per file, and it would delete a managed file without holding the per-batch `namespace_lock` — the one exclusion the writers rely on. It also has to shorten the legacy age threshold to have anything to delete, which the design forbids. | Needs its own cursor/state to resume; a crash mid-sweep leaves an unprovable set | Good (one number) | One more scheduled job, one more lock discipline, one more failure mode | Could be unit-tested, but the interesting cases (race with an uploader) are the ones it gets wrong | Large: a second deletion authority beside `cleanup_pass` and the age sweep | **Rejected** |
| **(b) Sink budgets with a defensible aggregate bound** — per-sink ceilings stay, one combined budget is checked at admission against a **shared, lock-protected byte counter plus a durable preparation reservation**, and only *already eligible* artefacts are reclaimed | **Good.** Reuses `volume_lock` (batch → volume order) and the per-batch `namespace_lock`; the admit path always reads the shared counter, never a per-process cache; the reservation is derived from committed `PREPARING` rows, so two deciders cannot both believe there is room | Restart self-corrects: the counter is rewritten from the filesystem at startup; a torn counter is re-measured | Good: four fields on the existing `capacity` record | Low: one ENV key, one default equal to the ruled figure, one 32-byte file | High: pure functions + injectable tree + `disk_usage` patch, as `test_batch_capacity.py` already does; the transient `W` is directly simulatable | Medium: 6 files already in 354's list + 4 required additions, 1 compose block, 5 docs | **Chosen** |
| **(b′) Aggregate bound with a per-process cache that may admit** | **Poor.** A cache in one process cannot see the other's writes; it can be lower than reality and admit past `B`. Rejected inside (b): a stale value may only **refuse** early, never admit. | same | same | lower (no counter file) | easy | small | **Rejected** |
| **(c) Extend the existing age/reserve controls** — lower `STALE_FILE_THRESHOLD_HOURS`, raise the reserve | **Good** but **semantically wrong**: a lower age deletes live uploads (no liveness proof), and a reserve is a free-space floor, not a retention cap | Trivial | Fair | Low | Easy | Small | **Rejected as insufficient**; retained as the protection baseline the budget adds to |

**Chosen: (b)**, with the explicit admission that its eviction power is limited to eligible artefacts (§4.4) and that its one residual is the bounded preparation transient `W × max_intermediate_bytes` of §4.5. Attempting to remove that transient entirely would require charging inside the parquet writer (a lock+write per buffer across a Rust callback) or a DB reservation column; both cost more than a ≤ 128 MiB term absorbed by the 4 GiB reserve and closed every tick.

---

## 7. Development-ready brief for 354

### 7.1 Behaviour to add, per file

| File / symbol | Exact behaviour | Must not |
|---|---|---|
| `src/mkobi/config.py` — `UploadSettings` | Add `data_volume_budget_bytes` (alias `data_volume_budget_bytes`, ENV `UPLOAD__DATA_VOLUME_BUDGET_BYTES`), default `53687091200`, `ge=0`; add derived property `per_batch_ceiling_bytes = max_total_compressed_bytes + max_attempts * max_intermediate_bytes`; add `Settings.validate_upload_budget_covers_one_batch` with the exact expression and message in §4.3; extend `Settings.validate_guarded_data_volume_reserve` (294's rule, `config.py:2499-2522`) so production/staging also refuse a `0` budget | add a second byte figure; drop `max_attempts` from the validator; re-define the reserve; make the default tier-dependent |
| `src/mkobi/config.py` — `LoggingSettings` | Add `file_max_bytes` (`LOGGING__FILE_MAX_BYTES`, default `10485760`, `ge=1048576`) and `file_backup_count` (`LOGGING__FILE_BACKUP_COUNT`, default `5`, `ge=1, le=50`); add derived property `file_retention_bytes` | expose a secret; keep the literals in two places |
| `src/mkobi/core/logging_config.py` — `build_logging_config`, `setup_logging` | Accept `file_max_bytes` / `file_backup_count` and use them for `maxBytes` / `backupCount`; keep the redaction filter on every handler; keep `setup_migrator_logging` at `log_file=None` | add a handler to the migrator; change the default shape |
| `src/mkobi/utils/staging_capacity.py` | Add the shared counter: `read_staged_bytes(root)` / `charge_staged(root, bytes)` / `rewrite_staged_bytes(root, total)` over `<root>/<STAGED_COUNTER_FILE_NAME>` (atomic `temp + os.replace`, under the caller's `volume_lock`); add `staged_usage(root, *, log_file=None, max_entries=…, max_seconds=…)` as the correcting walk (bounded `os.scandir`, no symlink follow, skips `batch_locks/`, `.staging_volume.lock` and the counter); add `preparing_reservation(rows, settings)` returning `R × C_attempt`; extend `require_capacity` with `budget_bytes` and the reservation so the decision is `counter + reservation + L + required <= budget` **and** the existing reserve rule; extend `CapacityObservation` with `staged_bytes`, `budget_bytes`, `budget_reserved_bytes`, `budget_refusal_count`, `budget_probe_failures`; keep the lazy `mkobi.config` import | use an in-process value to **admit**; walk the roots on the admit path; follow a symlink; take a lock other than the caller's `volume_lock`; import config at module scope |
| `src/mkobi/api/routes/upload.py` (`:158`, `:187-188`), `src/mkobi/services/ingestion_batch_service.py` (`_preflight_member_capacity` `:171-189`, `_write_admitted_member_block` `:192-223`), `src/mkobi/workers/ingestion_batch_worker.py` (`_preflight_intermediate_capacity` `:587-608`, and `prepare_owned` `:808-846`) | Pass the budget, the shared counter and the `R × C_attempt` reservation into the existing preflight (all under `volume_lock`); on a shortfall run one bounded eligible-reclamation pass, re-read the counter once, then raise the existing `storage_unavailable_error`; charge every admitted block inside the same lock; the worker charges `intermediate_bytes` under a short `volume_lock` **after** `prepare_batch` returns and **before** the row leaves `PREPARING` | add a new lock; change the lock order; admit from a cached value; refuse without the retryable problem; charge outside the lock |
| `src/mkobi/services/file_cleanup.py` — `cleanup_stale_temp_files` | Accept `*, budget_bytes=0, staged=None`; when over budget, order candidates by `st_mtime` ascending across both bases, stop at `budget × (1 − EVICTION_LOW_WATERMARK_FRACTION)`, and return the same `CleanupResult` (counts unchanged); keep every existing base, glob and classification | enter `batches/`; shorten the age threshold; delete a directory; create a directory |
| `src/mkobi/utils/batch_staging.py` | Add a bounded `usage_bytes(max_entries, max_seconds)` over the same validated shape `cleanup_pass` accepts, so the reconciler can report a namespace's size without a second walker | delete anything; accept an unexpected shape |
| `src/mkobi/services/ingestion_batch_reconciliation.py` — `cleanup` / `tick` | Report the post-cleanup namespace size on `ReconcilerStatus`, and at the end of the tick **rewrite the counter from one authoritative walk** of the enforced roots (the correction that closes the `W` transient and applies deletions); keep `cleanup_candidates` oldest-first and the `claim_cleanup` → `namespace_lock` → `_finish` order unchanged | re-order deletion; unlink outside the lock; decrement the counter per file |
| `src/mkobi/db/starter.py` — `cleanup_old_logs` | Make the `DELETE` chunked and bounded (delete by `id IN (SELECT … LIMIT :chunk)` in a loop with a per-tick cap), keeping the `<= 0` guard, the `finished_at`-or-`started_at` age rule and the dedicated engine | change the retention meaning; delete non-terminal rows |
| `src/mkobi/workers/data_worker.py` — the tick | Call the purge at most once per `PROCESSING_LOG_RETENTION_INTERVAL_SECONDS` (state on `ReconcilerStatus`), inside the same lease and failure boundary as the other sweeps, recording its own `ReconcilerOperation` outcome | add a second loop or a second lease |
| `src/mkobi/app.py` — health projection | Publish `staged_bytes`, `budget_bytes`, `budget_reserved_bytes`, `budget_refusal_count`, `budget_probe_failures` on the existing `capacity` record | add a component |
| `src/mkobi/core/reconciler_lease.py` — `ReconcilerStatus` | Add the `staged_bytes`, `budget_reserved_bytes` and `budget_probe_failures` fields above plus the purge timestamp accessor | add a counter that duplicates `last_swept_count` |
| `docker/docker-compose.yml` (+ dev `frontend`) | Add a per-service `logging:` block with `driver: local`, `max-size: 10m`, `max-file: 3` (≈ 30 MB/service, 7 services ⇒ ≈ 210 MB, compressed) and a comment naming the sum; give the dev-only `frontend` the same block | rely on the daemon default; add a Python setting for it |
| `docs/06-backend/logging.md` | Document `LOGGING__FILE_MAX_BYTES`/`LOGGING__FILE_BACKUP_COUNT`, the derived 60 MiB family ceiling, the single-writer rule and the same-file hazard, and that the migrator never writes a file | restate the multi-process default as supported |
| `docs/06-backend/configuration.md` | Regenerate (generated matrix) | hand-edit |
| `docs/03-processing/file-cleanup.md` | Replace "no cumulative ceiling / deferred to plan 10" (§"Retention is age-bounded; admission is reserve-bounded") with the enforced budget, the relations of §4.3, the shared-counter + reservation invariant of §4.5 (including the `W` transient), the eviction order and proofs of §4.4, the refusal path and the external sinks of §2.3 | keep a sentence claiming no ceiling exists; describe the bound as "observed total never exceeds B" instead of the invariant |
| `docs/05-health/health-api.md` | Document the four new `capacity` fields | change the component set |
| `docs/10-deployment/deployment.md` | Correct "declared, not enforced: no code sums `app_data` against it" and the volume table, and publish `B + reserve + spool` and the compose log bound | restate the 50 GiB ruling as a volume size |

### 7.2 Defaults summary

`UPLOAD__DATA_VOLUME_BUDGET_BYTES=53687091200` · `LOGGING__FILE_MAX_BYTES=10485760` · `LOGGING__FILE_BACKUP_COUNT=5` · derived `logging.file_retention_bytes=62914560`, `upload.per_batch_ceiling_bytes=939524096`, `upload.budget_enabled=true`. `0` disables the budget in a non-guarded tier and short-circuits the ceiling validator; production/staging refuse it, exactly like the reserve. The default 50 GiB clears the 896 MiB ceiling by 57.1×, and under B07 clears the 6.375 GiB ceiling by 7.8×.

### 7.3 Required amendments to the 354 task file

`files` must gain (each is a compile-time or contract requirement, not a preference):

- `src/mkobi/utils/staging_capacity.py` — the only enforcement primitive and the only place the accounting can live;
- `src/mkobi/api/routes/upload.py`, `src/mkobi/services/ingestion_batch_service.py`, `src/mkobi/workers/ingestion_batch_worker.py` — the three preflight call sites;
- `src/mkobi/app.py` and `src/mkobi/core/reconciler_lease.py` — the exposure;
- `docs/05-health/health-api.md`, `docs/10-deployment/deployment.md` — otherwise both documents contradict the shipped behaviour (the deployment page currently asserts the budget is not enforced);
- `tests/conftest.py` — set `UPLOAD__DATA_VOLUME_BUDGET_BYTES=0` unconditionally beside the reserve, so no test depends on root scale;
- `tests/test_staging_capacity.py`, `tests/test_logging.py`, `tests/test_config.py` — the focused cases already have homes.

`tests_to_run` must gain `tests/test_staging_capacity.py`, `tests/test_logging.py` and `tests/test_config.py`; `.\Makefile.ps1 config-check --offline` is required after regenerating the catalog.

**Generated artefacts:** `.ai/context/config-catalog.json`, `docs/99-reference/configuration-reference.md`, `docs/06-backend/configuration.md` (generated blocks). No OpenAPI, TypeScript or migration change is involved — the change adds no DTO, endpoint or column.

**Plan 93 dispatch rule 3** serialises 352 → 354 on the logging seam; 352 has shipped (`docs/06-backend/logging.md:161-272`), so only the file is shared and the edge is satisfied.

### 7.4 Compose log bound — the value and the reason

`driver: local`, `max-size: 10m`, `max-file: 3` per service. `local` is available on a stock engine, compresses (`compress` defaults to `true`), and is already this host's daemon default, so the change makes today's behaviour explicit and portable instead of leaving it to `daemon.json`. `json-file` would need `max-size` set explicitly anyway (its default is unlimited) and keeps uncompressed duplicates. Hardcode the values with a comment naming the total; do **not** add a `CONTAINER_LOG_*` ENV key (it would be a deployment knob outside the typed settings and outside the catalog).

### 7.5 Race-safe test plan

| Case | Module | Shape and assertion |
|---|---|---|
| Combined size observed | `tests/test_staging_capacity.py` | Write a known tree (`batches/`, `users/<uuid>/`, flat `*.csv`, a fake log family); assert the walk equals the byte sum exactly and skips `batch_locks/`, `.staging_volume.lock`, `.staged_bytes`, symlinks and non-matching names |
| Counter is shared, not cached | `tests/test_staging_capacity.py` | Charge 100 B, then read the counter through an independent handle and assert 100 B with the walk patched to raise (proving no walk and no per-process copy is consulted); assert `charge_staged` is atomic (`temp + os.replace`) and that a torn/absent file triggers one walk and a rewrite |
| Stale value may only refuse | `tests/test_staging_capacity.py` | With a counter *above* reality, an admission that would fit is still refused (early refusal is allowed); with a counter *below* reality it must never be used to admit — assert the admit path reads the counter and not any in-process value |
| Single-writer constrained volume | `tests/dashboard_packages/test_batch_capacity.py` | Patch `shutil.disk_usage` and set `UPLOAD__DATA_VOLUME_BUDGET_BYTES` small; assert the member is refused with `UPLOAD_STORAGE_UNAVAILABLE` + `Retry-After`, that no `.partial`, no row and no member remain, and that `budget_refusal_count` advanced while the free-space `refusal_count` did not |
| Concurrent writers, strict on the non-crash path | same module (`TestConcurrentManagedWriters`) | Two batches hold their per-batch mutexes and write under one budget; assert `counter + R × C_attempt + L <= B` at every decision, `total_measured <= B` after both settle (`W = 0`), and the strict batch → volume order does not deadlock. The assertion is `total_measured <= B`, not "never exceeds B" — the latter is only true on this path |
| Bounded transient `W` | `tests/dashboard_packages/test_batch_capacity.py` | Settle a batch *without* charging its preparation (simulated kill between `prepare_batch` and `charge_staged`), then admit once against a nearly full budget: assert `total_measured <= B + W × max_intermediate_bytes` with `W = 1`, and that the next tick's rewrite restores `total_measured <= B` |
| Reservation covers in-flight preparation | `tests/test_staging_capacity.py` | With one `PREPARING` row, assert the decision subtracts `C_attempt`; flip the row terminal in the fixture and assert the reservation drops by exactly `C_attempt` on the next decision |
| Rotation / cleanup sequence | `tests/test_logging.py` | With `LOGGING__LOG_FILE` set and a 1 MiB `file_max_bytes` / `3` backups, emit until rollover; assert files `.1..3`, total ≤ `file_retention_bytes`; assert the enforcement never depends on the log family's measured size (`L` is reserved, so a rotation mid-admission cannot change the decision) |
| Active work preserved | `tests/test_file_cleanup.py` | Over-budget tree containing (a) an old legacy file, (b) a *young* legacy file, (c) a valid managed namespace; run one tick; assert only (a) is removed, (b) and (c) survive, and the sweep stopped at the low watermark |
| Restart / idempotence | `tests/test_staging_capacity.py` | Delete the counter, run the startup rewrite, assert the value equals a fresh walk; call the rewrite twice with no writes and assert an identical total; assert the first admission after a restart is decided on that value |
| Failed cleanup | `tests/test_file_cleanup.py` | Patch `Path.unlink` to raise `EACCES`; assert `CleanupResult.failed` counts it, ERROR is logged, `last_failed_count` reflects it, admission still refuses while over budget, and the next tick retries |
| Budget disabled | `tests/test_staging_capacity.py` | `budget = 0` ⇒ no counter read, no reservation, no refusal, reserve-only behaviour (the pre-change baseline) |
| Config coherence | `tests/test_config.py` | `budget = per_batch_ceiling_bytes − 1` refuses at construction with the message naming `max_total_compressed_bytes`, `max_attempts` and `max_intermediate_bytes`; `budget = 0` is accepted in `ENV=test` and refused in production/staging; defaults and the B07 projection both pass |

### 7.6 Explicitly not 354's work

- Deleting `ingestion_batches`/members rows (S18) — no retention exists and none is authorised; return to the owner.
- Reclaiming a `batches/<uuid>` namespace whose row is absent **and** whose directory exists (the MEDIUM gap in §4.6).
- Removing `/app/data/uploads` and `/app/data/logs` from the `Dockerfile` (S20).
- Pruning container logs from the host, host `daemon.json`, or any path outside the managed roots (task out-of-scope line).
- The production volume size itself (plan 10 `C06-04`).

---

## 8. Evidence: commands and results

### 8.1 Required checks (run at `d4ea8b2f`)

```powershell
.\Makefile.ps1 test-select tests/test_file_cleanup.py tests/dashboard_packages/test_batch_capacity.py
```

Result: the worktree's test stack was healthy (`mkobi-test-kind-meadow-112a1b27-test-{db,redis}-1`), and the run reported **40 passed in 16.93 s** across the two modules, including `TestConcurrentSweepCountContract`, `TestGenuineRemovalFailureIsNotSilenced`, `TestPlacementUnderTheReconcilerLease`, `TestNoArtefactSelectorGlobRemains` (`test_file_cleanup.py`) and `test_member_above_the_reserve_is_refused_without_a_partial`, `test_intermediate_refusal_maps_to_capacity_and_keeps_the_generation`, `test_concurrent_members_respect_the_shared_budget` (`test_batch_capacity.py`). No failure, no skip, no fake pass. (The per-module split was not captured because the captured output tail begins mid-run.)

### 8.2 Read-only measurement and inspection

| Command | Result |
|---|---|
| `git rev-parse HEAD` / `git status --porcelain` | `d4ea8b2f3108ab…`; clean |
| `docker version --format '{{.Server.Version}}'`; `docker ps -a` | engine `29.9.2`; relevant stacks up (`mkobi-playful-tiger-6afbe07a-{db,redis}-1` healthy, test db/redis healthy) |
| `docker info --format '{{.LoggingDriver}}'`; `docker inspect --format '{{json .HostConfig.LogConfig}}' …-redis-1` | `local`; `{"Type":"local","Config":{}}` |
| `docker run --rm --entrypoint sh -v mkobi-playful-tiger-6afbe07a_app_data:/d mkobi/app:local-… -c "du -sb /d; find /d -maxdepth 3"` | `16384 /d`; `/d/uploads`, `/d/logs`, `/d/tmp_uploads`, all empty |
| `Test-Path 'C:\Users\Om\AppData\Local\ZOO\mkobi\tmp_uploads'`; `Get-ChildItem … \| Measure-Object` | `True`; 0 items |
| `(New-Object System.IO.DriveInfo 'C').AvailableFreeSpace / TotalSize` | `61 835 776 000` / `450 479 779 840` |
| `grep -n 'logging\\\|max-size\\\|max-file' docker/*.yml` | only comments; **no `logging:` key anywhere** |
| `grep -rn 'savefig\\\|to_excel\\\|BytesIO\\\|FileResponse' src/mkobi` | one `FileResponse` for the SPA `index.html`; no export writer |
| `grep -rn 'tempfile\\\|mkdtemp\\\|TemporaryDirectory' src/mkobi` | one comment; **no tempfile call site** |
| `grep -n 'logging\\\|max_size\\\|SpooledTemporaryFile' .venv/Lib/site-packages/starlette/formparsers.py` | `spool_max_size = 1024*1024`; `SpooledTemporaryFile(max_size=self.spool_max_size)` at `:230` |
| `grep -n 'maxBytes\\\|backupCount' src/mkobi/core/logging_config.py` | `10 * 1024 * 1024`, `5` |

### 8.3 What could not be measured

- The production `app_data`/`postgres_data` volume sizes: no production stack on this host. Every production figure in §4.3 is **derived** from configured limits, and labelled.
- The daemon log store's on-disk size: the `local` driver's storage is daemon-internal (Docker's own warning says external inspection is unsupported). Reported as the documented `100 MB`/container default.
- `processing_logs` row count and byte size: requires the production database.

---

## 9. Boundary to the existing residence and capacity tasks

| Task | It owns | 353/354 must not change it |
|---|---|---|
| **278** (`enforce-managed-and-worker-capacity`) | Admitted managed/worker writes vs the **free-space reserve**, the no-partial guarantee, `ENOSPC` → capacity mapping, batch → volume lock order | The budget is **additive** and rides the same preflight under the same lock; no re-litigation of ART-204; the reserve value and meaning are untouched |
| **281** (`publish-capacity-and-lock-operability`) | The `capacity` sub-record and the lock/capacity runbook | 354 **extends** that record with four byte/counter fields; it adds no component, no endpoint, and no counter that duplicates `last_swept_count` |
| **282** (`validate-joint-ingestion-release`) | Joint validation on a constrained volume | 354 supplies a design 282/361 can verify; 353 changes no acceptance criterion of 282 |
| **283** (`move-cleanup-sweep-to-configured-residence`) | The sweep's bases (`<temp_dir>` flat + `users/<uuid>`) and the one-loop placement | 354 keeps both bases, the glob, the `CleanupResult` contract and the loop; it adds ordering and a stop watermark only |
| **294** (`positive-staging-reserve-in-guarded-tiers`) | `data_volume_reserve_bytes > 0` in production/staging | 354 mirrors the **same** guarded-tier rule for the budget (positive when enabled, `0` allowed only in non-guarded tiers) rather than inventing a second policy |
| **295** (`multipart-spool-parser-slots-at-admission`) | The 2-slot parser bound and the retryable refusal | The spool is documented as an **external hard bound**, never a budget term; the slot limiter is untouched |
| **Plan 10 `C06-04`** | Volume sizing and the physical budget | 354 enforces the *ruled* 50 GiB on the application-managed roots; it does not size the volume and must publish `B + reserve + spool` so the two owners do not contradict |
| **Plan 10 `OPS-017` / B07** | The disk-backed spool, the 50 GiB declared spool capacity, the raised batch limits | The budget's B07 arithmetic (§4.3) must be computed from the B07 limits, not the defaults |

---

## 10. References

Read on 2026-12-10:

- Docker, *Local file logging driver* — "By default, the `local` driver preserves 100MB of log messages per container"; `max-size` default `20m`, `max-file` default `5`, compression on by default. https://docs.docker.com/engine/logging/drivers/local/
- Docker, *JSON File logging driver* — `max-size` "Defaults to -1 (unlimited)"; `max-file` "Only effective when `max-size` is also set … Defaults to 1"; `compress` defaults to `false`. https://docs.docker.com/engine/logging/drivers/json-file/
- Python 3.15, `tempfile` — `TemporaryFile`: "Under Unix, the directory entry for the file is either not created at all or is removed immediately after the file is created"; "The `os.O_TMPFILE` flag is used if it is available and works"; `SpooledTemporaryFile` writes to disk "once the file size exceeds max_size". https://docs.python.org/3/library/tempfile.html
- Repository: `docs/03-processing/file-cleanup.md` (the terminal-state rule, the two age sweeps, "no cumulative ceiling", "Retention is age-bounded; admission is reserve-bounded"), `docs/10-deployment/deployment.md:835-850,852-899,1213-1281` (volumes, spool, the 50 GiB declared budget), `docs/06-backend/logging.md:274-298` (log output and the removed per-process file default), `docs/05-health/health-api.md:213-265` (the reconciler component and the capacity observation), `docs/06-backend/configuration-management-standard.md` (classification, derivation, inventory).

---

## 11. Confidence

| Claim | Confidence | Basis |
|---|---|---|
| No compose file declares `logging:`; container stdout is daemon-bounded only | HIGH | grep over all five compose files; `docker inspect` of a live service |
| `json-file` default is unlimited; `local` default is 100 MB/container | HIGH | Official Docker docs, quoted |
| The file handler is a fixed `10 MiB × 5` per writer and is unset by default | HIGH | `logging_config.py:277-288`; compose comments |
| A legacy file has no liveness proof other than age | HIGH | `file_cleanup.py::_sweep_directory`; the documented "What the Sweep Cannot Reach" |
| Managed namespace deletion requires terminal + `COMPLETED` + lease grace + namespace lock | HIGH | `ingestion_batch_reconciliation.py:311-416`, `ingestion_batch_repo.py:984-1042`, `batch_staging.py:232-338` |
| `processing_logs` lives on `postgres_data`, not `app_data` | HIGH | Compose volume table; `deployment.md:835-850` |
| The 90-day purge runs only at startup | HIGH | `starter.py:298` is its only call site |
| `ingestion_batches` rows are never deleted | HIGH | No `delete` on the ORM model; `cleanup_candidates` + `finish_cleanup` write status only |
| Per-batch on-disk ceiling = compressed total + attempts × intermediate | MEDIUM | Derived from the three limits and from `generation_reference`/`record_prepared_member`; no per-attempt generation deletion was found, but a residual cleanup path could not be fully excluded by reading alone |
| Spool parts leave no named file on Linux | MEDIUM-HIGH | Starlette uses `TemporaryFile`; Python documents POSIX unlink/O_TMPFILE. Not verified against the deployed kernel's `O_TMPFILE` support on tmpfs |
| 896 MiB default / 6.375 GiB B07 per-batch ceiling | MEDIUM | Arithmetic over configured values, not measured |
| Redis job retention follows library defaults | MEDIUM | No `result_ttl`/`failure_ttl` in `core/task_queue.py`; RQ defaults not read from source here |
| A budget can only refuse work, not reclaim active bytes | HIGH | Follows from the two proofs above; the only reclaimable set is already-reclaimed or already-aged |
| The shared counter makes the bound strict between measurements, for every writer that holds `volume_lock` | HIGH | Decision and charge are in one critical section; the counter is read by both processes; `R` is committed before any preparation byte exists |
| The only residual is `W × max_intermediate_bytes`, `W ≤ worker replicas`, closed at each tick | MEDIUM-HIGH | Follows from the ordering (claim commits `PREPARING` first; the worker charges before leaving `PREPARING`); the crash window between settlement and charge is argued, not measured |
| The 5 s cache is gone; no stale value can admit | HIGH | §4.5 rule "stale may only refuse"; no admitting cache remains in the design |
