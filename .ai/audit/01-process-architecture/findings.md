---
phase: "01"
phase_name: "process-architecture"
id_prefix: "TOPO"
mode: "problems-only"
report_status: "draft"
severity_taxonomy: ".kilo/commands/audit/phases/01-audit-process-architecture.md#severity-taxonomy"
code_ref: "d7ff8516"
---

# Audit Findings — Process Topology & Lifecycle

## Summary

Eight problems were found in how the system starts, serves, schedules work and shuts down. Two are high severity: the legacy upload surface cannot create its working directory in the shipped images, and a failed startup precondition does not stop the multi-worker container. Accepted uploads can also remain queued forever when their broker job disappears, one failing scheduled sweep suppresses the others, and the scheduled reconciler's published liveness state is per-replica and unattributed. The broadest business consequence is that a deployment can look alive while a user-facing path is unusable, and a rejected deployment can look like a running one.

## Scope

**Examined:** the ASGI bootstrap and lifespan (`src/mkobi/main.py`, `src/mkobi/app.py`, `src/mkobi/startup.py`), the database starter and its locks (`src/mkobi/db/starter.py`, `db/migration_lock.py`, `db/test_database_lock.py`, `db/advisory_lock.py`), the worker entrypoint and job seams (`src/mkobi/rq_worker_wrapper.py`, `core/task_queue.py`, `workers/data_worker.py`, `workers/ingestion_batch_worker.py`), the periodic reconciler (`core/reconciler_lease.py`, `services/ingestion_batch_reconciliation.py`), the upload admission and cleanup paths (`api/routes/upload.py`, `services/file_processing.py`, `services/file_cleanup.py`, `utils/file_utils.py`), route assembly (`api/routes/__init__.py`, `api/routes/dashboards.py`, and the assembled route set), `alembic/env.py`, the four Compose files, the Dockerfile, the `Makefile.ps1` gate targets, and the process/lifecycle documentation under `docs/06-backend`, `docs/10-deployment`, `docs/05-health`, `docs/03-processing`, `docs/11-guides` and `docs/99-reference`.

**Tools:** `git grep`, `git ls-files`, `docker compose config`, `docker run` on the local `mkobi/app:local` image with this tree's `src/` bind-mounted (the in-container `sha256sum /app/src/mkobi/app.py` matched the local file for the startup reproduction), `docker run` on `mkobi/app:codex-c01-233-dec05` with the same mount for the SPA-present route matrix, and the installed `uvicorn 0.49.0` / `starlette 1.3.1` sources.

**Not verified:** a real production or staging Compose boot; an authenticated HTTP upload (no database, Redis or admin session was started — the upload reproduction is at the helper boundary, and the route's 500 response is derived from its broad exception handler); a broker-loss reproduction (a running stack with a queue purge would be needed; the queued-work finding is static); multi-replica `/health/detailed` polling with an admin token; the backend test suite, `ruff`, `mypy` and the frontend gates (other phases). The route matrix was produced through the ASGI application, not through nginx.

## Distribution

| Severity | Count |
|---|---|
| CRITICAL | 0 |
| HIGH | 2 |
| MEDIUM | 3 |
| LOW | 3 |

## Findings

| ID | Severity | Anchor | Title |
|---|---|---|---|
| TOPO-201 | HIGH | `src/mkobi/utils/file_utils.py::get_user_temp_dir` | Legacy uploads cannot create their working directory in the shipped images |
| TOPO-202 | HIGH | `src/mkobi/app.py::_terminate_process` | A failed startup precondition does not stop the `--workers` deployment |
| TOPO-203 | MEDIUM | `src/mkobi/services/file_processing.py::process_upload_with_session` | A committed `QUEUED` upload has no reclaimer when its broker job is lost |
| TOPO-204 | MEDIUM | `src/mkobi/workers/data_worker.py::start_stale_processing_cleanup_task` | One failing sweep skips the independent sweepers and freezes the liveness timestamp |
| TOPO-205 | MEDIUM | `src/mkobi/app.py::create_app.detailed_health_check` | The reconciler's published liveness signal is per-replica and unattributed |
| TOPO-206 | LOW | `src/mkobi/app.py::_setup_static_files.SPAStaticFiles.get_response` | The SPA catch-all swaps 404 and 405 for non-GET requests |
| TOPO-207 | LOW | `docs/06-backend/architecture.md::"Step 5: Stale Temp File Cleanup"` | Startup lifecycle documents a temp-file sweep that no longer runs at startup |
| TOPO-208 | LOW | `docs/06-backend/architecture.md::"Redis-based"` | Recreation lock is documented as Redis-backed but is a PostgreSQL advisory lock |

#### TOPO-201 — [HIGH] Legacy uploads cannot create their working directory in the shipped images

**Anchor:** `src/mkobi/utils/file_utils.py::get_user_temp_dir`
**Anchor:** `src/mkobi/api/routes/upload.py::upload_file_endpoint`
**Anchor:** `src/mkobi/services/file_processing.py::process_upload_with_session`
**Anchor:** `docker/docker-compose.yml::"UPLOAD__TEMP_DIR: /app/data/tmp_uploads"`
**Disambiguator:** `"User temp directory"`
**Checked:** ran
**Why this band:** taxonomy HIGH covers service unavailability. It is not CRITICAL: no data is written and no wrong answer is committed; the request fails before the row or the file exists. It is not MEDIUM: the advertised legacy upload surface fails for every request in the shipped container, not in one degraded mode.
**Problem:** `get_user_temp_dir` derives the acceptance directory from `platformdirs.user_cache_dir("mkobi", appauthor=False)`, which resolves under the process user's home — `/nonexistent` in the shipped image. Both `app` and `rq-worker` run as `app` (uid 100) with home `/nonexistent`; the app container is `read_only: true`. `temp_dir.mkdir(parents=True, exist_ok=True)` therefore raises before the route streams a byte, and the route's catch-all handler maps the `OSError` to a 500 `INTERNAL_ERROR` ("Error during file upload"). Even on a writable rootfs the path is container-local: the only shared mount is `app_data` at `/app/data`, so the `rq-worker` cannot see a file the app wrote there. `UPLOAD__TEMP_DIR` is set to `/app/data/tmp_uploads` on all three application services, but the per-user admission path ignores it; the configured value is read by the managed-batch staging path and the legacy flat sweep, not by the tree this route writes. The documentation states the per-user tree lives on `app_data` and that the worker reads from it — neither is true of this path.
**Repro:** run the following in the pinned production image with this tree's `src/` mounted:
1. `docker run --rm --entrypoint sh mkobi/app:local -c "grep '^app:' /etc/passwd; id app; ls -ld /app /app/data /nonexistent"`
2. `docker run --rm --read-only -v "$PWD/src:/app/src:ro" --entrypoint /app/.venv/bin/python mkobi/app:local -c "from mkobi.utils.file_utils import get_user_temp_dir; get_user_temp_dir('probe-user')"`
3. Repeat step 2 without `--read-only`.
Observed: the passwd home is `/nonexistent`; step 2 raises `OSError: [Errno 30] Read-only file system: '/nonexistent'`; step 3 raises `PermissionError: [Errno 13] Permission denied: '/nonexistent'`; `/app/data` is app-owned and writable.
**Impact:** every `POST /api/v1/upload/{dashboard_id}` by an editor/administrator reaches the 500 path in both the production and development containers. Legacy (non-package) dashboards have no alternative upload path, because the managed-dashboard guard refuses legacy uploads for package-bound dashboards. The stale-file sweep also scans a tree that is never written, so its per-user half is inert.
**Root cause:** the per-user tree was introduced as a `platformdirs` cache path without relocating it under the configured upload root or the shared volume, and the image's system user has an uncreatable home.
**Fix:** make `get_user_temp_dir` resolve under the shared, configured root — for example `Path(get_config().upload.temp_dir) / "users" / str(user_id)` — and make `cleanup_stale_temp_files` sweep that same base. Do not rely on `HOME`; `/app/data` is the only writable volume both components share.
**Verify:** new test needed: `test_user_temp_dir_is_writable_on_shared_volume`
**Related:** TOPO-203; phase 06 owns the temp-file area's admission, keying and lifetime.

**Evidence — the image user and the writable root** *(supports: "home is /nonexistent; only /app/data is writable")*:
```text
app:x:100:101::/nonexistent:/usr/sbin/nologin
uid=100(app) gid=101(app) groups=101(app)
ls: cannot access '/nonexistent': No such file or directory
drwxr-xr-x 1 root root 4096 Dec  5 10:18 /app
drwxr-xr-x 5 app  app  4096 Dec  5 10:18 /app/data
```
*(command: `docker run --rm --entrypoint sh mkobi/app:local -c "grep '^app:' /etc/passwd; id app; ls -ld /app /app/data /nonexistent"`)*

**Evidence — the helper fails in both container postures** *(supports: "mkdir raises before any byte is written")*:
```text
$ docker run --rm --read-only ... python -c "from mkobi.utils.file_utils import get_user_temp_dir; get_user_temp_dir('probe-user')"
OSError: [Errno 30] Read-only file system: '/nonexistent'

$ docker run --rm ... python -c "from mkobi.utils.file_utils import get_user_temp_dir; get_user_temp_dir('probe-user')"
PermissionError: [Errno 13] Permission denied: '/nonexistent'

$ docker compose --env-file .env -f docker/docker-compose.yml config | Select-String 'HOME|UPLOAD__TEMP_DIR'
      UPLOAD__TEMP_DIR: /app/data/tmp_uploads
      UPLOAD__TEMP_DIR: /app/data/tmp_uploads
      UPLOAD__TEMP_DIR: /app/data/tmp_uploads
```
*(the three `UPLOAD__TEMP_DIR` lines are the app, rq-worker and migrate services; no `HOME` or `XDG_CACHE_HOME` is injected)*

#### TOPO-202 — [HIGH] A failed startup precondition does not stop the `--workers` deployment

**Anchor:** `src/mkobi/app.py::_terminate_process`
**Anchor:** `src/mkobi/app.py::lifespan`
**Anchor:** `docker/Dockerfile::"--workers"`
**Disambiguator:** `"bypassing cleanup handlers"`
**Checked:** ran
**Why this band:** taxonomy HIGH covers "a declared ordering, readiness or liveness contract that does not hold". It is not CRITICAL: no worker reaches the serving state, so no request is answered from missing state. It is not MEDIUM: the declared fail-fast property is the mechanism that is supposed to make a failed deployment fail, and it does not do that in the shipped process topology.
**Problem:** `_terminate_process` exists so a failed lifespan cannot be turned into an in-process restart. Its docstring says a non-zero exit "stops a container restart policy from respawning the worker". The production image starts `uvicorn ... --workers 4`, and uvicorn's multiprocess supervisor (`keep_subprocess_alive`) treats every dead worker as replaceable: it kills/joins the dead child and starts a new one on its 0.5 s poll, with no notion of a failed startup. `os._exit(1)` therefore terminates one worker, not the deployment; the parent keeps the listening socket open and the container remains `running` with a failing healthcheck. The failure is not surfaced to Compose's `service_completed_successfully` chain, and `restart: unless-stopped` never sees an exit.
**Repro:** start a PostgreSQL container with an empty `bidb` database (no `alembic_version`), then run the production image with this tree's `src/` mounted and the worker count reduced to two for speed (the shipped CMD uses four; the supervisor rule is the same):
`docker run --rm ... mkobi/app:local /app/.venv/bin/uvicorn src.mkobi.main:app --host 0.0.0.0 --port 8000 --workers 2`
Observed over 20 s: `Database schema not initialized` and `Startup failed after teardown` are logged six times each; `docker inspect` reports `running exit=0 restarts=0`. The in-container `app.py` hash matched this tree's file (`375cb92c…`).
**Impact:** on a missing schema, an unreachable database or another fatal boot precondition, the operator sees a running but unhealthy application and a repeating CRITICAL line instead of a failed deployment. `docker compose up --wait` times out; the deployment system cannot distinguish "still starting" from "will never start"; logs are generated at restart speed indefinitely. The same class covers every startup failure raised inside the lifespan, including the `ensure_admin_user` occupancy and weak-password refusals. (A `Settings` refusal raised before the workers are spawned exits the parent, so the failure is at least a container exit rather than an in-container respawn.)
**Root cause:** the fatal-exit mitigation is written against a single-process uvicorn and is combined with the multiprocess supervisor in the same container; the supervisor's respawn loop is outside the mitigation's reach.
**Fix:** choose one process model. Either run one uvicorn process per container and scale with Compose replicas (the simplest, and it makes `_terminate_process` meaningful), or have the supervisor own the failure: a shared failure marker or a preflight in the parent that exits the parent when a worker reports a startup failure. Update `_terminate_process`'s docstring to name the topology it actually protects.
**Verify:** new test needed: `test_failed_lifespan_exits_the_worker_topology`
**Related:** TOPO-204, TOPO-205; phase 10 owns the deployed container posture.

**Evidence — the container survives repeated failed startups** *(supports: "the parent respawns workers and the container stays running")*:
```text
---HASH IN CONTAINER---
375cb92cd8078f6428c06651981edeee892d051f66a584126d8470b3da60332f  /app/src/mkobi/app.py
---STATE---
running exit=0 restarts=0
startup_failed_lines=6
schema_missing_lines=6
{"level": "ERROR", "message": "Database schema not initialized: ...", "module": "app", "function": "lifespan"}
{"level": "CRITICAL", "message": "Startup failed after teardown; terminating the process", "module": "app", "function": "lifespan"}
{"level": "CRITICAL", "message": "Startup failed after teardown; terminating the process", "module": "app", "function": "lifespan"}
```
*(20 s observation window; the six cycles are two workers being replaced repeatedly)*

**Evidence — the supervisor's respawn rule** *(installed `uvicorn 0.49.0` source, not a repository file)*:
```text
for idx, process in enumerate(self.processes):
    if process.is_alive(timeout=self.config.timeout_worker_healthcheck):
        continue
    process.kill()  # process is hung, kill it
    process.join()
    ...
    logger.info(f"Child process [{process.pid}] died")
    process = Process(self.config, self.target, self.sockets)
    process.start()
```
*(`uvicorn/supervisors/multiprocess.py::Multiprocess.keep_subprocess_alive`)*

#### TOPO-203 — [MEDIUM] A committed `QUEUED` upload has no reclaimer when its broker job is lost

**Anchor:** `src/mkobi/services/file_processing.py::process_upload_with_session`
**Anchor:** `src/mkobi/workers/data_worker.py::mark_orphaned_uploaded_logs_failed`
**Anchor:** `src/mkobi/workers/data_worker.py::cleanup_stale_processing_logs`
**Disambiguator:** `"reclaimed by the orphan sweep"`
**Checked:** static
**Why this band:** MEDIUM covers work silently abandoned with no reconciliation. It is not HIGH: the ordinary graceful path waits for the in-flight request, so the row is not abandoned by a normal stop; the trigger is a post-commit failure window or a broker-side job loss, and the row remains readable. It is not LOW: the only pre-pickup state a live path writes is never reclaimed, so a user-visible run can remain "queued" indefinitely and the artefact is deleted separately.
**Problem:** the admission path commits a `QUEUED` row before the file move and before the RQ enqueue, and its comment says both residual windows are "reclaimed by the orphan sweep". The two periodic row sweeps are status-disjoint but neither matches `QUEUED`: `mark_orphaned_uploaded_logs_failed` matches only `UPLOADED` (no live path writes it after the switch) and `cleanup_stale_processing_logs` matches only `PROCESSING`. The RQ job id is logged and discarded; no column or other durable record lets a later run verify that the job still exists or re-enqueue it. A job lost by a Redis data loss, a queue purge or a post-commit enqueue failure therefore leaves a `QUEUED` row that no sweep, restart or operator endpoint can move to a terminal state. `cleanup_old_logs` only deletes terminal rows, so the stuck row is retained.
**Repro:** static: `git grep "ProcessingStatus\." src/mkobi/workers/data_worker.py` shows the `PROCESSING`/`UPLOADED` predicates and no `QUEUED` predicate; `git grep "queue_job_id" src/mkobi/services/file_processing.py` shows the id is only logged (the module persists no job id); the admission comment claims the orphan sweep reclaims the committed row.
**Impact:** an editor's upload shows "awaiting processing" forever; the 24 h temp-file sweep removes the only input, so the run cannot be retried; the user cannot tell a backlog from a lost job, and no durable failure or completion is ever recorded. Any broker restart that loses the queue has the same effect on every accepted-but-unstarted upload.
**Root cause:** the pre-pickup state was changed to `QUEUED` with no reclaimer for that status and no persisted job identity; the old `UPLOADED` reclaimer was left in place and the admission comment was not updated.
**Fix:** persist or derive the RQ job id at admission and add a `QUEUED` reclaimer that verifies queue/registry membership (and re-enqueues or fails after the configured horizon). The existing ruling against **age-only** reclamation of `QUEUED` stands; the missing capability is membership verification, not ageing.
**Verify:** new test needed: `test_queued_row_with_lost_job_is_reconciled`
**Related:** TOPO-204, TOPO-201; phase 05 owns what the accepted work does once it runs.

**Evidence — the row sweeps never select `QUEUED`** *(supports: "no reclaimer covers the live pre-pickup status")*:
```text
src/mkobi/workers/data_worker.py:504:                ProcessingLog.status == ProcessingStatus.PROCESSING,
src/mkobi/workers/data_worker.py:521:                        ProcessingLog.status == ProcessingStatus.PROCESSING,
src/mkobi/workers/data_worker.py:558:    The pre-pickup state is QUEUED, which this function deliberately never
src/mkobi/workers/data_worker.py:591:                ProcessingLog.status == ProcessingStatus.UPLOADED,
src/mkobi/workers/data_worker.py:609:                        ProcessingLog.status == ProcessingStatus.UPLOADED,
```

**Evidence — the comment claims a reclaimer that does not exist** *(supports: "the accepting path documents the opposite of its behaviour")*:
```text
src/mkobi/services/file_processing.py:225:    # between the move and the enqueue leaves a file with no job. Both are
src/mkobi/services/file_processing.py:226:    # reclaimed by the orphan sweep.
src/mkobi/services/file_processing.py:254:        queue_job_id = await enqueue_processing_job(
```
*(`queue_job_id` is only logged, never persisted)*

#### TOPO-204 — [MEDIUM] One failing sweep skips the independent sweepers and freezes the liveness timestamp

**Anchor:** `src/mkobi/workers/data_worker.py::start_stale_processing_cleanup_task`
**Disambiguator:** `"Error during stale processing cleanup"`
**Checked:** ran
**Why this band:** MEDIUM covers degraded operability: independent recovery mechanisms are coupled, and the published liveness signal misreports a live loop as dead. It is not HIGH: every sweep is retried on the next tick and the loop keeps running. It is not LOW: the coupling delays the only reclaimers for unrelated classes of work, and the frozen timestamp is exactly the field operators are told to alert on.
**Problem:** the tick runs four independent operations inside one `try`: the `PROCESSING` row sweep, the `UPLOADED` row sweep, the synchronous temp-file sweep and the managed-batch reconciler. The `except Exception` logs and proceeds to the next sleep, so any exception in an earlier operation skips every later one, including the managed reconciler that is last. `status.record_success(...)` is called only after all four complete; a persistent failure in one therefore leaves `last_success_at` and `sweep_count` frozen while the loop is alive, which is indistinguishable from a dead loop in `/health/detailed`.
**Repro:** in the pinned image with this tree's `src/` mounted, drive the loop with the three sweep functions patched: make `cleanup_stale_processing_logs` raise, make the other two record calls, and run the loop for three ticks at a 50 ms interval. Observed `CALLS ['processing', 'processing', 'processing']`, `last_success_at None`, `sweep_count 0`: the `UPLOADED` sweep, file sweep and managed reconciler never ran, and the liveness fields never advanced.
**Impact:** an error in the row sweep (a transient statement failure, a lock wait, a schema mismatch) stops stale-file reclamation and managed-batch recovery for that tick; a persistent error stops them indefinitely and makes a healthy loop look dead. The operator cannot tell which of the four operations failed, because the single log line names only the tick.
**Root cause:** four independently recoverable operations share one exception boundary and one success marker.
**Fix:** wrap each operation in its own try/except and record per-operation outcome (at minimum a last-attempt/last-error field) plus a separate `last_tick_at`, so the loop's liveness is not conflated with full success. Keep the four operations on the same tick and keep `last_success_at` meaning "all four completed".
**Verify:** new test needed: `test_one_failing_sweep_does_not_skip_the_others`
**Related:** TOPO-203, TOPO-205.

**Evidence — one failure suppresses the other three** *(supports: "the later sweeps and the success marker are skipped")*:
```text
Error during stale processing cleanup: db sweep failed
Error during stale processing cleanup: db sweep failed
Error during stale processing cleanup: db sweep failed
CALLS ['processing', 'processing', 'processing']
last_success_at None
sweep_count 0
```
*(first sweep patched to raise; `mark_orphaned_uploaded_logs_failed`, `cleanup_stale_temp_files` and `IngestionBatchReconciler.tick` patched to record; three ticks)*

**Evidence — the single try and the single success marker** *(supports: "four operations, one boundary")*:
```text
src/mkobi/workers/data_worker.py:1761:            files = cleanup_stale_temp_files()
src/mkobi/workers/data_worker.py:1762:            await managed_reconciler.tick()
src/mkobi/workers/data_worker.py:1764:                status.record_success(count + orphaned + files.deleted, files.failed)
src/mkobi/workers/data_worker.py:1765:        except Exception as e:
src/mkobi/workers/data_worker.py:1766:            logger.exception("Error during stale processing cleanup: %s", e)
```

#### TOPO-205 — [MEDIUM] The reconciler's published liveness signal is per-replica and unattributed

**Anchor:** `src/mkobi/app.py::create_app.detailed_health_check`
**Anchor:** `src/mkobi/app.py::lifespan`
**Anchor:** `docs/05-health/health-api.md::"alert on a frozen"`
**Disambiguator:** `"stale_processing_reconciler"`
**Checked:** static
**Why this band:** MEDIUM covers a defect an operator cannot distinguish from normal behaviour. It is not HIGH: the loop itself is correct and one holder exists; only the published judgement is unreliable. It is not LOW: the documentation's own alerting rule produces a permanent false positive on three of four workers and cannot identify the one worker whose state matters.
**Problem:** each uvicorn worker's lifespan creates its own `ReconcilerStatus` (`app.state.reconciler_status`), and `/health/detailed` reports the status of whichever worker served the request. Only the lease holder advances `last_success_at`; the other three workers stay `not_holder` with `last_success_at: null` forever. The health document states that "a frozen value means the loop has died" and tells operators to "alert on a frozen `last_success_at`", but a non-holder's value is permanently frozen at `null`, and the response carries no replica identity and no holder-aggregated view. Polling a load-balanced endpoint can therefore never establish that the holder is alive; it can only report one arbitrary worker's local state.
**Repro:** static: `app.py::lifespan` constructs a fresh `ReconcilerStatus()` per process and assigns it to `app.state`; `docker/Dockerfile` starts four workers; the component is read from `request.app.state`; the health document acknowledges that each worker answers with its own state and then recommends an alert on a value that is null on every non-holder.
**Impact:** on-call cannot tell whether the only sweeper is alive; a dead holder can be hidden behind three healthy non-holders, or a healthy deployment can trigger a frozen-timestamp alert depending on which worker answered. Stale rows, stale files and managed-batch recovery can stop while the endpoint looks either normal or dead for reasons unrelated to the loop.
**Root cause:** the liveness state is process-local and the election result lives only in Redis; the reporting surface was added without a shared holder heartbeat or a replica label.
**Fix:** publish the holder's last-success timestamp (and owner identity) to Redis on each tick, or add a shared aggregate/`holder_id` and `last_tick_age` to the component so an alert can target the holder. Keep the per-worker view if useful, but label it with the worker identity. Coordinate the body/probe contract with phase 10.
**Verify:** new test needed: `test_health_reports_holder_status_across_replicas`
**Related:** TOPO-204; phase 10 owns the health endpoint and probe contract.

**Evidence — the state is created per process and read from the serving process** *(supports: "the published state is not the holder's state")*:
```text
src/mkobi/app.py:110:    reconciler_status = ReconcilerStatus()
src/mkobi/app.py:111:    app.state.reconciler_status = reconciler_status
src/mkobi/app.py:450:        status_snapshot = getattr(request.app.state, "reconciler_status", None)
src/mkobi/app.py:459:            components["stale_processing_reconciler"] = {
```

**Evidence — the documented alert rule** *(supports: "the doc tells operators to alert on a field that is null on non-holders")*:
```text
docs/05-health/health-api.md:166:| `last_success_at` | ... so a frozen value means the loop has died ...
docs/05-health/health-api.md:205:**Reading this in a multi-worker deployment.** Each of the four workers answers with **its own** state ... To judge the reconciler across the deployment, alert on a frozen `last_success_at` ...
```

#### TOPO-206 — [LOW] The SPA catch-all swaps 404 and 405 for non-GET requests

**Anchor:** `src/mkobi/app.py::_setup_static_files.SPAStaticFiles.get_response`
**Anchor:** `docs/10-deployment/deployment.md::"unknown paths → RFC 9457 404 NotFoundException"`
**Anchor:** `docs/99-reference/agent-verification-playbook.md::"MG-2"`
**Disambiguator:** `"first_segment == \"api\""`
**Checked:** ran
**Why this band:** LOW: the defect changes only the error status of requests that are already rejected; it changes no state, grants no access and has no data consequence. It is not documentation-only: the response contradicts two shipped documents, and the 405 body carries `code: INTERNAL_ERROR`. It is not MEDIUM: no product flow depends on these codes today.
**Problem:** when the SPA bundle is present (the production image ships it), the SPA files are mounted at `/` after every route. `Starlette.StaticFiles` rejects any method other than GET/HEAD with a 405 **before** `SPAStaticFiles.get_response` can apply its `api` guard and SPA-segment rule. Consequently: (a) a wrong-method request to a declared API path (for example `PUT /api/v1/dashboards/`) is answered `404 NOT_FOUND` instead of `405`; (b) a non-GET request to an undeclared non-API path (for example `POST /random-unknown`) is answered `405` instead of the documented `404`; (c) the 405 body is an RFC 9457 problem with `status: 405` but `code: INTERNAL_ERROR` and `type: …/internal_error`, because `starlette_exception_handler` has no 405 mapping. Only GET/HEAD requests reach the segment logic. Behind nginx, `/api/*` is proxied, so (a) is reachable in production; (b) is masked at the edge.
**Repro:** in the pinned image that carries the SPA bundle (`mkobi/app:codex-c01-233-dec05`) with this tree's `src/` mounted, send `httpx.ASGITransport` requests without a lifespan: `POST /health` → 405 (body code `INTERNAL_ERROR`); `PUT /api/v1/dashboards/` → 404; `DELETE /api/v1/auth/login` → 404; `GET /random-unknown` → 404; `POST /random-unknown` → 405; `GET /dashboard/42` → 200.
**Impact:** an API client or agent that uses the wrong method on a real endpoint is told the resource does not exist, contradicting the agent playbook's documented 405 and inviting the wrong recovery (recreate, re-fetch) instead of a method correction. An arbitrary non-GET path appears to exist, and the 405's `INTERNAL_ERROR` code can be reported as a server fault. The documented "unknown paths return 404" contract holds only for GET/HEAD.
**Root cause:** the SPA remains a `Mount` rooted at `/`, so the static file responder owns method enforcement for every non-GET request before the custom segment logic runs.
**Fix:** decide the path class before `StaticFiles` performs its method check — for example, register the six SPA top-level segments as explicit routes and return 404 for everything else, or override `SPAStaticFiles.__call__` (not only `get_response`) to classify the path before delegating to the static responder. Let declared API paths answer 405 for a wrong method and non-API/undeclared paths answer 404, and add a 405 entry to the error-status mapping so the body's `code` matches the status. Update the two documents if the resulting policy changes.
**Verify:** new test needed: `test_spa_mount_preserves_404_and_405`
**Related:** TOPO-207; the RFC 9457 code mapping is shared with the error-format work.

**Evidence — the observed status matrix** *(supports: "404/405 are swapped for non-GET")*:
```text
RESULT POST /health 405  '{"type":".../internal_error","title":"Internal server error","status":405,...,"code":"INTERNAL_ERROR",...}'
RESULT POST /api/v1/admin/users/00000000-0000-0000-0000-000000000000/role 404
RESULT DELETE /api/v1/auth/login 404
RESULT GET /random-unknown 404
RESULT POST /random-unknown 405
RESULT PUT /api/v1/dashboards/ 404
RESULT GET /dashboard/42 200
```

**Evidence — the segment check runs after the static responder** *(supports: "the method check precedes the api/SPA guards")*:
```text
src/mkobi/app.py:572:            async def get_response(self, path: str, scope: dict[str, Any]) -> Any:
src/mkobi/app.py:589:                if first_segment == "api":
src/mkobi/app.py:590:                    raise NotFoundException()
src/mkobi/app.py:593:                    return await super().get_response(path, scope)
```

#### TOPO-207 — [LOW] Startup lifecycle documents a temp-file sweep that no longer runs at startup

**Anchor:** `docs/06-backend/architecture.md::"Step 5: Stale Temp File Cleanup"`
**Disambiguator:** `"Step 5: Stale Temp File Cleanup"`
**Checked:** static
**Why this band:** LOW: documentation-only drift about the startup lifecycle with no runtime consequence today. It is not MEDIUM: no control is disabled and no service misbehaves. It is not omitted: the same document later describes the loop correctly, so a reader gets two contradictory pictures of the same step.
**Problem:** the "Application Startup Lifecycle" presents a numbered sequence whose Step 5 is stale temp-file cleanup, with a `STALE_FILE_THRESHOLD_HOURS` threshold, between the schema check and the test-database reset. `DatabaseStarter.startup` no longer calls `cleanup_stale_temp_files`; the sweep was moved to the lease-guarded periodic reconciler (the same document says so later). A reader debugging a file that survived a restart, or trying to place the cleanup in the boot order, is working from a step that does not exist; the actual first cleanup can be up to one sweep interval later.
**Repro:** static: `grep -n "cleanup_stale_temp_files" src/mkobi/db/starter.py` returns nothing; the code path in `DatabaseStarter.startup` goes connectivity → optional migration → privilege probe → schema check → optional test reset → admin seed → dev seeders → old-log cleanup; the doc lists Step 5 as the file sweep and later states that the sweep now runs on the periodic loop.
**Impact:** an operator expects files to be reclaimed at boot and may not wait for the periodic tick; a boot-time investigation cites a step that never executes.
**Root cause:** the sweep was moved in code and described correctly in one later section, but the numbered startup list was not revised.
**Fix:** remove Step 5 from the startup list (or state that it runs on the periodic loop), renumber the remaining steps, and keep the later loop section as the single description of the sweep.
**Verify:** doc review; new test needed: `test_startup_doc_steps_match_database_starter`
**Related:** TOPO-201; phase 06 owns the temp-file lifetime.

**Evidence — the stale step and the code that does not contain it** *(supports: "the step is documented but not executed")*:
```text
docs/06-backend/architecture.md:332:### Step 5: Stale Temp File Cleanup
  - Removes orphaned temporary upload files from previous application runs
  - Threshold controlled by STALE_FILE_THRESHOLD_HOURS (default: 24 hours)

$ grep -n "cleanup_stale_temp_files" src/mkobi/db/starter.py
(no output)
```

#### TOPO-208 — [LOW] Recreation lock is documented as Redis-backed but is a PostgreSQL advisory lock

**Anchor:** `docs/06-backend/architecture.md::"Redis-based"`
**Disambiguator:** `"Redis-based"`
**Checked:** static
**Why this band:** LOW: documentation-only drift about the guard's mechanism with no runtime consequence today. It is not MEDIUM: the guard itself is correct and enforced. It is not omitted: the wrong mechanism sends a stuck-lock investigation to the wrong store.
**Problem:** the startup-lifecycle section says test-database recreation is "guarded by a Redis-based recreation lock (`db/test_database_lock.py::acquire_test_database_recreate_lock`)". The named function takes a PostgreSQL session-scoped `pg_advisory_lock` on the caller's AUTOCOMMIT admin connection, with a transaction-scoped `lock_timeout`; the lock is visible in `pg_locks` and is released by `pg_advisory_unlock` or the connection closing. No Redis key is involved. The repository's own module docstring and the migration-lock module both describe the PostgreSQL key space correctly, so the architecture prose is the outlier.
**Repro:** static: read `db/test_database_lock.py` (the SQL is `SELECT pg_advisory_lock(:lock_key) FROM (SELECT set_config('lock_timeout', :value, true)) AS _bound`) and the doc line; `git grep "Redis-based" docs/06-backend/architecture.md` returns exactly one occurrence.
**Impact:** an operator investigating a stuck test-database recreation checks Redis (and finds nothing) rather than `pg_locks`; a reader may also infer the guard fails with Redis, when it actually depends on the database being reachable.
**Root cause:** the lock was reimplemented on PostgreSQL and the module docstring was updated, but the architecture paragraph kept the earlier Redis description.
**Fix:** replace "Redis-based recreation lock" with the PostgreSQL session-scoped advisory lock, name `pg_locks` as the operator window, and keep the bounded-wait and release semantics as the module documents them.
**Verify:** doc review; new test needed: `test_architecture_docs_match_recreation_lock_mechanism`
**Related:** TOPO-202; phase 06 owns the guard's semantics.

**Evidence — the code takes a PostgreSQL session lock** *(supports: "the guard is not Redis")*:
```text
src/mkobi/db/test_database_lock.py:24:    SELECT pg_advisory_lock(:key)
src/mkobi/db/test_database_lock.py:33:    The lock is ``pg_advisory_lock`` (session-scoped), so it survives the implicit
src/mkobi/db/test_database_lock.py:34:    transaction and is held until the explicit ``pg_advisory_unlock`` below
```
*(the doc's contradicting sentence is in `docs/06-backend/architecture.md`: "guarded by a Redis-based")*

## Fix Order

- **Dependencies:** TOPO-201 and TOPO-203 share the upload admission chain but can land independently: 201 first (it is the blocker for any legacy upload at all), then 203 (the reclaimer becomes observable only once acceptance works). TOPO-204 and TOPO-205 are independent of the upload cluster; 205's holder-attributed view should be designed with phase 10. TOPO-206 is independent. TOPO-207 and TOPO-208 are one documentation pass and should follow the code decisions they describe.
- **Related change sets (cross-references, not merges):** TOPO-201 ↔ TOPO-203 (share the legacy-upload acceptance surface and one test fixture; filed and disposed separately); TOPO-204 ↔ TOPO-205 (share the reconciler observability surface; independent defects, disposed separately); TOPO-207 ↔ TOPO-208 (one architecture-doc file; disposed separately). Each finding keeps its own disposition and identifier; no IDs are merged.
- **Conflicting evidence:** the shipped test suite asserts the current per-worker health shape (`tests/test_health.py`) and the current sweep order (`tests/test_data_worker.py`); neither asserts a failed sweep's isolation, so TOPO-204 has no shipped blocker, but the health tests must be kept green or updated with the holder-attribution change. `tests/test_starter.py` asserts that `cleanup_stale_temp_files` is absent from `DatabaseStarter`; this supports TOPO-207's code premise and blocks a "move it back to startup" fix.
- **Cross-phase conflicts:** TOPO-201's admission, keying and lifetime are phase 06's; only the shared-surface classification (block 7) is filed here. TOPO-203's pipeline effects are phase 05's; the submission/restart state is filed here. TOPO-205's HTTP endpoint and probe contract are phase 10's; the loop's liveness publication is filed here. The stale `docs/03-processing/task-queue.md` status vocabulary (it still lists five statuses and omits `QUEUED`) is a phase-10 documentation hand-over recorded in `docs/SPEC.md`; it is not filed here. The RFC 9457 `INTERNAL_ERROR` code on a 405 is shared with the error-format work and is recorded inside TOPO-206 rather than as a separate item.
- **Rollout risk:** TOPO-201: moving the per-user tree changes where existing dev/test artefacts live; the new base must be on `app_data`, the old and new trees must be swept during the transition, and any test asserting `user_cache_dir` is a remediation blocker. TOPO-202: removing `--workers` changes process count and throughput; a supervisor-aware alternative must be exercised with `docker compose up --wait` and the health check. TOPO-203: a persisted job id is a migration and a release-coupling point; the reclaimer must verify membership and never move a live job to `FAILED` by age alone, or the TOPO-103 ruling is violated. TOPO-204: splitting the try changes tick semantics; tests asserting all four operations on one successful tick and the `record_success` totals must stay green. TOPO-205: adding a Redis key or a replica label changes the `/health/detailed` body; phase 10 must own the contract change. TOPO-206: changing the mount's method handling can break SPA deep links; the SPA, slash-routing and collection-route tests must stay green. TOPO-207/208: doc-only, but must not be "fixed" by restoring behaviour the code deliberately moved.

## Cross-Finding Analysis

The findings cluster into three mechanisms. First, **acceptance and recovery**: TOPO-201 and TOPO-203 are two halves of the legacy-upload path introduced by the per-user-tree and `QUEUED` transitions — one cannot write the artefact, the other cannot reclaim a row whose job is gone. Fixing only one leaves the surface either unusable or silently stuck. Second, **process topology and liveness**: TOPO-202, TOPO-204 and TOPO-205 all assume a single-process or single-replica mental model that the shipped four-worker deployment does not satisfy. The fail-fast exit is invisible to the supervisor, the four independent sweepers share one failure boundary, and the liveness state is not the holder's. Third, **declared surface versus actual surface**: TOPO-206 (the SPA mount owns method enforcement), TOPO-207 (a startup step that moved to the loop) and TOPO-208 (a lock described in the wrong store) are all places where the code's shape changed and one description did not. The common root cause is that the topology is declared in several places — Compose, the image command, code docstrings and docs — with no single owner checking them against each other.

## Roadmap

1. **Now (user-facing unavailability).** TOPO-201: relocate `get_user_temp_dir` under the shared upload root and prove it in the read-only image. TOPO-202: make the startup failure actually stop the container (or stop using `--workers` in it).
2. **Next (accepted work and recovery).** TOPO-203: persist/derive the job identity and add a membership-verifying `QUEUED` reclaimer. TOPO-204: isolate the four sweepers and advance the liveness marker independently of any single failure.
3. **Then (operator signal).** TOPO-205: publish the holder's status (with phase 10); TOPO-206: preserve 404/405 semantics through the SPA mount and add the 405 error code.
4. **Then (documentation).** TOPO-207 and TOPO-208 in one architecture-doc pass, after the code decisions above settle the described behaviour.

## Appendices

### Appendix A — Component and entry-surface inventory (methodology, not findings)

| Tier | Long-lived components | One-shot components | Conditions |
|---|---|---|---|
| Production (base Compose) | `db`, `redis`, `app` (4 uvicorn workers), `rq-worker` | `migrate` | `nginx` only with `--profile production`; `app` waits for `migrate` completion and `db`/`redis` health |
| Development (base + override) | `db` (PG 19), `redis` (8.2), `app` (1 worker, `--reload`), `rq-worker`, `frontend` (Vite) | `migrate`, `tools` (profile `ci`, via `compose run`) | `frontend` has no `depends_on`; `rq-worker` keeps the hardened read-only boundary |
| Test (standalone) | `test-db`, `test-redis`, `test-app` (pytest) | `test-migrate` | `test-app` has no worker container and `RECREATE_TEST_DB=true` |

Entry surfaces derived from the tree: `mkobi.main:app` / `src.mkobi.main:app` (declared image CMD), `mkobi.rq_worker_wrapper` (`start_rq_worker` and the registry healthcheck `main`), `mkobi.db.starter` (`--recreate-test-db`), `mkobi.dashboard_packages.__main__` (`validate`), `alembic/env.py` (upgrade/check/current), the RQ job functions (`process_csv_background_sync`, `process_ingestion_batch`), and `.ai/tools/export_openapi.py` (documentation/tooling). The assembled ASGI route set has 78 entries in the test-tier app with the document routes enabled, with no duplicate `(method, path)` pair and no unreachable router; the only route-surface defect found is TOPO-206. `ruff` covers `src/ tests/ alembic/env.py alembic/versions/`; `mypy` covers `src/ alembic/env.py`; the aggregate `check` runs lint, typecheck, frontend lint/test and migration drift, not the backend suite (documented). No finding is raised against those passing checks.

### Appendix B — Identifier namespace

Historical identifiers `TOPO-001`–`TOPO-008`, `TOPO-101`–`TOPO-114` and `TOPO-103` are referenced by `docs/SPEC.md`, `docs/06-backend/architecture.md`, `docs/03-processing/task-queue.md`, `docs/11-guides/task-queue-migration.md`, `src/mkobi/workers/data_worker.py` and `tests/`. No findings file existed under `.ai/audit/01-process-architecture/` in this checkpoint, so there is no file-level collision, but minting that range would collide with those references. This pass therefore mints `TOPO-201`–`TOPO-208`; the `TOPO-` prefix is preserved.

### Appendix C — Reproduction environment

The runtime probes used the local `mkobi/app:local` image (production target) and `mkobi/app:codex-c01-233-dec05` (which carries `/app/frontend/dist`) with this tree's `src/` bind-mounted read-only at `/app/src`; `mkobi.__file__` resolved to `/app/src/mkobi/...` and the startup probe's `sha256sum` of `/app/src/mkobi/app.py` matched the local file. The route matrix was rendered through `httpx.ASGITransport` without running the lifespan, so no database or Redis state was involved. The upload probe called the helper directly because the authenticated endpoint needs a database, Redis and an admin session, none of which was started.

